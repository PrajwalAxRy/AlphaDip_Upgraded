"""Unit tests for individual factors and the improved score path."""
from __future__ import annotations

import numpy as np
import pandas as pd

from alphadip_quant import ScoreConfig, build_panel, compute_confidence_latest
from alphadip_quant import factors as F


def test_ibs_bounds_and_meaning():
    high = pd.Series([10.0, 10.0, 10.0])
    low = pd.Series([0.0, 0.0, 0.0])
    close = pd.Series([0.0, 5.0, 10.0])
    ibs = F.ibs(high, low, close)
    assert list(ibs) == [0.0, 0.5, 1.0]


def test_ibs_zero_range_is_nan():
    s = pd.Series([5.0, 5.0])
    assert F.ibs(s, s, s).isna().all()


def test_rsi2_oversold_low():
    # Monotone decline -> RSI(2) should be very low (oversold).
    close = pd.Series(np.linspace(100, 50, 30))
    r = F.rsi2(close)
    assert r.iloc[-1] < 20


def test_atr_distance_positive_below_ma():
    close = pd.Series(np.r_[np.full(60, 100.0), np.full(10, 80.0)])
    high = close + 1
    low = close - 1
    d = F.atr_distance(close, ma_period=50, atr_period=14, high=high, low=low)
    assert d.iloc[-1] > 0  # price below its MA -> positive distance


def test_volume_gate_only_amplifies_high_vol_down_days():
    close = pd.Series([100, 99, 98, 101, 100.0] * 6)
    vol = pd.Series([1e6] * 25 + [5e6] * 5)
    gate = F.volume_gate(close, vol, period=21).dropna()
    assert (gate >= 1.0).all()
    assert gate.max() > 1.0  # some capitulation day got a boost


def test_trend_filter_boolean():
    close = pd.Series(np.r_[np.full(210, 100.0), np.full(10, 120.0)])
    tf = F.trend_filter_200(close)
    assert bool(tf.iloc[-1]) is True


def test_earnings_mask_flags_drop_after_earnings():
    idx = pd.bdate_range("2022-01-03", periods=20)
    close = pd.Series(np.r_[np.full(15, 100.0), np.full(5, 90.0)], index=idx)
    earnings = [idx[15]]  # earnings on the day of the drop
    mask = F.earnings_drop_mask(close, earnings, window=3, drop_thresh=-0.05)
    assert mask.iloc[16] or mask.iloc[17]


def test_earnings_mask_empty_is_all_false():
    idx = pd.bdate_range("2022-01-03", periods=10)
    close = pd.Series(np.linspace(100, 90, 10), index=idx)
    assert not F.earnings_drop_mask(close, [], 3, -0.05).any()


def test_improved_score_in_range_and_labeled(synthetic_ohlcv):
    panel = build_panel("TEST", synthetic_ohlcv)
    score, label, comps = compute_confidence_latest(panel, ScoreConfig.improved())
    assert score is None or (0.0 <= score <= 100.0)
    assert label in {None, "BUY", "DCA", "WAIT"}


def test_improved_trend_gate_zeros_below_200ma():
    # Build a long uptrend then a deep crash so the last bar is far below the 200d MA.
    idx = pd.bdate_range("2020-01-02", periods=300)
    up = np.linspace(100, 200, 250)
    crash = np.linspace(200, 60, 50)
    close = pd.Series(np.r_[up, crash], index=idx)
    df = pd.DataFrame({
        "Open": close, "High": close + 1, "Low": close - 1,
        "Close": close, "Adj Close": close, "Volume": 1e6,
    }, index=idx)
    panel = build_panel("TEST", df)
    cfg = ScoreConfig.improved()
    score, label, _ = compute_confidence_latest(panel, cfg)
    assert score == 0.0 and label == "WAIT"
