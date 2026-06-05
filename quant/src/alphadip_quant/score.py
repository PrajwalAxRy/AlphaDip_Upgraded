"""Scoring composition + ScoreConfig — the single source of truth.

Two profiles selectable via ScoreConfig.profile:
  * "legacy"   — reproduces today's dashboard score EXACTLY (golden test target).
  * "improved" — evidence-based: z-scored/orthogonalized oversold factors + IBS +
                 RSI(2) + ATR-distance, volume gate, and regime/conditioning filters.

Both return (score 0-100, label in {BUY,DCA,WAIT}, components dict). Labels and the
65/45 cutoffs are preserved so the frontend CSS keeps working unchanged.
"""
from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np
import pandas as pd

from . import factors as F
from .datatypes import Panel
from .normalization import rolling_orthogonalize, rolling_zscore

LABEL_BUY = "BUY"
LABEL_DCA = "DCA"
LABEL_WAIT = "WAIT"


@dataclass
class ScoreConfig:
    profile: str = "legacy"

    # Decision thresholds (shared by both profiles; frontend depends on these labels).
    buy_threshold: float = 65.0
    dca_threshold: float = 45.0
    min_rows: int = 5

    # ---- Legacy weights / periods ----
    legacy_w_range: float = 0.35
    legacy_w_rsi: float = 0.35
    legacy_w_trend: float = 0.20
    legacy_w_volume: float = 0.10
    legacy_range_period: int = 21
    legacy_rsi_period: int = 14
    legacy_vol_period: int = 21
    legacy_trend_fast: int = 20
    legacy_trend_slow: int = 50

    # ---- Improved factor toggles ----
    use_ibs: bool = True
    use_rsi2: bool = True
    use_atr_distance: bool = True
    use_range_orthogonalized: bool = True
    use_volume_gate: bool = True
    use_trend_filter: bool = True
    use_vol_regime: bool = True
    use_pth_turnover: bool = True
    use_spy_residual: bool = True
    use_earnings_mask: bool = True

    # ---- Improved factor weights (on z-scored oversold factors) ----
    w_ibs: float = 0.30
    w_rsi2: float = 0.30
    w_atr_dist: float = 0.25
    w_range: float = 0.15

    # ---- Improved params ----
    z_window: int = 252
    z_cap: float = 3.0
    atr_ma_period: int = 50
    atr_period: int = 14
    trend_period: int = 200
    vol_window: int = 20
    pth_window: int = 252
    earnings_window: int = 3
    earnings_drop_thresh: float = -0.05
    # PTH/turnover conditioning: full reversal weight at/below this PTH, tapering to 0
    # as price approaches the 52-week high (momentum zone).
    pth_full: float = 0.80
    pth_zero: float = 0.98

    @classmethod
    def legacy(cls) -> "ScoreConfig":
        return cls(profile="legacy")

    @classmethod
    def improved(cls) -> "ScoreConfig":
        return cls(profile="improved")


# ════════════════════════════════════════════════════════════════════════
# Legacy composition (exact reproduction of today's dashboard)
# ════════════════════════════════════════════════════════════════════════


def _legacy_frame(panel: Panel, cfg: ScoreConfig) -> pd.DataFrame:
    df = panel.df
    close = df["adj_close"]
    rng = F.legacy_range_score(df["high"], df["low"], close, cfg.legacy_range_period)
    rsi = F.legacy_rsi_score(close, cfg.legacy_rsi_period)
    trend = F.legacy_trend_score(close, cfg.legacy_trend_fast, cfg.legacy_trend_slow)
    vol = F.legacy_volume_score(close, df["volume"], cfg.legacy_vol_period)
    score = (
        rng * cfg.legacy_w_range
        + rsi * cfg.legacy_w_rsi
        + trend * cfg.legacy_w_trend
        + vol * cfg.legacy_w_volume
    )
    return pd.DataFrame(
        {"range": rng, "rsi": rsi, "trend": trend, "volume": vol, "score": score},
        index=df.index,
    )


# ════════════════════════════════════════════════════════════════════════
# Improved composition
# ════════════════════════════════════════════════════════════════════════


