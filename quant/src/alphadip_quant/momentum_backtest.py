"""Momentum backtest engine — the validation harness for the improved momentum profile.

Momentum is a RELATIVE-ranking, monthly-rebalanced, weekly-monitored, long-only top-N
rotation. It needs its own loop (the dip ``run_backtest`` scores names independently; this
one scores them cross-sectionally against each other on every check date, reusing the live
``score_universe`` Pass B so the backtested score and the dashboard score never diverge).

Design (point-in-time safe — signals at close t, execution at t+1 open):
  * Rebalance (monthly): rank the eligible universe, fill free slots with the top names
    whose overextension band is not "wait"; size equal-weight or inverse-vol with caps.
  * Exit checks (weekly): hard exit if close < max(ATR-trail, 200DMA); soft "rank-decay"
    exit if the name's cross-sectional score sits below the universe median for two
    consecutive weekly checks.
  * Costs: commission + slippage per side, gross AND net recorded.

Survivorship: the live universe is present-day S&P constituents, so any backtest over a
static list is survivor-biased. ``run_momentum_backtest`` flags this in diagnostics.
"""
from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np
import pandas as pd

from . import factors as F
from .backtest import Trade, _cost, _month_window_days
from .datatypes import Panel
from .momentum import (
    MomentumConfig,
    compute_momentum_frame,
    raw_from_row,
    score_momentum_legacy,
    score_universe,
)


@dataclass
class MomentumExecConfig:
    starting_cash: float = 100_000.0
    max_positions: int = 10           # top-N concurrent names
    commission_bps: float = 1.0       # per side
    slippage_bps: float = 5.0         # per side

    rebalance: str = "monthly"        # entry cadence: "monthly" | "weekly"
    exit_check: str = "weekly"        # exit-monitoring cadence: "weekly" | "daily"

    # Exits
    atr_trail_mult: float = 3.0       # hard exit if close < high_since_entry - k*ATR
    atr_period: int = 20
    use_200dma_exit: bool = True      # hard exit also if close < 200dma
    rank_decay_exits: bool = True     # soft exit on 2 consecutive below-median rank checks
    rank_decay_checks: int = 2

    # Entry throttle (overextension bands)
    skip_wait_band: bool = True       # never enter names in the "wait" band
    halfsize_reduced_band: bool = True  # half size names in the "reduced" band

    # Sizing
    sizing: str = "equal"             # "equal" | "inverse_vol"
    vol_window: int = 63
    max_weight: float = 0.10          # per-name cap as a fraction of equity
    fractional_shares: bool = True

    # ── DCA mode (run_momentum_dca_backtest) ──
    # Contribution-funded: add cash on week-2/week-4, buy the top-N picks, sell per the
    # live sell rules, redeploy freed cash. Option C: deploy the WHOLE pool into the top-N
    # with NO per-name cap (max concentration), averaging into existing holdings.
    contribution_per_window: float = 250.0
    week_starts: tuple = (8, 22)      # day-of-month thresholds for week-2 and week-4
    max_new_per_window: int = 2       # "top-2" picks per window
    average_into_existing: bool = True
    trailing_stop_pct: float = 0.20   # 20% off high-since-entry (live sell rule)
    use_death_cross_exit: bool = True  # 50dma < 200dma


@dataclass
class _MPos:
    ticker: str
    entry_date: pd.Timestamp
    entry_price: float
    shares: float
    score: float
    entry_costs: float
    high_since_entry: float
    decay_count: int = 0


def _calendar(panels: dict[str, Panel]) -> pd.DatetimeIndex:
    return pd.DatetimeIndex(sorted(set().union(*[set(p.df.index) for p in panels.values()])))


def _period_first_days(dates: pd.DatetimeIndex, freq: str) -> set:
    """First trading day of each calendar month ('monthly') or ISO week ('weekly')."""
    days, seen = set(), set()
    for d in dates:
        key = (d.year, d.month) if freq == "monthly" else (d.isocalendar().year, d.isocalendar().week)
        if key not in seen:
            seen.add(key)
            days.add(d)
    return days


