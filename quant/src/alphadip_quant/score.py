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

    # ════════════════════════════════════════════════════════════════════════
    # Experiment toggles (used by profile="legacy_ext" — _legacy_extended_frame)
    # All default to off so existing profiles are unchanged. Set via experiment
    # classmethods like ScoreConfig.exp_E1(), etc.
    # ════════════════════════════════════════════════════════════════════════

    # Legacy-extended: additional weighted oversold factors
    legacy_ext_use_spy_residual: bool = False
    legacy_ext_w_spy_residual: float = 0.15
    legacy_ext_use_atr_dist: bool = False
    legacy_ext_w_atr_dist: float = 0.20

    # Legacy-extended: hard gates (zero out score when gate fails)
    legacy_ext_use_required_pullback: bool = False  # close <= 0.95 * 50d_max
    legacy_ext_required_pullback_pct: float = 0.05
    legacy_ext_required_pullback_window: int = 50
    legacy_ext_use_200ma_gate: bool = False         # close > SMA(200)
    legacy_ext_use_momentum_confirm: bool = False   # 5d_ret > -2% AND prev candle green
    legacy_ext_use_spy_dd_gate: bool = False        # SPY > 5% below its 60d high
    legacy_ext_spy_dd_pct: float = 0.05
    legacy_ext_spy_dd_window: int = 60
    legacy_ext_use_cci_gate: bool = False           # CCI(20) < -100
    legacy_ext_cci_thresh: float = -100.0

    # Improved-extended: alternative oversold factor toggles
    improved_use_bollinger_pctb: bool = False       # swap in for w_range component
    improved_use_stoch_k: bool = False              # add as 5th oversold factor
    w_stoch_k: float = 0.20

    @classmethod
    def legacy(cls) -> "ScoreConfig":
        return cls(profile="legacy")

    @classmethod
    def improved(cls) -> "ScoreConfig":
        return cls(profile="improved")

    @classmethod
    def v2_t2_combo_baseline(cls) -> "ScoreConfig":
        c = cls(profile="legacy_ext"); c.legacy_w_range = 0.40; c.legacy_w_rsi = 0.40; c.legacy_w_trend = 0.20; c.legacy_w_volume = 0.0; c.legacy_ext_use_atr_dist = True; c.legacy_ext_w_atr_dist = 0.20; return c

    @classmethod
    def v2_t2_atr015(cls) -> "ScoreConfig":
        c = cls(profile="legacy_ext"); c.legacy_w_range = 0.40; c.legacy_w_rsi = 0.40; c.legacy_w_trend = 0.20; c.legacy_w_volume = 0.0; c.legacy_ext_use_atr_dist = True; c.legacy_ext_w_atr_dist = 0.15; return c

    @classmethod
    def v2_t2_atr025(cls) -> "ScoreConfig":
        c = cls(profile="legacy_ext"); c.legacy_w_range = 0.40; c.legacy_w_rsi = 0.40; c.legacy_w_trend = 0.20; c.legacy_w_volume = 0.0; c.legacy_ext_use_atr_dist = True; c.legacy_ext_w_atr_dist = 0.25; return c

    @classmethod
    def v2_t2_vol005(cls) -> "ScoreConfig":
        c = cls(profile="legacy_ext"); c.legacy_w_range = 0.40; c.legacy_w_rsi = 0.40; c.legacy_w_trend = 0.20; c.legacy_w_volume = 0.05; c.legacy_ext_use_atr_dist = True; c.legacy_ext_w_atr_dist = 0.20; return c

    @classmethod
    def v2_t2_bt60(cls) -> "ScoreConfig":
        c = cls(profile="legacy_ext"); c.buy_threshold = 60.0; c.legacy_w_range = 0.40; c.legacy_w_rsi = 0.40; c.legacy_w_trend = 0.20; c.legacy_w_volume = 0.0; c.legacy_ext_use_atr_dist = True; c.legacy_ext_w_atr_dist = 0.20; return c

    @classmethod
    def v2_t2_bt70(cls) -> "ScoreConfig":
        c = cls(profile="legacy_ext"); c.buy_threshold = 70.0; c.legacy_w_range = 0.40; c.legacy_w_rsi = 0.40; c.legacy_w_trend = 0.20; c.legacy_w_volume = 0.0; c.legacy_ext_use_atr_dist = True; c.legacy_ext_w_atr_dist = 0.20; return c

    @classmethod
    def exp_A4_legacy_bt70(cls) -> "ScoreConfig":
        c = cls(profile="legacy"); c.buy_threshold = 70.0; return c

    @classmethod
    def exp_C1_improved_rsi2_only(cls) -> "ScoreConfig":
        c = cls(profile="improved"); c.w_ibs = 0.0; c.w_atr_dist = 0.0; c.w_range = 0.0; c.w_rsi2 = 1.0; return c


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
    # Range factor: by default use legacy_range_score; experiment branches may swap in
    # Bollinger %B by setting cfg.improved_use_bollinger_pctb=True.
    if cfg.use_range_orthogonalized:
        range_raw = (F.bollinger_pctb(close) if cfg.improved_use_bollinger_pctb
                     else F.legacy_range_score(high, low, close, cfg.legacy_range_period))
    else:
        range_raw = None
    # Optional 5th oversold factor: smoothed Stochastic %K (already negated so high = oversold).
    stoch_raw = F.stochastic_k(high, low, close) if cfg.improved_use_stoch_k else None

    # z-score each factor against its own trailing distribution.
    def z(s):
        return rolling_zscore(s, cfg.z_window, cfg.z_cap) if s is not None else None

    z_ibs, z_rsi2, z_atr = z(ibs_raw), z(rsi2_raw), z(atr_raw)
    z_stoch = z(stoch_raw)

    # Orthogonalize range against RSI2 z to kill the ~70% oversold double-count.
    if range_raw is not None:
        z_range = rolling_zscore(range_raw, cfg.z_window, cfg.z_cap)
        if z_rsi2 is not None:
            z_range = rolling_zscore(rolling_orthogonalize(z_range, z_rsi2, cfg.z_window),
                                     cfg.z_window, cfg.z_cap)
    else:
        z_range = None

    parts, weights = [], []
    factor_specs = [
        (z_ibs, cfg.w_ibs),
        (z_rsi2, cfg.w_rsi2),
        (z_atr, cfg.w_atr_dist),
        (z_range, cfg.w_range),
        (z_stoch, cfg.w_stoch_k),
    ]
    for zf, w in factor_specs:
        if zf is not None and w > 0:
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
# Legacy-extended composition (experiment-base extension)
#
# Reproduces the legacy formula and adds composable optional features:
#   * Weighted additions: spy-residual, ATR-distance
#   * Hard gates: required-pullback, 200ma, momentum-confirm, SPY-drawdown, CCI
#
# All toggles default off, so calling this with an unmodified cfg produces the
# legacy score. Used by Group E/F/H/I/K experiment branches.
# ════════════════════════════════════════════════════════════════════════


