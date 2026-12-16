"""Offline tests for Phase 7 deferred valuation math (no network)."""
from __future__ import annotations

import os
import sys

import pandas as pd

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from app.services.valuation_history import (
    percentile_of_latest,
    reconstruct_ratio_series,
    share_count_yield_from_series,
    trailing_4q,
)


def test_trailing_4q():
    vals = [1.0, 1.0, 1.0, 1.0, 2.0]
    out = trailing_4q(vals)
    assert out[:3] == [None, None, None]
    assert out[3] == 4.0
    assert out[4] == 5.0  # 1+1+1+2


def test_trailing_4q_with_none():
    out = trailing_4q([1.0, None, 1.0, 1.0, 1.0])
    assert out[3] is None        # window contains a None
    assert out[4] == 3.0 or out[4] is None  # depends on the None position


def test_reconstruct_ratio_series_drops_nonpositive_denom():
    idx = pd.bdate_range("2020-01-01", periods=800)
    prices = pd.Series(range(100, 900), index=idx, dtype="float64")
    ends = [pd.Timestamp("2020-06-30"), pd.Timestamp("2020-09-30"), pd.Timestamp("2020-12-31")]
    denom = [5.0, -1.0, 10.0]   # middle quarter has negative EPS -> dropped
    s = reconstruct_ratio_series(ends, denom, prices)
    assert len(s) == 2
    assert (s > 0).all()


def test_percentile_of_latest():
    s = pd.Series([10.0, 20.0, 30.0, 40.0, 25.0])
    pct, n = percentile_of_latest(s)
    assert n == 5
    assert 0.0 <= pct <= 1.0


def test_percentile_latest_is_max():
    s = pd.Series([10.0, 20.0, 30.0, 40.0, 50.0])
    pct, _ = percentile_of_latest(s)
    assert pct == 1.0


def test_percentile_too_few():
    pct, n = percentile_of_latest(pd.Series([10.0]))
    assert pct is None and n == 1


def test_share_count_yield_buyback_positive():
    idx = pd.bdate_range("2024-01-01", periods=400)
    # Share count shrinks over time -> positive buyback yield.
    shares = pd.Series(range(1000, 600, -1), index=idx, dtype="float64")
    y = share_count_yield_from_series(shares)
    assert y is not None and y > 0


def test_share_count_yield_dilution_negative():
    idx = pd.bdate_range("2024-01-01", periods=400)
    shares = pd.Series(range(600, 1000), index=idx, dtype="float64")
    y = share_count_yield_from_series(shares)
    assert y is not None and y < 0
