"""Tests for the momentum engine (legacy golden + improved cross-sectional + factors)."""
from __future__ import annotations

import json
import os

import numpy as np
import pandas as pd
import pytest

from alphadip_quant import (
    MomentumConfig,
    build_panel,
    compute_momentum_frame,
    score_momentum,
    score_momentum_universe,
    score_universe,
)
from alphadip_quant import factors as F
from alphadip_quant.momentum import momentum_raw_latest, overext_band

_CACHE = os.path.join(os.path.dirname(__file__), "..", "..", "Backtesting", ".cache")
_GOLDEN = os.path.join(os.path.dirname(__file__), "golden", "momentum_legacy_golden.json")


# ════════════════════════════════════════════════════════════════════════
# Legacy golden — the legacy profile must reproduce the pre-refactor score EXACTLY.
# ════════════════════════════════════════════════════════════════════════


@pytest.mark.skipif(not os.path.exists(_GOLDEN), reason="golden snapshot missing")
def test_legacy_profile_matches_golden():
    golden = json.load(open(_GOLDEN))
    checked = 0
    for sym, g in golden.items():
        if g is None:
            continue
        path = os.path.join(_CACHE, f"{sym}.parquet")
        if not os.path.exists(path):
            continue
        df = pd.read_parquet(path).tail(504)
        ms = score_momentum(build_panel(sym, df))  # cfg defaults to legacy
        assert ms is not None, sym
        assert ms.score == g["score"], f"{sym} score {ms.score} != {g['score']}"
        assert ms.stage == g["stage"], f"{sym} stage {ms.stage} != {g['stage']}"
        assert ms.components["penalty"] == g["penalty"], sym
        assert ms.components["bonus"] == g["bonus"], sym
        checked += 1
    assert checked >= 3, "expected several cached golden symbols"


# ════════════════════════════════════════════════════════════════════════
# Factor unit tests
# ════════════════════════════════════════════════════════════════════════


def _ramp(n=400, start=100.0, daily=0.001):
    idx = pd.bdate_range("2021-01-04", periods=n)
    return pd.Series(start * (1.0 + daily) ** np.arange(n), index=idx)


def test_vol_adjusted_return_positive_uptrend():
    close = _ramp()
    vam = F.vol_adjusted_return(close, lookback=252, skip=21, vol_window=252)
    assert np.isfinite(vam.iloc[-1]) and vam.iloc[-1] > 0


def test_relative_strength_zero_when_equal():
    close = _ramp()
    rs = F.relative_strength(close, close.copy(), window=126)
    assert abs(float(rs.iloc[-1])) < 1e-9


def test_relative_strength_nan_without_benchmark():
    close = _ramp()
    rs = F.relative_strength(close, None, window=126)
    assert rs.isna().all()


def test_ma_distance_atr_sign():
    close = _ramp()
    high = close * 1.01
    low = close * 0.99
    # Steady uptrend -> price sits above its MA -> positive extension.
    d = F.ma_distance_atr(close, 20, 20, high, low)
    assert d.iloc[-1] > 0


def test_trailing_percentile_bounds_and_monotone():
    close = _ramp()
    p = F.trailing_percentile(close, window=252)
    last = float(p.iloc[-1])
    assert 0.0 <= last <= 1.0
    # In a monotone uptrend the latest value is the window max -> percentile == 1.
    assert last == pytest.approx(1.0)


def test_point_in_time_factor_values_stable():
    """Appending a future row must not change earlier factor values (no look-ahead)."""
    close = _ramp(n=400)
    p_full = F.vol_adjusted_return(close)
    p_short = F.vol_adjusted_return(close.iloc[:-5])
    common = p_short.index
    a = p_full.reindex(common).iloc[-10:]
    b = p_short.iloc[-10:]
    pd.testing.assert_series_equal(a, b, check_names=False)


def test_overext_band_thresholds():
    cfg = MomentumConfig.improved()
    assert overext_band(10.0, cfg) == "normal"
    assert overext_band(65.0, cfg) == "reduced"
    assert overext_band(90.0, cfg) == "wait"
    assert overext_band(None, cfg) == "normal"


# ════════════════════════════════════════════════════════════════════════
# Improved cross-sectional combiner
# ════════════════════════════════════════════════════════════════════════


def _raw(sym, vam, elig=True, overext=10.0, closeness=-0.05):
    return {
        "symbol": sym, "as_of": pd.Timestamp("2024-01-02"),
        "last_close": 100.0, "latest_50dma": 95.0, "latest_200dma": 90.0,
        "eligible": elig, "overextension": overext, "overext_band": overext_band(overext, MomentumConfig.improved()),
        "raw": {"vam_12_1": vam, "vam_6_1": vam, "rel_strength": 0.0, "closeness_52w": closeness},
    }


def test_score_universe_ranks_by_core():
    raw = {"A": _raw("A", 3.0), "B": _raw("B", 1.0), "C": _raw("C", -1.0)}
    res = score_universe(raw, MomentumConfig.improved())
    assert res["A"].score > res["B"].score > res["C"].score
    assert res["A"].score == 100 and res["C"].score == 0  # percentile extremes


def test_score_universe_gates_out_ineligible():
    raw = {"A": _raw("A", 3.0, elig=True), "B": _raw("B", 5.0, elig=False)}
    res = score_universe(raw, MomentumConfig.improved())
    assert res["B"].score == 0 and res["B"].stage == "No Trend"
    assert res["A"].score > 0


def test_score_universe_overext_band_labels():
    raw = {"A": _raw("A", 3.0, overext=90.0), "B": _raw("B", 1.0, overext=10.0)}
    res = score_universe(raw, MomentumConfig.improved())
    assert res["A"].stage == "Extended (wait)"
    assert res["A"].overext_band == "wait"


def test_synthetic_universe_end_to_end(synthetic_ohlcv):
    panels = {
        "UP": build_panel("UP", synthetic_ohlcv),
        "DN": build_panel("DN", synthetic_ohlcv.iloc[::-1].sort_index()),
    }
    res = score_momentum_universe(panels, MomentumConfig.improved())
    assert set(res) <= {"UP", "DN"}
    for ms in res.values():
        assert 0 <= ms.score <= 100
        assert ms.overext_band in {"normal", "reduced", "wait"}


def test_compute_momentum_frame_columns(synthetic_ohlcv):
    frame = compute_momentum_frame(build_panel("X", synthetic_ohlcv), MomentumConfig.improved())
    for col in ("vam_12_1", "vam_6_1", "rel_strength", "closeness_52w",
                "overextension", "eligible", "close", "sma50", "sma200"):
        assert col in frame.columns
    raw = momentum_raw_latest(build_panel("X", synthetic_ohlcv), MomentumConfig.improved())
    assert raw is not None and "raw" in raw