def _legacy_extended_frame(panel: Panel, cfg: ScoreConfig) -> pd.DataFrame:
    df = panel.df
    close = df["adj_close"]
    high, low, vol = df["high"], df["low"], df["volume"]

    rng = F.legacy_range_score(high, low, close, cfg.legacy_range_period)
    rsi = F.legacy_rsi_score(close, cfg.legacy_rsi_period)
    trend = F.legacy_trend_score(close, cfg.legacy_trend_fast, cfg.legacy_trend_slow)
    volsc = F.legacy_volume_score(close, vol, cfg.legacy_vol_period)

    components: list[tuple[pd.Series, float]] = [
        (rng, cfg.legacy_w_range),
        (rsi, cfg.legacy_w_rsi),
        (trend, cfg.legacy_w_trend),
        (volsc, cfg.legacy_w_volume),
    ]

    # Optional weighted additions ------------------------------------------------------------
    if cfg.legacy_ext_use_spy_residual and panel.spy_close is not None:
        resid = F.residual_vs_spy(close, panel.spy_close, cfg.vol_window)
        # Map residual to 0-100: positive (outperforming SPY) is bullish.
        # Scale: ±10% residual maps to ±50, then shifted around 50.
        resid_score = (50.0 + resid * 500.0).clip(lower=0.0, upper=100.0).fillna(50.0)
        components.append((resid_score, cfg.legacy_ext_w_spy_residual))

    if cfg.legacy_ext_use_atr_dist:
        atr_d = F.atr_distance(close, cfg.atr_ma_period, cfg.atr_period, high, low)
        # atr_distance returns positive ATR-multiples below MA — clip to 0-100.
        atr_score = (atr_d * 25.0).clip(lower=0.0, upper=100.0).fillna(0.0)
        components.append((atr_score, cfg.legacy_ext_w_atr_dist))

    # Weighted sum — normalize so the result stays on a [0, 100] scale even if active
    # weights don't sum to 1 (e.g. when legacy_w_volume=0 in some variants).
    total_w = sum(w for _, w in components) or 1.0
    score = sum(s * w for s, w in components) / total_w

    # Optional hard gates --------------------------------------------------------------------
    gate = pd.Series(True, index=df.index)

    if cfg.legacy_ext_use_required_pullback:
        roll_max = close.rolling(cfg.legacy_ext_required_pullback_window,
                                 min_periods=10).max()
        gate = gate & (close <= roll_max * (1.0 - cfg.legacy_ext_required_pullback_pct))

    if cfg.legacy_ext_use_200ma_gate:
        sma200 = F.sma(close, cfg.trend_period)
        gate = gate & (close > sma200).fillna(False)

    if cfg.legacy_ext_use_momentum_confirm:
        five_day_ret = close.pct_change(5)
        prev_open = df["open"].shift(1)
        prev_close = close.shift(1)
        green = (prev_close > prev_open).fillna(False)
        gate = gate & ((five_day_ret > -0.02).fillna(False) & green)

    if cfg.legacy_ext_use_spy_dd_gate and panel.spy_close is not None:
        spy = panel.spy_close.reindex(close.index).ffill()
        spy_hi = spy.rolling(cfg.legacy_ext_spy_dd_window, min_periods=10).max()
        spy_dd = spy / spy_hi - 1.0
        gate = gate & (spy_dd <= -cfg.legacy_ext_spy_dd_pct).fillna(False)

    if cfg.legacy_ext_use_cci_gate:
        cci = F.cci(high, low, close)
        gate = gate & (cci < cfg.legacy_ext_cci_thresh).fillna(False)

    score = score.where(gate, 0.0)

    return pd.DataFrame(
        {"range": rng, "rsi": rsi, "trend": trend, "volume": volsc,
         "score": score, "gate": gate},
        index=df.index,
    )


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
    if cfg.profile == "legacy_ext":
        return _legacy_extended_frame(panel, cfg)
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
