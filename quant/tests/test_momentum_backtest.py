"""Tests for the momentum rotation backtest engine."""
from __future__ import annotations

import numpy as np
import pandas as pd

from alphadip_quant import (
    MomentumConfig,
    MomentumExecConfig,
    build_panel,
    compute_metrics,
    run_momentum_backtest,
)
from alphadip_quant.momentum_backtest import _period_first_days


def _trending_panel(symbol, n=700, drift=0.0015, seed=0, spy=None):
    rng = np.random.default_rng(seed)
    idx = pd.bdate_range("2021-01-04", periods=n)
    noise = rng.normal(0, 0.01, n).cumsum()
    close = pd.Series(100.0 * np.exp(drift * np.arange(n) + noise), index=idx)
    high, low = close * 1.012, close * 0.988
    open_ = close.shift(1).fillna(close)
    vol = pd.Series(rng.integers(1_000_000, 5_000_000, n), index=idx, dtype="float64")
    df = pd.DataFrame({"Open": open_, "High": high, "Low": low, "Close": close,
                       "Adj Close": close, "Volume": vol}, index=idx)
    return build_panel(symbol, df, spy_close=spy)


def test_period_first_days_monthly_weekly():
    dates = pd.bdate_range("2024-01-01", "2024-03-31")
    months = _period_first_days(dates, "monthly")
    assert len(months) == 3
    weeks = _period_first_days(dates, "weekly")
    assert len(weeks) >= 12


def test_momentum_backtest_runs_and_trades():
    spy = _trending_panel("SPY", drift=0.0008, seed=1).df["adj_close"]
    panels = {
        "WIN": _trending_panel("WIN", drift=0.0020, seed=2, spy=spy),
        "MID": _trending_panel("MID", drift=0.0010, seed=3, spy=spy),
        "LAG": _trending_panel("LAG", drift=0.0002, seed=4, spy=spy),
        "DN":  _trending_panel("DN",  drift=-0.001, seed=5, spy=spy),
    }
    cfg = MomentumConfig.improved()
    exec_cfg = MomentumExecConfig(max_positions=2)
    trades, equity_df, diag = run_momentum_backtest(panels, cfg, exec_cfg)

    assert diag["mode"] == "momentum_rotation"
    assert diag["survivorship_bias"] is True
    assert not equity_df.empty
    assert {"date", "equity"} <= set(equity_df.columns)
    # The strongest uptrend should be among names actually traded.
    assert any(t.ticker == "WIN" for t in trades)
    # Metrics layer accepts the Trade objects.
    m = compute_metrics(trades, equity_df)
    assert "sharpe_net" in m and "cagr" in m


def test_momentum_backtest_empty_universe():
    trades, equity_df, diag = run_momentum_backtest({}, MomentumConfig.improved())
    assert trades == [] and "note" in diag
