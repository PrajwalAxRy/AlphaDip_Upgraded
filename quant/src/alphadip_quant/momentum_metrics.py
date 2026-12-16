"""DCA-aware momentum performance summary (strategy vs DCA-into-SPY).

Combines the existing building blocks: TWR Sharpe/CAGR/maxDD (contribution-adjusted) +
money-weighted XIRR + trade stats, and the apples-to-apples SPY buy-and-hold benchmark on
the same contribution stream.
"""
from __future__ import annotations

import pandas as pd

from .backtest_metrics import (
    _cagr,
    _max_drawdown,
    _sharpe,
    _twr_returns,
    compute_metrics,
    spy_buy_and_hold,
    xirr,
)


def _money_weighted(contributions: list[dict], final_equity: float,
                    end_date: pd.Timestamp) -> float | None:
    if not contributions or final_equity <= 0:
        return None
    flows = [(pd.Timestamp(c["date"]), -float(c["amount"])) for c in contributions]
    flows.append((pd.Timestamp(end_date), final_equity))
    return xirr(flows)


def summarize_dca(trades, equity_df, diagnostics, *, spy_close=None) -> dict:
    """Strategy DCA summary + optional SPY DCA benchmark on the same contributions."""
    contributions = diagnostics.get("contributions") or []
    contributed = float(diagnostics.get("contributed") or sum(c["amount"] for c in contributions))
    final_equity = float(equity_df["equity"].iloc[-1]) if not equity_df.empty else 0.0
    end_date = pd.Timestamp(equity_df["date"].iloc[-1]) if not equity_df.empty else None

    daily = _twr_returns(equity_df, contributions)
    trade_stats = compute_metrics(trades, equity_df, contributions)

    strat = {
        "contributed": round(contributed, 2),
        "final_equity": round(final_equity, 2),
        "total_gain": round(final_equity - contributed, 2),
        "total_return_on_contrib": round((final_equity - contributed) / contributed, 4) if contributed else 0.0,
        "cagr_twr": round(_cagr(equity_df, contributions), 4),
        "xirr": (round(v, 4) if (v := _money_weighted(contributions, final_equity, end_date)) is not None else None),
        "sharpe_net": round(_sharpe(daily), 3),
        "max_drawdown": round(_max_drawdown(equity_df["equity"]), 4) if not equity_df.empty else 0.0,
        "n_trades": trade_stats["n_trades"],
        "win_rate": trade_stats["win_rate"],
        "avg_winner": trade_stats["avg_winner"],
        "avg_loser": trade_stats["avg_loser"],
        "profit_factor_net": trade_stats["profit_factor_net"],
        "avg_holding_days": diagnostics.get("avg_holding_days"),
        "turnover_ratio": diagnostics.get("turnover_ratio"),
        "exit_reasons": diagnostics.get("exit_reasons"),
    }

    out = {"strategy": strat}
    if spy_close is not None and contributions and not equity_df.empty:
        eq_dates = pd.DatetimeIndex(equity_df["date"])
        spy = spy_buy_and_hold(contributions, spy_close, eq_dates)
        if spy:
            spy_final = spy.get("final_equity", 0.0)
            out["spy_dca"] = {
                "contributed": spy.get("contributed"),
                "final_equity": spy_final,
                "total_return_on_contrib": spy.get("total_return_on_contrib"),
                "cagr_twr": spy.get("cagr"),
                "xirr": spy.get("irr"),
                "max_drawdown": spy.get("max_drawdown"),
            }
            out["excess"] = {
                "final_equity_diff": round(final_equity - spy_final, 2),
                "total_return_diff": round(
                    strat["total_return_on_contrib"] - (spy.get("total_return_on_contrib") or 0.0), 4),
                "xirr_diff": (round(strat["xirr"] - spy["irr"], 4)
                              if strat["xirr"] is not None and spy.get("irr") is not None else None),
            }
    return out
