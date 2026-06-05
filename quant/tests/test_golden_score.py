"""Golden test: the `legacy` ScoreConfig must reproduce the ORIGINAL dashboard score.

We inline the original _compute_confidence logic (from backend/app/services/
market_data.py before the refactor) and assert alphadip_quant's legacy profile returns
the same score and label. This is the safety net for the validate-then-flip rollout.
"""
from __future__ import annotations

import math

import numpy as np
import pandas as pd

from alphadip_quant import ScoreConfig, build_panel, compute_confidence_latest


def _original_compute_confidence(series: pd.Series, history: pd.DataFrame):
    """Verbatim port of the pre-refactor backend _compute_confidence."""
    try:
        period = 21
        close = series.iloc[-period:]
        if len(close) < 5:
            return None, None
        current_price = float(close.iloc[-1])

        raw_high = history["High"].squeeze() if "High" in history.columns else close
        raw_low = history["Low"].squeeze() if "Low" in history.columns else close
        month_high = float(raw_high.iloc[-period:].max())
        month_low = float(raw_low.iloc[-period:].min())
        range_span = month_high - month_low
        if range_span <= 0:
            return None, None
        range_pct = ((current_price - month_low) / range_span) * 100

        delta = series.diff()
        gain = delta.clip(lower=0).rolling(14).mean()
        loss = (-delta.clip(upper=0)).rolling(14).mean()
        rsi_series = 100 - (100 / (1 + gain / loss))
        rsi = float(rsi_series.iloc[-1])
        if not math.isfinite(rsi):
            rsi = 50.0

        sma20 = float(series.rolling(20).mean().iloc[-1])
        sma50 = float(series.rolling(50).mean().iloc[-1])
        in_uptrend = sma20 > sma50

        volume_score = 50.0
        if "Volume" in history.columns:
            vol = history["Volume"].squeeze().dropna()
            if len(vol) >= 2:
                vol_ratio = float(vol.iloc[-1]) / float(vol.iloc[-period:].mean())
                price_fell = float(series.iloc[-1]) < float(series.iloc[-2])
                volume_score = min(100.0, vol_ratio * 50.0) if price_fell else 50.0

        range_score = max(0.0, 100.0 - range_pct)
        rsi_score = max(0.0, min(100.0, (70.0 - rsi) * 2.0))
        trend_score = 65.0 if in_uptrend else 35.0

        score = round(
            range_score * 0.35 + rsi_score * 0.35 + trend_score * 0.20 + volume_score * 0.10,
            1,
        )
        if score >= 65:
            label = "BUY"
        elif score >= 45:
            label = "DCA"
        else:
            label = "WAIT"
        return score, label
    except Exception:
        return None, None


def test_legacy_matches_original_on_full_history(synthetic_ohlcv):
    history = synthetic_ohlcv
    series = history["Adj Close"]

    orig_score, orig_label = _original_compute_confidence(series, history)

    panel = build_panel("TEST", history)
    new_score, new_label, _ = compute_confidence_latest(panel, ScoreConfig.legacy())

    assert orig_score is not None and new_score is not None
    assert new_score == orig_score, f"{new_score} != {orig_score}"
    assert new_label == orig_label


def test_legacy_matches_original_across_many_windows(synthetic_ohlcv):
    """Slide the as-of point; legacy profile must match the original at every cut."""
    history = synthetic_ohlcv
    mismatches = []
    for end in range(60, len(history), 7):
        h = history.iloc[:end]
        s = h["Adj Close"]
        o_score, o_label = _original_compute_confidence(s, h)
        panel = build_panel("TEST", h)
        n_score, n_label, _ = compute_confidence_latest(panel, ScoreConfig.legacy())
        if (o_score, o_label) != (n_score, n_label):
            mismatches.append((end, o_score, n_score, o_label, n_label))
    assert not mismatches, f"{len(mismatches)} mismatches, first few: {mismatches[:5]}"