def _improved_frame(panel: Panel, cfg: ScoreConfig) -> pd.DataFrame:
    df = panel.df
    close = df["adj_close"]
    high, low, vol = df["high"], df["low"], df["volume"]

    # Raw oversold factors (higher = more oversold = more bullish for mean reversion).
    ibs_raw = -F.ibs(high, low, close) if cfg.use_ibs else None              # low IBS bullish -> negate
    rsi2_raw = -F.rsi2(close) if cfg.use_rsi2 else None                      # low RSI2 bullish -> negate
    atr_raw = F.atr_distance(close, cfg.atr_ma_period, cfg.atr_period, high, low) if cfg.use_atr_distance else None
    range_raw = F.legacy_range_score(high, low, close, cfg.legacy_range_period) if cfg.use_range_orthogonalized else None

    # z-score each factor against its own trailing distribution.
    def z(s):
        return rolling_zscore(s, cfg.z_window, cfg.z_cap) if s is not None else None

    z_ibs, z_rsi2, z_atr = z(ibs_raw), z(rsi2_raw), z(atr_raw)

    # Orthogonalize range against RSI2 z to kill the ~70% oversold double-count.
    if range_raw is not None:
        z_range = rolling_zscore(range_raw, cfg.z_window, cfg.z_cap)
        if z_rsi2 is not None:
            z_range = rolling_zscore(rolling_orthogonalize(z_range, z_rsi2, cfg.z_window),
                                     cfg.z_window, cfg.z_cap)
    else:
        z_range = None

    parts, weights = [], []
    for zf, w in ((z_ibs, cfg.w_ibs), (z_rsi2, cfg.w_rsi2), (z_atr, cfg.w_atr_dist), (z_range, cfg.w_range)):
        if zf is not None:
            parts.append(zf.fillna(0.0) * w)
            weights.append(w)
    wsum = sum(weights) or 1.0
    composite_z = sum(parts) / wsum if parts else pd.Series(0.0, index=df.index)

    # Map composite z (~[-3,3]) to 0..100 via a logistic; z=0 -> 50.
    base = 100.0 / (1.0 + np.exp(-composite_z))

    # Multipliers: volume gate (amplify capitulation) and vol-regime scaler.
    mult = pd.Series(1.0, index=df.index)
    if cfg.use_volume_gate:
        mult = mult * F.volume_gate(close, vol, cfg.legacy_vol_period)
    if cfg.use_vol_regime:
        mult = mult * F.vol_regime_scaler(close, cfg.vol_window, cfg.z_window)

    score = (base * mult).clip(lower=0.0, upper=100.0)

    # PTH/turnover conditioning: taper reversal weight toward the 52-week high.
    if cfg.use_pth_turnover:
        pth = F.price_to_52w_high(close, cfg.pth_window)
        taper = ((cfg.pth_zero - pth) / (cfg.pth_zero - cfg.pth_full)).clip(lower=0.0, upper=1.0)
        # Blend toward 50 (neutral) as we near the high; missing PTH -> no taper.
        score = (50.0 + (score - 50.0) * taper.fillna(1.0)).clip(lower=0.0, upper=100.0)

    # Hard gates -> force WAIT-ish (zero score).
    gate = pd.Series(True, index=df.index)
    if cfg.use_trend_filter:
        gate = gate & F.trend_filter_200(close, cfg.trend_period).fillna(False)
    if cfg.use_earnings_mask:
        knife = F.earnings_drop_mask(close, panel.earnings_dates,
                                     cfg.earnings_window, cfg.earnings_drop_thresh)
        gate = gate & (~knife)
    score = score.where(gate, 0.0)

    out = pd.DataFrame({"score": score, "composite_z": composite_z, "multiplier": mult,
                        "gate": gate}, index=df.index)
    if cfg.use_spy_residual:
        out["spy_residual"] = F.residual_vs_spy(close, panel.spy_close, cfg.vol_window)
    return out


# ════════════════════════════════════════════════════════════════════════
# Public API
# ════════════════════════════════════════════════════════════════════════


def label_for(score: float, cfg: ScoreConfig) -> str:
    if score >= cfg.buy_threshold:
        return LABEL_BUY
    if score >= cfg.dca_threshold:
        return LABEL_DCA
    return LABEL_WAIT


def compute_factor_frame(panel: Panel, cfg: ScoreConfig | None = None) -> pd.DataFrame:
    """Full-history factor + score frame. Used by the backtester (slice per date)."""
    cfg = cfg or ScoreConfig.legacy()
    if cfg.profile == "legacy":
        return _legacy_frame(panel, cfg)
    return _improved_frame(panel, cfg)


def compute_confidence_latest(
    panel: Panel, cfg: ScoreConfig | None = None
) -> tuple[float | None, str | None, dict]:
    """Live convenience: score the most recent row. Returns (score, label, components).

    Returns (None, None, {}) when there is insufficient data or the score is undefined
    (mirrors the legacy backend contract so callers/None-handling stay the same).
    """
    cfg = cfg or ScoreConfig.legacy()
    if panel is None or len(panel) < cfg.min_rows:
        return None, None, {}

    frame = compute_factor_frame(panel, cfg)
    last = frame.iloc[-1]
    raw = last.get("score")
    if raw is None or not np.isfinite(raw):
        return None, None, {}

    score = round(float(raw), 1)
    label = label_for(score, cfg)
    components = {k: (round(float(v), 4) if isinstance(v, (int, float, np.floating)) and np.isfinite(v) else None)
                 for k, v in last.items()}
    return score, label, components
