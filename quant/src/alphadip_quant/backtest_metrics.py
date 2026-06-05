"""Performance metrics for the rebuilt backtest.

Reports gross AND net side by side (transaction costs erode most documented edges), and
flags when the trade count is below the ~30 statistical floor where results are noise.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

TRADE_COUNT_FLOOR = 30


def _sharpe(returns: pd.Series, periods_per_year: int = 252) -> float:
    r = returns.dropna()
    if len(r) < 2 or r.std(ddof=1) == 0:
        return 0.0
    return float(r.mean() / r.std(ddof=1) * np.sqrt(periods_per_year))


def _max_drawdown(equity: pd.Series) -> float:
    if equity.empty:
        return 0.0
    running = equity.cummax()
    dd = (equity - running) / running
    return float(dd.min())


def _twr_returns(equity_df: pd.DataFrame,
                 contributions: list[dict] | None = None) -> pd.Series:
    """Daily time-weighted returns, with contribution-day flows excluded (Modified Dietz).

    Plain ``pct_change(equity)`` treats every contribution as if it were investment return
    — a fresh $250 deposit looks like a giant positive day. We subtract the flow before
    dividing, so contribution days net out to (roughly) zero return and CAGR/Sharpe reflect
    the strategy's actual performance.
    """
    if equity_df is None or equity_df.empty:
        return pd.Series(dtype="float64")
    eq = equity_df["equity"].to_numpy(dtype="float64")
    dates = pd.DatetimeIndex(equity_df["date"])

    if contributions:
        flow_map: dict[pd.Timestamp, float] = {}
        for c in contributions:
            d = pd.Timestamp(c["date"])
            flow_map[d] = flow_map.get(d, 0.0) + float(c["amount"])
        flows = np.array([flow_map.get(d, 0.0) for d in dates], dtype="float64")
    else:
        flows = np.zeros(len(eq), dtype="float64")

    prev = np.empty_like(eq)
    prev[0] = np.nan
    prev[1:] = eq[:-1]
    with np.errstate(divide="ignore", invalid="ignore"):
        ret = (eq - prev - flows) / prev
    ret = np.where(np.isfinite(ret) & (prev > 0), ret, np.nan)
    return pd.Series(ret, index=dates).dropna()


def _cagr_from_returns(returns: pd.Series, periods_per_year: int = 252) -> float:
    """CAGR derived from compounded daily TWR — correct under contributions."""
    r = returns.dropna() if isinstance(returns, pd.Series) else pd.Series(returns).dropna()
    if len(r) == 0:
        return 0.0
    cum = float((1.0 + r).prod()) - 1.0
    years = len(r) / periods_per_year
    if years <= 0:
        return 0.0
    if 1.0 + cum <= 0:
        return -1.0
    return (1.0 + cum) ** (1.0 / years) - 1.0


def _cagr(equity_df: pd.DataFrame, contributions: list[dict] | None = None) -> float:
    """Annualized return. With contributions, derived from TWR (Modified Dietz)
    so deposits don't inflate the figure. Without contributions, equivalent to the
    end/start formula via daily-compounded pct_change."""
    if equity_df is None or equity_df.empty or len(equity_df) < 2:
        return 0.0
    rets = _twr_returns(equity_df, contributions)
    return _cagr_from_returns(rets)


def xirr(cashflows: list[tuple[pd.Timestamp, float]], guess: float = 0.1) -> float | None:
    """Money-weighted annualized return (XIRR) for dated cashflows.

    Cashflows: contributions are NEGATIVE (cash out), the terminal equity is POSITIVE.
    Solved with Newton's method, bisection fallback. Returns None if it can't converge.
    """
    if len(cashflows) < 2:
        return None
    cfs = sorted(cashflows, key=lambda x: x[0])
    t0 = cfs[0][0]
    years = [((d - t0).days / 365.25) for d, _ in cfs]
    amounts = [a for _, a in cfs]
    if not (any(a < 0 for a in amounts) and any(a > 0 for a in amounts)):
        return None

    def npv(rate: float) -> float:
        return sum(a / (1.0 + rate) ** y for a, y in zip(amounts, years))

    def dnpv(rate: float) -> float:
        return sum(-y * a / (1.0 + rate) ** (y + 1) for a, y in zip(amounts, years))

    rate = guess
    for _ in range(100):
        f = npv(rate)
        d = dnpv(rate)
        if abs(d) < 1e-12:
            break
        new = rate - f / d
        if not np.isfinite(new) or new <= -0.9999:
            break
        if abs(new - rate) < 1e-8:
            return float(new)
        rate = new

    lo, hi = -0.9999, 10.0
    f_lo, f_hi = npv(lo), npv(hi)
    if f_lo * f_hi > 0:
        return None
    for _ in range(200):
        mid = (lo + hi) / 2
        f_mid = npv(mid)
        if abs(f_mid) < 1e-6:
            return float(mid)
        if f_lo * f_mid < 0:
            hi, f_hi = mid, f_mid
        else:
            lo, f_lo = mid, f_mid
    return float((lo + hi) / 2)


def spy_buy_and_hold(contributions: list[dict], spy_close: pd.Series,
                     equity_dates: pd.DatetimeIndex, commission_bps: float = 1.0,
                     slippage_bps: float = 5.0) -> dict:
    """Benchmark: invest the SAME $ on the SAME dates into SPY (fractional, buy-and-hold).

    Returns the SPY equity curve plus matching CAGR/IRR/return so the strategy can be
    compared apples-to-apples against just dollar-cost-averaging into SPY.
    """
    if spy_close is None or spy_close.empty or not contributions:
        return {}
    spy = spy_close.sort_index()
    cost_mult = 1.0 + (commission_bps + slippage_bps) / 10_000.0

    # Sort contributions by date so we can consume them in order.
    sorted_contributions = sorted(contributions, key=lambda c: pd.Timestamp(c["date"]))
    contrib_idx = 0

    shares = 0.0
    contributed = 0.0
    buys = []  # (date, amount) for IRR

    curve = []
    for d in equity_dates:
        # Buy SPY on any contribution date that falls on or before this equity date.
        while contrib_idx < len(sorted_contributions):
            c = sorted_contributions[contrib_idx]
            c_date = pd.Timestamp(c["date"])
            if c_date > d:
                break
            px_slice = spy.loc[spy.index >= c_date]
            px = float(px_slice.iloc[0]) if not px_slice.empty else float(spy.iloc[-1])
            if px > 0:
                invest = c["amount"] / cost_mult
                shares += invest / px
                contributed += c["amount"]
                buys.append((c_date, -c["amount"]))
            contrib_idx += 1

        px_slice = spy.loc[spy.index <= d]
        px = float(px_slice.iloc[-1]) if not px_slice.empty else 0.0
        curve.append({"date": d, "equity": round(shares * px, 2)})
    eq_df = pd.DataFrame(curve)
    final_equity = float(eq_df["equity"].iloc[-1]) if not eq_df.empty else 0.0

    irr = xirr(buys + [(equity_dates[-1], final_equity)]) if final_equity > 0 else None
    bench_contribs = [{"date": d, "amount": -a} for d, a in buys]  # flip back to positive
    return {
        "contributed": round(contributed, 2),
        "final_equity": round(final_equity, 2),
        "total_return_on_contrib": round((final_equity - contributed) / contributed, 4) if contributed else 0.0,
        "cagr": round(_cagr(eq_df, bench_contribs), 4),
        "irr": round(irr, 4) if irr is not None else None,
        "max_drawdown": round(_max_drawdown(eq_df["equity"]), 4) if not eq_df.empty else 0.0,
        "equity": eq_df,
    }


def compute_bh_metrics(trades: list, equity_df: pd.DataFrame, contributed: float,
                       contributions: list[dict] | None = None) -> dict:
    """Equity-curve metrics for BUY-AND-HOLD (no round-trips, so per-trade stats don't apply).

    Reports return on the capital actually contributed over time, plus the unrealized
    state of the held book. ``contributed`` is total cash paid in across all buy windows.
    """
    final_equity = float(equity_df["equity"].iloc[-1]) if not equity_df.empty else 0.0
    total_gain = final_equity - contributed
    total_return = (total_gain / contributed) if contributed > 0 else 0.0

    # Daily TWR returns with contribution flows removed (Modified Dietz). Plain
    # pct_change(equity) would treat each $250 deposit as if it were investment return.
    daily = _twr_returns(equity_df, contributions)

    lots = [t for t in trades if t.shares]
    winners = [t for t in lots if (t.return_pct or 0) > 0]

    # Money-weighted return (XIRR): contributions out (negative), final equity in (positive).
    irr = None
    if contributions and final_equity > 0 and not equity_df.empty:
        flows = [(pd.Timestamp(c["date"]), -c["amount"]) for c in contributions]
        flows.append((pd.Timestamp(equity_df["date"].iloc[-1]), final_equity))
        irr = xirr(flows)

    return {
        "mode": "buy_and_hold",
        "n_lots": len(lots),
        "n_names": len({t.ticker for t in lots}),
        "contributed": round(contributed, 2),
        "final_equity": round(final_equity, 2),
        "total_gain": round(total_gain, 2),
        "total_return_on_contrib": round(total_return, 4),
        "pct_lots_up": round(len(winners) / len(lots), 4) if lots else 0.0,
        "sharpe_net": round(_sharpe(daily), 3),
        "max_drawdown": round(_max_drawdown(equity_df["equity"]) if not equity_df.empty else 0.0, 4),
        "cagr": round(_cagr(equity_df, contributions), 4),
        "irr": round(irr, 4) if irr is not None else None,
        "total_costs": round(sum(t.costs for t in lots), 2),
    }


def compute_metrics(trades: list, equity_df: pd.DataFrame,
                    contributions: list[dict] | None = None) -> dict:
    """Trade-level + equity-level metrics. ``trades`` are engine.Trade instances.

    Pass ``contributions`` from the engine's diagnostics when running in buy-and-hold
    mode so daily returns / Sharpe / CAGR exclude deposit flows. Without it, the
    function falls back to plain pct_change, which is correct only when no
    contributions occurred during the window.
    """
    closed = [t for t in trades if t.return_pct is not None]
    rets = np.array([t.return_pct for t in closed], dtype="float64") if closed else np.array([])

    winners = rets[rets > 0]
    losers = rets[rets <= 0]
    win_rate = len(winners) / len(rets) if len(rets) else 0.0
    avg_win = float(winners.mean()) if len(winners) else 0.0
    avg_loss = float(losers.mean()) if len(losers) else 0.0
    # Expectancy per trade (net return units).
    expectancy = float(rets.mean()) if len(rets) else 0.0

    gross_sum_win = sum(t.gross_pnl for t in closed if t.gross_pnl and t.gross_pnl > 0)
    gross_sum_loss = abs(sum(t.gross_pnl for t in closed if t.gross_pnl and t.gross_pnl < 0))
    net_sum_win = sum(t.net_pnl for t in closed if t.net_pnl and t.net_pnl > 0)
    net_sum_loss = abs(sum(t.net_pnl for t in closed if t.net_pnl and t.net_pnl < 0))
    gross_pf = gross_sum_win / gross_sum_loss if gross_sum_loss > 0 else float("inf")
    net_pf = net_sum_win / net_sum_loss if net_sum_loss > 0 else float("inf")

    total_gross = sum(t.gross_pnl for t in closed if t.gross_pnl is not None)
    total_net = sum(t.net_pnl for t in closed if t.net_pnl is not None)
    total_costs = sum(t.costs for t in closed)

    # TWR returns: subtract contribution flows so deposits aren't counted as gains.
    daily_returns = _twr_returns(equity_df, contributions)

    return {
        "n_trades": len(closed),
        "trade_count_ok": len(closed) >= TRADE_COUNT_FLOOR,
        "win_rate": round(win_rate, 4),
        "avg_winner": round(avg_win, 4),
        "avg_loser": round(avg_loss, 4),
        "expectancy_per_trade": round(expectancy, 4),
        "profit_factor_gross": round(gross_pf, 3) if np.isfinite(gross_pf) else None,
        "profit_factor_net": round(net_pf, 3) if np.isfinite(net_pf) else None,
        "total_pnl_gross": round(total_gross, 2),
        "total_pnl_net": round(total_net, 2),
        "total_costs": round(total_costs, 2),
        "sharpe_net": round(_sharpe(daily_returns), 3),
        "max_drawdown": round(_max_drawdown(equity_df["equity"]) if not equity_df.empty else 0.0, 4),
        "cagr": round(_cagr(equity_df, contributions), 4),
        "final_equity": round(float(equity_df["equity"].iloc[-1]), 2) if not equity_df.empty else 0.0,
        "trade_returns": rets.tolist(),
        "daily_returns": daily_returns.tolist(),
    }