def run_momentum_backtest(
    panels: dict[str, Panel],
    cfg: MomentumConfig | None = None,
    exec_cfg: MomentumExecConfig | None = None,
) -> tuple[list[Trade], pd.DataFrame, dict]:
    """Run the momentum rotation backtest. Returns (trades, equity_df, diagnostics)."""
    cfg = cfg or MomentumConfig.improved()
    exec_cfg = exec_cfg or MomentumExecConfig()

    # Pass A: full-history factor frame per panel + ATR for trailing stops.
    frames: dict[str, pd.DataFrame] = {}
    atrs: dict[str, pd.Series] = {}
    for tk, p in panels.items():
        try:
            frames[tk] = compute_momentum_frame(p, cfg)
            atrs[tk] = F.atr(p.df["high"], p.df["low"], p.df["adj_close"], exec_cfg.atr_period)
        except Exception:
            continue
    if not frames:
        return [], pd.DataFrame(columns=["date", "equity"]), {"note": "no scored panels"}

    all_dates = _calendar(panels)
    entry_days = _period_first_days(all_dates, exec_cfg.rebalance)
    check_days = (set(all_dates) if exec_cfg.exit_check == "daily"
                  else _period_first_days(all_dates, "weekly"))

    cash = exec_cfg.starting_cash
    positions: dict[str, _MPos] = {}
    trades: list[Trade] = []
    equity_records: list[dict] = []
    turnover_notional = 0.0

    # Per-date cross-sectional scores, cached (scoring is the expensive bit).
    score_cache: dict[pd.Timestamp, dict] = {}

    def scores_on(date: pd.Timestamp) -> dict:
        cached = score_cache.get(date)
        if cached is not None:
            return cached
        if cfg.profile == "legacy":
            # P0 baseline: per-name absolute legacy score, ranked cross-sectionally.
            res = {}
            for tk, p in panels.items():
                df = p.df.loc[p.df.index <= date]
                if len(df) < 250:
                    continue
                ms = score_momentum_legacy(Panel(symbol=tk, df=df, spy_close=p.spy_close,
                                                 earnings_dates=p.earnings_dates,
                                                 shares_out=p.shares_out))
                if ms is not None:
                    res[tk] = ms
        else:
            raw = {}
            for tk, fr in frames.items():
                if date not in fr.index:
                    continue
                r = raw_from_row(tk, fr.loc[date], date, cfg)
                if r is not None:
                    raw[tk] = r
            res = score_universe(raw, cfg)
        score_cache[date] = res
        return res

    def price_at(tk, date, col):
        df = panels[tk].df
        if date in df.index:
            v = float(df.at[date, col])
            return v if np.isfinite(v) else None
        return None

    def next_open(tk, date):
        df = panels[tk].df
        fut = df.loc[df.index > date]
        if fut.empty:
            return None, None
        return fut.index[0], float(fut.iloc[0]["open"])

    def atr_at(tk, date):
        s = atrs.get(tk)
        if s is None or date not in s.index:
            return None
        v = float(s.loc[date])
        return v if np.isfinite(v) else None

    def close_position(pos: _MPos, date, reason):
        nonlocal cash, turnover_notional
        ex_date, ex_price = next_open(pos.ticker, date)
        if ex_price is None:
            ex_price = price_at(pos.ticker, date, "close") or pos.entry_price
            ex_date = date
        notional = pos.shares * ex_price
        exit_costs = _cost(notional, exec_cfg)
        cash += notional - exit_costs
        turnover_notional += notional
        gross = (ex_price - pos.entry_price) * pos.shares
        total_costs = pos.entry_costs + exit_costs
        net = gross - total_costs
        trades.append(Trade(
            ticker=pos.ticker, entry_date=pos.entry_date, entry_price=pos.entry_price,
            shares=pos.shares, exit_date=ex_date, exit_price=ex_price, exit_reason=reason,
            score=pos.score, gross_pnl=round(gross, 2), net_pnl=round(net, 2),
            return_pct=net / (pos.entry_price * pos.shares) if pos.entry_price > 0 else 0.0,
            costs=round(total_costs, 2),
        ))

    for date in all_dates:
        day_scores = None  # lazily computed when needed this day

        # 1. Exit management on check days.
        if date in check_days and positions:
            day_scores = scores_on(date)
            med = np.median([ms.score for ms in day_scores.values()]) if day_scores else 0.0
            for tk in list(positions.keys()):
                pos = positions[tk]
                close = price_at(tk, date, "close")
                if close is None:
                    continue
                pos.high_since_entry = max(pos.high_since_entry, close)
                a = atr_at(tk, date)
                ms = day_scores.get(tk)
                sma200 = ms.latest_200dma if ms else None

                hard = False
                reason = None
                if a is not None and close < pos.high_since_entry - exec_cfg.atr_trail_mult * a:
                    hard, reason = True, "atr_trail"
                elif exec_cfg.use_200dma_exit and sma200 is not None and close < sma200:
                    hard, reason = True, "below_200dma"

                if not hard and exec_cfg.rank_decay_exits and ms is not None:
                    if ms.score < med:
                        pos.decay_count += 1
                        if pos.decay_count >= exec_cfg.rank_decay_checks:
                            hard, reason = True, "rank_decay"
                    else:
                        pos.decay_count = 0

                if hard:
                    close_position(pos, date, reason)
                    del positions[tk]

        # 2. Entries on rebalance days.
        if date in entry_days:
            free = exec_cfg.max_positions - len(positions)
            if free > 0:
                if day_scores is None:
                    day_scores = scores_on(date)
                ranked = sorted(
                    (ms for s, ms in day_scores.items()
                     if s not in positions and ms.eligible and ms.score > 0
                     and not (exec_cfg.skip_wait_band and ms.overext_band == "wait")),
                    key=lambda m: m.score, reverse=True,
                )[:free]
                for ms in ranked:
                    tk = ms.symbol
                    en_date, en_price = next_open(tk, date)
                    if en_price is None or en_price <= 0:
                        continue
                    # Sizing.
                    equity_now = cash + sum(
                        (price_at(p.ticker, date, "close") or p.entry_price) * p.shares
                        for p in positions.values())
                    target = cash / max(1, exec_cfg.max_positions - len(positions))
                    if exec_cfg.sizing == "inverse_vol":
                        vol = F.realized_vol(panels[tk].df["adj_close"], exec_cfg.vol_window)
                        v = float(vol.loc[date]) if date in vol.index and np.isfinite(vol.loc[date]) else None
                        if v and v > 0:
                            target = min(target, equity_now * exec_cfg.max_weight)
                    target = min(target, equity_now * exec_cfg.max_weight)
                    if exec_cfg.halfsize_reduced_band and ms.overext_band == "reduced":
                        target *= 0.5
                    if target <= 0:
                        continue
                    if exec_cfg.fractional_shares:
                        invest = target / (1.0 + (exec_cfg.commission_bps + exec_cfg.slippage_bps) / 10_000.0)
                        shares = invest / en_price
                    else:
                        shares = float(int(target // en_price))
                    if shares <= 0:
                        continue
                    notional = shares * en_price
                    entry_costs = _cost(notional, exec_cfg)
                    if notional + entry_costs > cash + 1e-6:
                        continue
                    cash -= notional + entry_costs
                    turnover_notional += notional
                    positions[tk] = _MPos(
                        ticker=tk, entry_date=en_date, entry_price=en_price, shares=shares,
                        score=ms.score, entry_costs=entry_costs, high_since_entry=en_price)

        # 3. Mark-to-market.
        holdings = sum((price_at(p.ticker, date, "close") or p.entry_price) * p.shares
                       for p in positions.values())
        equity_records.append({"date": date, "cash": round(cash, 2),
                               "holdings": round(holdings, 2),
                               "equity": round(cash + holdings, 2)})

    # Close any still-open positions at the final close.
    last_date = all_dates[-1]
    for pos in list(positions.values()):
        close = price_at(pos.ticker, last_date, "close") or pos.entry_price
        gross = (close - pos.entry_price) * pos.shares
        trades.append(Trade(
            ticker=pos.ticker, entry_date=pos.entry_date, entry_price=pos.entry_price,
            shares=pos.shares, exit_date=last_date, exit_price=close, exit_reason="open_eod",
            score=pos.score, gross_pnl=round(gross, 2),
            net_pnl=round(gross - pos.entry_costs, 2),
            return_pct=(gross - pos.entry_costs) / (pos.entry_price * pos.shares) if pos.entry_price > 0 else 0.0,
            costs=round(pos.entry_costs, 2),
        ))

    equity_df = pd.DataFrame(equity_records)
    closed = [t for t in trades if t.exit_date is not None and t.exit_reason != "open_eod"]
    hold_days = [ (t.exit_date - t.entry_date).days for t in closed ]
    final_equity = float(equity_df["equity"].iloc[-1]) if not equity_df.empty else exec_cfg.starting_cash
    diagnostics = {
        "n_trades": len(trades),
        "profile": cfg.profile,
        "mode": "momentum_rotation",
        "survivorship_bias": True,
        "survivorship_note": "Universe is static present-day constituents; results are "
                             "survivor-biased unless historical membership is reconstructed.",
        "avg_holding_days": round(float(np.mean(hold_days)), 1) if hold_days else None,
        "turnover_ratio": round(turnover_notional / exec_cfg.starting_cash, 2),
        "exit_reasons": {r: sum(1 for t in trades if t.exit_reason == r)
                         for r in {t.exit_reason for t in trades}},
        "exec": exec_cfg.__dict__,
        "scored_tickers": list(frames.keys()),
    }
    return trades, equity_df, diagnostics


# ════════════════════════════════════════════════════════════════════════
# DCA mode: contribution-funded, point-in-time-membership-aware, with sells
# ════════════════════════════════════════════════════════════════════════


@dataclass
class _DcaPos:
    ticker: str
    entry_date: pd.Timestamp
    avg_price: float
    shares: float
    cost_basis: float          # cumulative $ deployed (notional, ex costs)
    entry_costs: float
    high_since_entry: float
    last_score: float
    decay_count: int = 0


def run_momentum_dca_backtest(
    panels: dict[str, Panel],
    cfg: MomentumConfig | None = None,
    exec_cfg: MomentumExecConfig | None = None,
    *,
    members_provider=None,
    start_date=None,
) -> tuple[list[Trade], pd.DataFrame, dict]:
    """Contribution-funded momentum backtest with point-in-time membership and active sells.

    Each week-2/week-4 window adds ``contribution_per_window`` cash and deploys the ENTIRE
    cash pool (contribution + accumulated sale proceeds) across the top-``max_new_per_window``
    ranked members — Option C: no per-name cap, averaging into existing holdings. Held names
    are sold per the live rules (20% trailing, ATR-trail, death-cross, rank-decay) and when
    they LEAVE the index or DELIST. Returns (trades, equity_df, diagnostics-with-contributions)
    so the runner can benchmark against DCA-into-SPY on the same dates.
    """
    cfg = cfg or MomentumConfig.improved()
    exec_cfg = exec_cfg or MomentumExecConfig()

    frames, atrs, last_dates = {}, {}, {}
    for tk, p in panels.items():
        try:
            frames[tk] = compute_momentum_frame(p, cfg)
            atrs[tk] = F.atr(p.df["high"], p.df["low"], p.df["adj_close"], exec_cfg.atr_period)
            last_dates[tk] = p.df.index[-1]
        except Exception:
            continue
    if not frames:
        return [], pd.DataFrame(columns=["date", "equity"]), {"note": "no scored panels"}

    full_calendar = _calendar(panels)
    # Factors use the full history for warmup, but trading/contributions only begin at
    # start_date (so a 5-year run isn't stretched over every cached year).
    if start_date is not None:
        all_dates = full_calendar[full_calendar >= pd.Timestamp(start_date)]
    else:
        all_dates = full_calendar
    if len(all_dates) == 0:
        return [], pd.DataFrame(columns=["date", "equity"]), {"note": "no dates in window"}
    entry_days = _month_window_days(all_dates, exec_cfg.week_starts)
    check_days = (set(all_dates) if exec_cfg.exit_check == "daily"
                  else _period_first_days(all_dates, "weekly"))

    cash = 0.0
    contributed = 0.0
    contributions: list[dict] = []
    positions: dict[str, _DcaPos] = {}
    trades: list[Trade] = []
    equity_records: list[dict] = []
    turnover_notional = 0.0
    score_cache: dict[pd.Timestamp, dict] = {}

    def members_at(date):
        return members_provider(date) if members_provider is not None else set(frames)

    def scores_on(date):
        cached = score_cache.get(date)
        if cached is not None:
            return cached
        members = members_at(date)
        raw = {}
        for tk, fr in frames.items():
            if tk not in members or date not in fr.index:
                continue
            r = raw_from_row(tk, fr.loc[date], date, cfg)
            if r is not None:
                raw[tk] = r
        res = score_universe(raw, cfg)
        score_cache[date] = res
        return res

    def price_at(tk, date, col):
        df = panels[tk].df
        if date in df.index:
            v = float(df.at[date, col])
            return v if np.isfinite(v) else None
        return None

    def next_open(tk, date):
        df = panels[tk].df
        fut = df.loc[df.index > date]
        if fut.empty:
            return None, None
        return fut.index[0], float(fut.iloc[0]["open"])

    def last_close(tk):
        df = panels[tk].df
        return float(df.iloc[-1]["close"])

    def book_exit(pos, ex_date, ex_price, reason):
        nonlocal cash, turnover_notional
        notional = pos.shares * ex_price
        exit_costs = _cost(notional, exec_cfg)
        cash += notional - exit_costs
        turnover_notional += notional
        gross = notional - pos.cost_basis
        total_costs = pos.entry_costs + exit_costs
        trades.append(Trade(
            ticker=pos.ticker, entry_date=pos.entry_date, entry_price=pos.avg_price,
            shares=pos.shares, exit_date=ex_date, exit_price=ex_price, exit_reason=reason,
            score=pos.last_score, gross_pnl=round(gross, 2),
            net_pnl=round(gross - total_costs, 2),
            return_pct=(gross - total_costs) / pos.cost_basis if pos.cost_basis > 0 else 0.0,
            costs=round(total_costs, 2)))

    def sell(tk, date, reason, at_last=False):
        pos = positions.pop(tk)
        if at_last:
            book_exit(pos, last_dates.get(tk, date), last_close(tk), reason)
        else:
            ex_date, ex_price = next_open(tk, date)
            if ex_price is None:
                book_exit(pos, last_dates.get(tk, date), last_close(tk), reason)
            else:
                book_exit(pos, ex_date, ex_price, reason)

    for date in all_dates:
        day_scores = None

        # 1. Membership / delisting exits (force-sell).
        members = members_at(date)
        for tk in list(positions.keys()):
            if date > last_dates.get(tk, date):
                sell(tk, date, "delisted", at_last=True)         # price series ended
            elif members_provider is not None and tk not in members:
                sell(tk, date, "left_index")                      # dropped from the index

        # 2. Exit checks on check days.
        if date in check_days and positions:
            day_scores = scores_on(date)
            med = float(np.median([m.score for m in day_scores.values()])) if day_scores else 0.0
            for tk in list(positions.keys()):
                pos = positions[tk]
                close = price_at(tk, date, "close")
                if close is None:
                    continue
                pos.high_since_entry = max(pos.high_since_entry, close)
                ms = day_scores.get(tk)
                if ms is not None:
                    pos.last_score = ms.score
                reason = None
                if close <= pos.high_since_entry * (1.0 - exec_cfg.trailing_stop_pct):
                    reason = "trailing_stop"
                else:
                    a = atrs[tk].loc[date] if date in atrs[tk].index else np.nan
                    fr_row = frames[tk].loc[date] if date in frames[tk].index else None
                    sma200 = float(fr_row["sma200"]) if fr_row is not None and np.isfinite(fr_row["sma200"]) else None
                    sma50 = float(fr_row["sma50"]) if fr_row is not None and np.isfinite(fr_row["sma50"]) else None
                    if np.isfinite(a):
                        stop = pos.high_since_entry - exec_cfg.atr_trail_mult * float(a)
                        if sma200 is not None:
                            stop = max(stop, sma200)
                        if close < stop:
                            reason = "atr_trail"
                    if reason is None and exec_cfg.use_death_cross_exit and sma50 is not None and sma200 is not None and sma50 < sma200:
                        reason = "death_cross"
                    if reason is None and exec_cfg.rank_decay_exits and ms is not None:
                        if ms.score < med:
                            pos.decay_count += 1
                            if pos.decay_count >= exec_cfg.rank_decay_checks:
                                reason = "rank_decay"
                        else:
                            pos.decay_count = 0
                if reason:
                    sell(tk, date, reason)

        # 3. Entry windows: contribute, then deploy the WHOLE pool into the top-N (Option C).
        if date in entry_days:
            cash += exec_cfg.contribution_per_window
            contributed += exec_cfg.contribution_per_window
            contributions.append({"date": date, "amount": exec_cfg.contribution_per_window})
            if day_scores is None:
                day_scores = scores_on(date)
            ranked = sorted(
                (m for s, m in day_scores.items()
                 if m.eligible and m.score > 0
                 and not (exec_cfg.skip_wait_band and m.overext_band == "wait")),
                key=lambda m: m.score, reverse=True,
            )
            if not exec_cfg.average_into_existing:
                ranked = [m for m in ranked if m.symbol not in positions]
            picks = ranked[: exec_cfg.max_new_per_window]
            if picks and cash > 0:
                per_name = cash / len(picks)
                for ms in picks:
                    tk = ms.symbol
                    en_date, en_price = next_open(tk, date)
                    if en_price is None or en_price <= 0:
                        continue
                    invest = per_name / (1.0 + (exec_cfg.commission_bps + exec_cfg.slippage_bps) / 10_000.0)
                    shares = invest / en_price if exec_cfg.fractional_shares else float(int(invest // en_price))
                    if shares <= 0:
                        continue
                    notional = shares * en_price
                    costs = _cost(notional, exec_cfg)
                    if notional + costs > cash + 1e-6:
                        continue
                    cash -= notional + costs
                    turnover_notional += notional
                    if tk in positions:
                        p = positions[tk]
                        tot = p.shares + shares
                        p.avg_price = (p.cost_basis + notional) / tot
                        p.shares = tot
                        p.cost_basis += notional
                        p.entry_costs += costs
                        p.high_since_entry = max(p.high_since_entry, en_price)
                        p.last_score = ms.score
                    else:
                        positions[tk] = _DcaPos(
                            ticker=tk, entry_date=en_date, avg_price=en_price, shares=shares,
                            cost_basis=notional, entry_costs=costs, high_since_entry=en_price,
                            last_score=ms.score)

        # 4. Mark-to-market.
        holdings = sum((price_at(p.ticker, date, "close") or p.avg_price) * p.shares
                       for p in positions.values())
        equity_records.append({"date": date, "cash": round(cash, 2),
                               "holdings": round(holdings, 2),
                               "equity": round(cash + holdings, 2)})

    # Final close.
    last_date = all_dates[-1]
    for tk in list(positions.keys()):
        pos = positions[tk]
        close = price_at(tk, last_date, "close") or last_close(tk)
        book_exit(pos, last_date, close, "open_eod")
        del positions[tk]

    equity_df = pd.DataFrame(equity_records)
    closed = [t for t in trades if t.exit_reason != "open_eod"]
    hold_days = [(t.exit_date - t.entry_date).days for t in closed if t.exit_date is not None]
    diagnostics = {
        "n_trades": len(trades),
        "profile": cfg.profile,
        "mode": "momentum_dca",
        "membership_aware": members_provider is not None,
        "survivorship_note": ("Point-in-time membership applied. yfinance lacks delisted "
                              "prices, so failed/acquired names are absent -> returns are "
                              "OPTIMISTICALLY biased vs an unbiased SPY benchmark."),
        "contributed": round(contributed, 2),
        "contributions": contributions,
        "avg_holding_days": round(float(np.mean(hold_days)), 1) if hold_days else None,
        "turnover_ratio": round(turnover_notional / contributed, 2) if contributed else None,
        "exit_reasons": {r: sum(1 for t in trades if t.exit_reason == r)
                         for r in {t.exit_reason for t in trades}},
        "exec": exec_cfg.__dict__,
        "scored_tickers": list(frames.keys()),
    }
    return trades, equity_df, diagnostics
