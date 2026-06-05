"""Tests for the backtest engine in the shared package — focus on entry-day scheduling."""
from __future__ import annotations

import pandas as pd

from alphadip_quant import ExecConfig, ScoreConfig, build_panel, run_backtest
from alphadip_quant.backtest import _entry_days, week_starts_from_weeks


def test_week_starts_from_weeks_mapping():
    assert week_starts_from_weeks([1, 2, 3, 4]) == (1, 8, 15, 22)
    assert week_starts_from_weeks([2, 4]) == (8, 22)
    assert week_starts_from_weeks([1]) == (1,)
    # order-independent, ignores junk
    assert week_starts_from_weeks([4, 2]) == (8, 22)


def test_custom_weeks_entry_days_two_weeks():
    dates = pd.bdate_range("2024-01-01", "2024-03-29")
    cfg = ExecConfig(rebalance="custom_weeks", week_starts=week_starts_from_weeks([2, 4]))
    days = sorted(_entry_days(dates, cfg))
    # 3 months × 2 windows = 6 entry days; each on/after day 8 and day 22.
    assert len(days) == 6
    by_month: dict = {}
    for d in days:
        by_month.setdefault((d.year, d.month), []).append(d)
    for month_days in by_month.values():
        assert len(month_days) == 2
        assert month_days[0].day >= 8
        assert month_days[1].day >= 22


def test_custom_weeks_all_four():
    dates = pd.bdate_range("2024-01-01", "2024-01-31")
    cfg = ExecConfig(rebalance="custom_weeks", week_starts=week_starts_from_weeks([1, 2, 3, 4]))
    days = sorted(_entry_days(dates, cfg))
    assert len(days) == 4  # one per week threshold in a single month
    assert [d.day for d in days] == sorted(d.day for d in days)


def test_run_backtest_buy_and_hold_custom_weeks(synthetic_ohlcv):
    # Two-ticker buy-and-hold run on custom weeks should accumulate lots and never sell.
    panels = {
        "AAA": build_panel("AAA", synthetic_ohlcv),
        "BBB": build_panel("BBB", synthetic_ohlcv.iloc[::-1].sort_index()),
    }
    exec_cfg = ExecConfig(
        rebalance="custom_weeks",
        week_starts=week_starts_from_weeks([2, 4]),
        buy_and_hold=True,
        contribution_per_window=125.0,
        max_new_per_window=2,
    )
    trades, equity_df, diag = run_backtest(panels, ScoreConfig.improved(), exec_cfg)
    assert diag["mode"] == "buy_and_hold"
    # Every recorded trade is a held lot (no mid-run sells in buy-and-hold).
    assert all(t.exit_reason == "held" for t in trades)
    assert not equity_df.empty
    # Contributions recorded for IRR/SPY.
    assert diag["contributions"] is not None
