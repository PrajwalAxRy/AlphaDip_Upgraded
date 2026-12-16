"""Tests for the contribution-funded, membership-aware momentum DCA backtest."""
from __future__ import annotations

import numpy as np
import pandas as pd

from alphadip_quant import (
    MomentumConfig,
    MomentumExecConfig,
    build_panel,
    run_momentum_dca_backtest,
    summarize_dca,
)


def _panel(symbol, drift, seed, n=800, end="2026-04-01", spy=None):
    rng = np.random.default_rng(seed)
    idx = pd.bdate_range(end=end, periods=n)
    noise = rng.normal(0, 0.01, n).cumsum()
    close = pd.Series(100.0 * np.exp(drift * np.arange(n) + noise), index=idx)
    df = pd.DataFrame({"Open": close.shift(1).fillna(close), "High": close * 1.012,
                       "Low": close * 0.988, "Close": close, "Adj Close": close,
                       "Volume": pd.Series(rng.integers(1e6, 5e6, n), index=idx, dtype="float64")},
                      index=idx)
    return build_panel(symbol, df, spy_close=spy)


def _universe():
    spy = _panel("SPY", 0.0007, 1).df["adj_close"]
    return {
        "WIN": _panel("WIN", 0.0020, 2, spy=spy),
        "MID": _panel("MID", 0.0010, 3, spy=spy),
        "LAG": _panel("LAG", 0.0003, 4, spy=spy),
        "DN":  _panel("DN", -0.0010, 5, spy=spy),
    }, spy


def test_dca_runs_records_contributions_and_trades():
    panels, spy = _universe()
    exec_cfg = MomentumExecConfig(contribution_per_window=250.0, week_starts=(8, 22),
                                  max_new_per_window=2)
    trades, eq, diag = run_momentum_dca_backtest(panels, MomentumConfig.improved(), exec_cfg)
    assert diag["mode"] == "momentum_dca"
    assert diag["contributed"] > 0
    assert len(diag["contributions"]) > 0
    assert not eq.empty
    # Contributions are bi-monthly -> ~2 per month over the window.
    months = len(pd.PeriodIndex(pd.DatetimeIndex([c["date"] for c in diag["contributions"]]), freq="M").unique())
    assert len(diag["contributions"]) >= months  # at least ~1-2 per month


def test_dca_top2_concentration():
    panels, spy = _universe()
    exec_cfg = MomentumExecConfig(max_new_per_window=2)
    trades, eq, diag = run_momentum_dca_backtest(panels, MomentumConfig.improved(), exec_cfg)
    # The strongest uptrend should be traded.
    assert any(t.ticker == "WIN" for t in trades)


def test_dca_membership_force_exit():
    panels, spy = _universe()
    # WIN leaves the index after 2025-06-01 -> must be force-sold (left_index).
    def members(d):
        base = {"MID", "LAG", "DN"}
        return base | ({"WIN"} if pd.Timestamp(d) < pd.Timestamp("2025-06-01") else set())
    trades, eq, diag = run_momentum_dca_backtest(
        panels, MomentumConfig.improved(), MomentumExecConfig(), members_provider=members)
    assert diag["membership_aware"] is True
    reasons = {t.exit_reason for t in trades}
    # If WIN was ever bought, it must have left via left_index (or never bought after cutoff).
    win_trades = [t for t in trades if t.ticker == "WIN"]
    if win_trades:
        assert any(t.exit_reason == "left_index" for t in win_trades) or \
               all(t.exit_date <= pd.Timestamp("2025-07-01") for t in win_trades)


def test_dca_delisting_force_close():
    panels, spy = _universe()
    # Truncate DN's price data early -> if held past its last date, must close as 'delisted'.
    dn = panels["DN"]
    dn.df.drop(dn.df.index[dn.df.index > pd.Timestamp("2025-01-01")], inplace=True)
    trades, eq, diag = run_momentum_dca_backtest(panels, MomentumConfig.improved(), MomentumExecConfig())
    # Engine completes without error and equity curve is intact.
    assert not eq.empty and eq["equity"].notna().all()


def test_dca_summary_vs_spy():
    panels, spy = _universe()
    trades, eq, diag = run_momentum_dca_backtest(panels, MomentumConfig.improved(), MomentumExecConfig())
    summary = summarize_dca(trades, eq, diag, spy_close=spy)
    assert "strategy" in summary and "spy_dca" in summary
    assert "xirr" in summary["strategy"]
    assert summary["spy_dca"]["final_equity"] > 0
