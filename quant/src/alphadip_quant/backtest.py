"""Signal-based backtest engine (shared package home).

This is the single source of truth for the backtest, imported by both the FastAPI backend
(for the interactive /api/backtest endpoint) and the Backtesting/ CLI (via thin shims).

  * Scores with the SAME alphadip_quant ScoreConfig the dashboard uses.
  * Enters on a BUY label, sizes positions from cash, supports K concurrent slots.
  * Exits on holding-period OR profit-target OR stop-loss — and RECORDS the sell, so
    trade-level P&L / return_pct are real.
  * Or buy-and-hold mode: never sells, accumulates lots, funded by per-window contributions.
  * Applies commission + slippage, producing gross AND net P&L.

Point-in-time: signals at date t are computed from a Panel sliced to <= t, and execution
happens at t+1's open, so there is no look-ahead.
"""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pandas as pd

from .datatypes import Panel
from .score import ScoreConfig, compute_factor_frame


@dataclass
class ExecConfig:
    starting_cash: float = 100_000.0
    max_positions: int = 5            # concurrent slots (1 = single-name)
    holding_days: int = 10            # time-based exit
    profit_target: float = 0.08       # +8% -> take profit
    stop_loss: float = -0.06          # -6% -> cut
    commission_bps: float = 1.0       # per side
    slippage_bps: float = 5.0         # per side
    entry_label: str = "BUY"          # also accept "DCA" if set to that
    allow_dca_entry: bool = False     # if True, DCA also triggers entry
    rebalance: str = "biweekly"       # "daily" | "weekly" | "biweekly" | "custom_weeks"
    # For "biweekly": buy only on the 2nd and 4th week of each month. An entry fires on
    # the first trading day on/after these day-of-month starts (one buy window each).
    biweekly_week_starts: tuple[int, int] = (8, 22)
    # For "custom_weeks": buy on the chosen weeks of the month. week_starts are the
    # day-of-month thresholds; week 1->1, week 2->8, week 3->15, week 4->22. An entry fires
    # on the first trading day on/after each chosen threshold (one buy window per week).
    week_starts: tuple[int, ...] = (8, 22)

    # ── Buy-and-hold (long-term) mode ──
    # When True: NO sell logic at all (profit_target/stop_loss/holding_days are ignored).
    # Positions accumulate — a name can be bought again on later windows — and everything
    # is held to the end of the backtest. Each buy window deploys a FIXED dollar amount
    # (contribution_per_window) split evenly across the top-scored picks, using fractional
    # shares so the full amount is always invested. max_new_per_window caps the picks/window.
    buy_and_hold: bool = True
    contribution_per_window: float = 250.0    # fixed $ invested each buy window
    max_new_per_window: int = 3               # how many top-scored names to split it across
    fractional_shares: bool = True            # allow fractional share quantities


@dataclass
class Trade:
    ticker: str
    entry_date: pd.Timestamp
    entry_price: float
    shares: float
    exit_date: pd.Timestamp | None = None
    exit_price: float | None = None
    exit_reason: str | None = None
    score: float | None = None
    gross_pnl: float | None = None
    net_pnl: float | None = None
    return_pct: float | None = None   # net, on cost basis
    costs: float = 0.0


@dataclass
class Position:
    ticker: str
    entry_date: pd.Timestamp
    entry_price: float
    shares: float
    score: float
    entry_costs: float


# Map a week number (1-4) to its day-of-month threshold.
WEEK_TO_DAY = {1: 1, 2: 8, 3: 15, 4: 22}


def week_starts_from_weeks(weeks) -> tuple[int, ...]:
    """Convert chosen week numbers (e.g. [2, 4]) to day-of-month thresholds (8, 22)."""
    return tuple(sorted(WEEK_TO_DAY[w] for w in weeks if w in WEEK_TO_DAY))


def _cost(notional: float, exec_cfg: ExecConfig) -> float:
    return notional * (exec_cfg.commission_bps + exec_cfg.slippage_bps) / 10_000.0


def _month_window_days(all_dates: pd.DatetimeIndex, starts) -> set:
    """First trading day on/after each day-of-month threshold, per calendar month."""
    days = set()
    by_month: dict[tuple[int, int], list] = {}
    for d in all_dates:
        by_month.setdefault((d.year, d.month), []).append(d)
    for month_dates in by_month.values():
        md = pd.DatetimeIndex(sorted(month_dates))
        for start in starts:
            window = md[md.day >= start]
            if len(window) > 0:
                days.add(window[0])
    return days


def _entry_days(all_dates: pd.DatetimeIndex, exec_cfg: ExecConfig) -> set:
    """Trading days on which NEW entries are allowed, per the rebalance mode.

    * "daily"        — every trading day.
    * "weekly"       — first trading day of each ISO week.
    * "biweekly"     — first trading day on/after the 2nd-week and 4th-week starts (8, 22).
    * "custom_weeks" — first trading day on/after each chosen week start (week_starts),
                       so the user can pick any of weeks 1/2/3/4.
    """
    mode = exec_cfg.rebalance
    if mode == "daily":
        return set(all_dates)

    if mode == "weekly":
        days = set()
        seen_weeks = set()
        for d in all_dates:
            wk = (d.isocalendar().year, d.isocalendar().week)
            if wk not in seen_weeks:
                seen_weeks.add(wk)
                days.add(d)
        return days

    if mode == "biweekly":
        return _month_window_days(all_dates, exec_cfg.biweekly_week_starts)

    if mode == "custom_weeks":
        return _month_window_days(all_dates, exec_cfg.week_starts)

    raise ValueError(f"unknown rebalance mode: {mode}")


def _score_frames(panels: dict[str, Panel], cfg: ScoreConfig) -> dict[str, pd.DataFrame]:
    out = {}
    for tk, p in panels.items():
        try:
            out[tk] = compute_factor_frame(p, cfg)
        except Exception:
            continue
    return out


def run_backtest(
    panels: dict[str, Panel],
    cfg: ScoreConfig | None = None,
    exec_cfg: ExecConfig | None = None,
) -> tuple[list[Trade], pd.DataFrame, dict]:
    """Run the signal backtest. Returns (closed+open trades, equity_df, diagnostics)."""
    cfg = cfg or ScoreConfig.improved()
    exec_cfg = exec_cfg or ExecConfig()

    score_frames = _score_frames(panels, cfg)
    if not score_frames:
        return [], pd.DataFrame(columns=["date", "equity"]), {"note": "no scored panels"}

    # Master trading calendar = union of all panel dates, sorted.
    all_dates = sorted(set().union(*[set(p.df.index) for p in panels.values()]))
    all_dates = pd.DatetimeIndex(all_dates)

    # buy-and-hold starts from zero and is funded by per-window contributions; the
    # signal/exit mode starts from a lump sum.
    cash = 0.0 if exec_cfg.buy_and_hold else exec_cfg.starting_cash
    positions: dict[str, Position] = {}       # used by signal/exit mode (one slot per name)
    lots: list[Position] = []                 # used by buy-and-hold mode (accumulating lots)
    contributed = 0.0
    contributions: list[dict] = []            # [{date, amount}] per buy window (for IRR + SPY)
    trades: list[Trade] = []
    equity_records: list[dict] = []

    entry_labels = {exec_cfg.entry_label}
    if exec_cfg.allow_dca_entry:
        entry_labels.add("DCA")

    def price_at(tk: str, date: pd.Timestamp, col: str) -> float | None:
        df = panels[tk].df
        if date in df.index:
            v = float(df.at[date, col])
            return v if np.isfinite(v) else None
        return None

    def next_open(tk: str, date: pd.Timestamp) -> tuple[pd.Timestamp | None, float | None]:
        df = panels[tk].df
        fut = df.loc[df.index > date]
        if fut.empty:
            return None, None
        return fut.index[0], float(fut.iloc[0]["open"])

    entry_days = _entry_days(all_dates, exec_cfg)

    for i, date in enumerate(all_dates):
        # mark_only = no new entries today (we still manage exits and mark equity).
        mark_only = date not in entry_days

        if exec_cfg.buy_and_hold:
            # ── Buy-and-hold: NO exits ever. On each buy window, add a contribution and
            #    buy the top-scored eligible names; lots accumulate and are held to the end.
            if not mark_only:
                cash += exec_cfg.contribution_per_window
                contributed += exec_cfg.contribution_per_window
                contributions.append({"date": date, "amount": exec_cfg.contribution_per_window})

                candidates = []
                for tk, sf in score_frames.items():
                    if date not in sf.index:
                        continue
                    sc = sf.loc[date].get("score")
                    if sc is None or not np.isfinite(sc):
                        continue
                    if _label(sc, cfg) in entry_labels:
                        candidates.append((tk, float(sc)))
                candidates.sort(key=lambda x: x[1], reverse=True)
                picks = candidates[: exec_cfg.max_new_per_window]
                if picks:
                    # Split this window's fixed dollar amount evenly across picks. With
                    # fractional shares the full amount is invested (no integer rounding).
                    per_name = cash / len(picks)
                    for tk, sc in picks:
                        en_date, en_price = next_open(tk, date)
                        if en_price is None or en_price <= 0:
                            continue
                        if exec_cfg.fractional_shares:
                            # Reserve costs out of the per-name budget, invest the rest.
                            invest = per_name / (1.0 + (exec_cfg.commission_bps + exec_cfg.slippage_bps) / 10_000.0)
                            shares = invest / en_price
                        else:
                            shares = float(int(per_name // en_price))
                        if shares <= 0:
                            continue
                        notional = shares * en_price
                        entry_costs = _cost(notional, exec_cfg)
                        if notional + entry_costs > cash + 1e-6:
                            continue
                        cash -= notional + entry_costs
                        lots.append(Position(ticker=tk, entry_date=en_date,
                                             entry_price=en_price, shares=shares,
                                             score=sc, entry_costs=entry_costs))

            holdings = sum((price_at(p.ticker, date, "close") or p.entry_price) * p.shares
                           for p in lots)
            equity_records.append({"date": date, "cash": round(cash, 2),
                                   "holdings": round(holdings, 2),
                                   "equity": round(cash + holdings, 2)})
            continue

        # ── Signal/exit mode (only runs when buy_and_hold=False) ──
        # 1. Manage exits on existing positions (check at today's close).
        for tk in list(positions.keys()):
            pos = positions[tk]
            close = price_at(tk, date, "close")
            if close is None:
                continue
            held = (date - pos.entry_date).days
            ret = (close - pos.entry_price) / pos.entry_price
            reason = None
            if ret >= exec_cfg.profit_target:
                reason = "target"
            elif ret <= exec_cfg.stop_loss:
                reason = "stop"
            elif held >= exec_cfg.holding_days:
                reason = "time"
            if reason is None:
                continue

            ex_date, ex_price = next_open(tk, date)
            if ex_price is None:
                ex_date, ex_price = date, close
            notional = pos.shares * ex_price
            exit_costs = _cost(notional, exec_cfg)
            cash += notional - exit_costs
            gross = (ex_price - pos.entry_price) * pos.shares
            total_costs = pos.entry_costs + exit_costs
            net = gross - total_costs
            trades.append(Trade(
                ticker=tk, entry_date=pos.entry_date, entry_price=pos.entry_price,
                shares=pos.shares, exit_date=ex_date, exit_price=ex_price,
                exit_reason=reason, score=pos.score, gross_pnl=round(gross, 2),
                net_pnl=round(net, 2), return_pct=net / (pos.entry_price * pos.shares),
                costs=round(total_costs, 2),
            ))
            del positions[tk]

        # 2. Generate entries (only on rebalance bars, if slots free).
        if not mark_only:
            free_slots = exec_cfg.max_positions - len(positions)
            if free_slots > 0:
                candidates = []
                for tk, sf in score_frames.items():
                    if tk in positions:
                        continue
                    if date not in sf.index:
                        continue
                    sc = sf.loc[date].get("score")
                    if sc is None or not np.isfinite(sc):
                        continue
                    if _label(sc, cfg) in entry_labels:
                        candidates.append((tk, float(sc)))
                candidates.sort(key=lambda x: x[1], reverse=True)
                for tk, sc in candidates[:free_slots]:
                    en_date, en_price = next_open(tk, date)
                    if en_price is None or en_price <= 0:
                        continue
                    budget = cash / max(1, (exec_cfg.max_positions - len(positions)))
                    shares = int(budget // en_price)
                    if shares <= 0:
                        continue
                    notional = shares * en_price
                    entry_costs = _cost(notional, exec_cfg)
                    if notional + entry_costs > cash:
                        continue
                    cash -= notional + entry_costs
                    positions[tk] = Position(
                        ticker=tk, entry_date=en_date, entry_price=en_price,
                        shares=shares, score=sc, entry_costs=entry_costs,
                    )

        # 3. Mark-to-market equity.
        holdings = 0.0
        for tk, pos in positions.items():
            mark = price_at(tk, date, "close") or pos.entry_price
            holdings += pos.shares * mark
        equity_records.append({"date": date, "cash": round(cash, 2),
                               "holdings": round(holdings, 2),
                               "equity": round(cash + holdings, 2)})

    # Mark every position to the final available close. In buy-and-hold these are lots
    # held to the end (exit_reason="held"); in signal mode they are positions still open.
    last_date = all_dates[-1]
    open_book = lots if exec_cfg.buy_and_hold else list(positions.values())
    for pos in open_book:
        close = price_at(pos.ticker, last_date, "close") or pos.entry_price
        gross = (close - pos.entry_price) * pos.shares
        trades.append(Trade(
            ticker=pos.ticker, entry_date=pos.entry_date, entry_price=pos.entry_price,
            shares=pos.shares, exit_date=last_date, exit_price=close,
            exit_reason=("held" if exec_cfg.buy_and_hold else "open_eod"),
            score=pos.score, gross_pnl=round(gross, 2),
            net_pnl=round(gross - pos.entry_costs, 2),
            return_pct=(gross - pos.entry_costs) / (pos.entry_price * pos.shares),
            costs=round(pos.entry_costs, 2),
        ))

    equity_df = pd.DataFrame(equity_records)
    diagnostics = {
        "n_trades": len(trades),
        "profile": cfg.profile,
        "mode": "buy_and_hold" if exec_cfg.buy_and_hold else "signal_exit",
        "contributed": round(contributed, 2) if exec_cfg.buy_and_hold else None,
        "contributions": contributions if exec_cfg.buy_and_hold else None,
        "exec": exec_cfg.__dict__,
        "scored_tickers": list(score_frames.keys()),
    }
    return trades, equity_df, diagnostics


def _label(score: float, cfg: ScoreConfig) -> str:
    if score >= cfg.buy_threshold:
        return "BUY"
    if score >= cfg.dca_threshold:
        return "DCA"
    return "WAIT"
