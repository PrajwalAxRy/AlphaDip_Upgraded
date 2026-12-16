"""Momentum scoring — config-driven profiles (legacy + improved), the momentum sibling
of the mean-reversion ``score.py`` engine.

Two profiles, selected via ``MomentumConfig.profile``:
  * "legacy"   — reproduces today's dashboard momentum score EXACTLY (golden-test target).
                 Per-name, absolute 0-100, with the old penalty/bonus stack.
  * "improved" — evidence-based, CROSS-SECTIONAL: a risk-adjusted core rank (vol-adjusted
                 12-1 + 6-1 momentum, relative strength, proximity to the 52w high),
                 z-scored across the universe and mapped to a 0-100 percentile, behind a
                 trend gate. The blunt "near the 52w high = late" penalty is GONE from the
                 rank; overextension is split out into a separate per-name entry/size gate.

Why cross-sectional: the improved rank is universe-relative, so it cannot be produced from
one panel in isolation. The production path is therefore two-pass:
  Pass A — ``momentum_raw_latest(panel, cfg)``      (per-name raw factors + overextension)
  Pass B — ``score_universe(raw_by_symbol, cfg)``   (z across names → 0-100 percentile)
The backtester uses the full-history analogues ``compute_momentum_frame`` +
``cross_sectional_score_frames`` so the live score and the validated score share one path.

``score_momentum(panel, cfg)`` (re-exported from ``score.py``) dispatches on profile and
returns a single :class:`MomentumScore`. For the improved profile a single panel yields a
STANDALONE score (own-trailing z, not cross-sectional) — fine as a fallback/diagnostic; the
scanner and backtester use the cross-sectional functions for the authoritative number.
"""
from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np
import pandas as pd

from . import factors as F
from .datatypes import MomentumScore, Panel
from .normalization import rolling_zscore

_MIN_MOMENTUM_ROWS = 250  # need ~1 year for 12-1 momentum + 200dma


@dataclass
class MomentumConfig:
    profile: str = "legacy"

    # ── Stage / pick thresholds (shared; frontend depends on these) ──
    top_pick_score: float = 85.0
    strong_rally_score: float = 80.0
    trending_score: float = 65.0
    neutral_score: float = 50.0

    # ── Improved core-rank weights (applied to cross-sectional z-scores) ──
    w_vam_12_1: float = 0.50      # vol-adjusted 12-1 momentum
    w_vam_6_1: float = 0.20       # vol-adjusted 6-1 momentum
    w_rel_strength: float = 0.15  # relative strength vs benchmark / sector ETF
    w_closeness_52w: float = 0.15 # proximity to the 52-week high (signed dist, higher=closer)

    # ── Improved core-rank periods ──
    vam_long_lookback: int = 252
    vam_short_lookback: int = 126
    vam_skip: int = 21
    rs_window: int = 126
    z_window: int = 252           # standalone (per-name) trailing z window
    z_cap: float = 3.0

    # ── Trend gate ──
    trend_period: int = 200
    trend_fast: int = 50
    require_50_above_200: bool = True
    gate_mode: str = "exclude"    # "exclude" (drop from rank) | "downweight"
    gate_downweight: float = 0.25 # score multiplier when gate fails and gate_mode="downweight"

    # ── Overextension (per-name, own-history percentile blend) ──
    overext_ma_fast: int = 20
    overext_ma_slow: int = 50
    overext_atr_period: int = 20
    overext_rsi_period: int = 14
    overext_ret_window: int = 21
    overext_pct_window: int = 252
    overext_w_ma_fast: float = 0.35
    overext_w_ma_slow: float = 0.25
    overext_w_rsi: float = 0.20
    overext_w_ret: float = 0.20
    overext_band_reduced: float = 60.0
    overext_band_wait: float = 80.0

    # ── Fundamental blend (populated by later phases; 0 = price-only) ──
    # Extra cross-sectional z-scored factors are passed to the combiner with these weights.
    w_revision: float = 0.0
    w_quality: float = 0.0
    w_valuation: float = 0.0

    @classmethod
    def legacy(cls) -> "MomentumConfig":
        return cls(profile="legacy")

    @classmethod
    def improved(cls) -> "MomentumConfig":
        return cls(profile="improved")


# ════════════════════════════════════════════════════════════════════════
# Legacy profile — EXACT reproduction of the original score_momentum().
# (Moved verbatim from score.py; do not "improve" — it is the golden baseline.)
# ════════════════════════════════════════════════════════════════════════


def _legacy_stage_label(score: float, components: dict, fifty_above_two_hundred: bool) -> str:
    days_above = components.get("days_above_50dma", 0) or 0
    above_50 = components.get("dist_from_50dma", 0.0) or 0.0
    pth_dist = components.get("dist_from_52w_high", -1.0) or -1.0
    rsi_val = components.get("rsi_14", 50.0) or 50.0

    if not fifty_above_two_hundred:
        return "No Trend"
    if rsi_val > 80 or pth_dist > -0.02 or above_50 > 0.25 or days_above > 150:
        return "Stretched/Late"
    if score >= 80:
        return "Strong Rally"
    if score >= 65:
        if -0.07 <= pth_dist <= -0.03:
            return "Pullback in Uptrend"
        return "Trending"
    if score >= 50:
        return "Neutral"
    return "No Trend"


def score_momentum_legacy(panel: Panel) -> MomentumScore | None:
    """The original per-name momentum score (golden baseline). Returns None on short history."""
    if panel is None or len(panel) < _MIN_MOMENTUM_ROWS:
        return None

    df = panel.df
    close = df["adj_close"]

    m_12_1 = F.mom_12_1(close)
    dist_52w = F.dist_from_52w_high(close)
    dist_50 = F.dist_from_50dma(close)
    rsi_band = F.rsi_health_band(close)
    gc = F.golden_cross(close)
    days_above = F.days_above_50dma(close)
    rsi_full = F.rsi_wilder(close, 14)
    sma_50 = F.sma(close, 50)
    sma_200 = F.sma(close, 200)

    last = close.index[-1]
    last_close = float(close.iloc[-1])
    last_m121 = float(m_12_1.iloc[-1]) if np.isfinite(m_12_1.iloc[-1]) else None
    last_d52 = float(dist_52w.iloc[-1]) if np.isfinite(dist_52w.iloc[-1]) else None
    last_d50 = float(dist_50.iloc[-1]) if np.isfinite(dist_50.iloc[-1]) else None
    last_rsi = float(rsi_full.iloc[-1]) if np.isfinite(rsi_full.iloc[-1]) else 50.0
    last_band = float(rsi_band.iloc[-1])
    last_gc = float(gc.iloc[-1])
    last_days = float(days_above.iloc[-1])
    last_50dma = float(sma_50.iloc[-1]) if np.isfinite(sma_50.iloc[-1]) else None
    last_200dma = float(sma_200.iloc[-1]) if np.isfinite(sma_200.iloc[-1]) else None

    if last_m121 is None or last_d52 is None or last_d50 is None:
        return None

    s_m121 = float(np.clip(50.0 + last_m121 * 83.0, 0.0, 100.0))
    s_d52 = float(np.clip(100.0 + last_d52 * (100.0 / 0.30), 0.0, 100.0))
    s_d50 = float(np.clip(50.0 + last_d50 * 300.0, 0.0, 100.0))
    s_band = 70.0 * last_band + 50.0 * (1.0 - last_band)
    s_gc = 65.0 * last_gc + 40.0 * (1.0 - last_gc)

    raw_composite = (
        0.30 * s_m121 + 0.25 * s_d52 + 0.20 * s_d50 + 0.10 * s_band + 0.15 * s_gc
    )

    penalty = 0.0
    if last_rsi > 80:
        penalty += 20.0
    elif last_rsi > 75:
        penalty += 10.0
    if last_d52 is not None and last_d52 > -0.02:
        penalty += 25.0
    if last_d50 is not None and last_d50 > 0.25:
        penalty += 20.0
    if last_d50 is not None and last_d50 > 0.15:
        penalty += 8.0
    if last_days > 150:
        penalty += 15.0
    elif last_days > 100:
        penalty += 5.0

    bonus = 0.0
    if len(close) >= 11:
        ten_ago = float(close.iloc[-11])
        if ten_ago > 0:
            pullback_recovery = (last_close - ten_ago) / ten_ago
            if 0.01 <= pullback_recovery <= 0.05 and last_d50 > 0:
                bonus += 10.0

    score_raw = raw_composite - penalty + bonus
    score = int(round(float(np.clip(score_raw, 0.0, 100.0))))

    components = {
        "mom_12_1": round(last_m121, 4),
        "dist_from_52w_high": round(last_d52, 4),
        "dist_from_50dma": round(last_d50, 4),
        "rsi_14": round(last_rsi, 2),
        "rsi_health_band": last_band,
        "golden_cross_active": bool(last_gc),
        "days_above_50dma": int(last_days),
        "raw_composite": round(raw_composite, 2),
        "penalty": round(penalty, 2),
        "bonus": round(bonus, 2),
        "sub_scores": {
            "mom_12_1": round(s_m121, 2),
            "dist_52w_high": round(s_d52, 2),
            "dist_50dma": round(s_d50, 2),
            "rsi_band": round(s_band, 2),
            "golden_cross": round(s_gc, 2),
        },
    }

    fifty_above_two_hundred = bool(
        last_50dma is not None and last_200dma is not None and last_50dma > last_200dma
    )
    return MomentumScore(
        symbol=panel.symbol,
        score=score,
        stage=_legacy_stage_label(float(score), components, fifty_above_two_hundred),
        components=components,
        latest_50dma=last_50dma,
        latest_200dma=last_200dma,
        last_close=last_close,
        as_of=last,
        eligible=fifty_above_two_hundred,
    )


# ════════════════════════════════════════════════════════════════════════
# Improved profile — per-name raw factor frame (Pass A, full history)
# ════════════════════════════════════════════════════════════════════════

# Core raw factors (higher = stronger momentum). z-scored cross-sectionally in Pass B.
CORE_FACTORS = ("vam_12_1", "vam_6_1", "rel_strength", "closeness_52w")
_CORE_WEIGHT_ATTR = {
    "vam_12_1": "w_vam_12_1",
    "vam_6_1": "w_vam_6_1",
    "rel_strength": "w_rel_strength",
    "closeness_52w": "w_closeness_52w",
}


def overextension_frame(panel: Panel, cfg: MomentumConfig) -> pd.Series:
    """Per-name overextension score (0-100, higher = more stretched above its MAs).

    Each input is mapped to its own trailing percentile so they share a 0–1 scale, then
    blended. This is an ENTRY/SIZE gate, not a rank input — it never lowers the core rank.
    """
    df = panel.df
    close, high, low = df["adj_close"], df["high"], df["low"]
    p1 = F.trailing_percentile(
        F.ma_distance_atr(close, cfg.overext_ma_fast, cfg.overext_atr_period, high, low),
        cfg.overext_pct_window)
    p2 = F.trailing_percentile(
        F.ma_distance_atr(close, cfg.overext_ma_slow, cfg.overext_atr_period, high, low),
        cfg.overext_pct_window)
    p3 = F.trailing_percentile(F.rsi_wilder(close, cfg.overext_rsi_period), cfg.overext_pct_window)
    p4 = F.trailing_percentile(F.n_day_return(close, cfg.overext_ret_window), cfg.overext_pct_window)
    blend = (cfg.overext_w_ma_fast * p1 + cfg.overext_w_ma_slow * p2
             + cfg.overext_w_rsi * p3 + cfg.overext_w_ret * p4)
    return (blend * 100.0).clip(lower=0.0, upper=100.0)


def overext_band(overext: float | None, cfg: MomentumConfig) -> str:
    if overext is None or not np.isfinite(overext):
        return "normal"
    if overext >= cfg.overext_band_wait:
        return "wait"
    if overext >= cfg.overext_band_reduced:
        return "reduced"
    return "normal"


def compute_momentum_frame(panel: Panel, cfg: MomentumConfig) -> pd.DataFrame:
    """Full-history per-name factor frame for the improved profile (Pass A).

    Columns: the four CORE_FACTORS (raw), ``overextension`` (0-100), and ``eligible``
    (trend gate bool), plus ``close``/``sma50``/``sma200`` for downstream exits. Point-in-
    time safe; the backtester slices a row per date, the scanner takes the last row.
    """
    df = panel.df
    close = df["adj_close"]

    vam_12_1 = F.vol_adjusted_return(close, cfg.vam_long_lookback, cfg.vam_skip, cfg.vam_long_lookback)
    vam_6_1 = F.vol_adjusted_return(close, cfg.vam_short_lookback, cfg.vam_skip, cfg.vam_short_lookback)
    rel = F.relative_strength(close, panel.spy_close, cfg.rs_window)
    closeness = F.dist_from_52w_high(close)   # signed (<=0); higher = closer to high = stronger

    sma50 = F.sma(close, cfg.trend_fast)
    sma200 = F.sma(close, cfg.trend_period)
    above_200 = close > sma200
    eligible = above_200 if not cfg.require_50_above_200 else (above_200 & (sma50 > sma200))

    out = pd.DataFrame({
        "vam_12_1": vam_12_1,
        "vam_6_1": vam_6_1,
        "rel_strength": rel,
        "closeness_52w": closeness,
        "overextension": overextension_frame(panel, cfg),
        "eligible": eligible.fillna(False),
        "close": close,
        "sma50": sma50,
        "sma200": sma200,
    }, index=df.index)
    return out


def raw_from_row(symbol: str, row: pd.Series, ts: pd.Timestamp,
                 cfg: MomentumConfig) -> dict | None:
    """Convert one row of ``compute_momentum_frame`` into the Pass-B raw dict.

    Shared by the live scanner (last row) and the backtester (any date) so both feed
    ``score_universe`` identically. None when the long-horizon momentum is undefined.
    """
    if not np.isfinite(row.get("vam_12_1", np.nan)):
        return None

    def fin(x):
        return float(x) if x is not None and np.isfinite(x) else None

    overext = fin(row.get("overextension"))
    return {
        "symbol": symbol,
        "as_of": ts,
        "last_close": fin(row.get("close")),
        "latest_50dma": fin(row.get("sma50")),
        "latest_200dma": fin(row.get("sma200")),
        "eligible": bool(row.get("eligible", False)),
        "overextension": overext,
        "overext_band": overext_band(overext, cfg),
        "raw": {k: fin(row.get(k)) for k in CORE_FACTORS},
    }


def momentum_raw_latest(panel: Panel, cfg: MomentumConfig) -> dict | None:
    """Latest-row raw factors for one symbol (Pass A for the live scanner).

    Returns a dict with the core factors, overextension, eligibility, and the 50/200dma +
    last close the sell layer needs. None on insufficient history.
    """
    if panel is None or len(panel) < _MIN_MOMENTUM_ROWS:
        return None
    frame = compute_momentum_frame(panel, cfg)
    return raw_from_row(panel.symbol, frame.iloc[-1], frame.index[-1], cfg)


# ════════════════════════════════════════════════════════════════════════
# Improved profile — cross-sectional combiner (Pass B)
# ════════════════════════════════════════════════════════════════════════


def _zscore_cross_section(values: dict[str, float | None], cap: float) -> dict[str, float]:
    """z-score a {symbol: value} map across symbols (ignoring None/NaN). Missing -> 0.0."""
    finite = {k: float(v) for k, v in values.items()
              if v is not None and np.isfinite(v)}
    if len(finite) < 2:
        return {k: 0.0 for k in values}
    arr = np.array(list(finite.values()), dtype="float64")
    mu, sd = arr.mean(), arr.std(ddof=1)
    if sd == 0:
        return {k: 0.0 for k in values}
    out = {}
    for k in values:
        v = finite.get(k)
        out[k] = float(np.clip((v - mu) / sd, -cap, cap)) if v is not None else 0.0
    return out


def _percentile_map(composite: dict[str, float]) -> dict[str, float]:
    """Map a {symbol: composite_z} dict to 0-100 cross-sectional percentiles (average rank)."""
    if not composite:
        return {}
    s = pd.Series(composite)
    if len(s) == 1:
        return {s.index[0]: 50.0}
    ranks = s.rank(method="average")
    pct = (ranks - 1.0) / (len(s) - 1.0) * 100.0
    return {k: float(round(v, 0)) for k, v in pct.items()}


def _improved_stage_label(score: float, eligible: bool, band: str,
                          closeness: float | None, cfg: MomentumConfig) -> str:
    if not eligible:
        return "No Trend"
    if band == "wait":
        return "Extended (wait)"
    if band == "reduced":
        return "Extended (size-down)"
    if score >= cfg.strong_rally_score:
        return "Strong Rally"
    if score >= cfg.trending_score:
        if closeness is not None and -0.07 <= closeness <= -0.03:
            return "Pullback in Uptrend"
        return "Trending"
    if score >= cfg.neutral_score:
        return "Neutral"
    return "Lagging"


def score_universe(
    raw_by_symbol: dict[str, dict],
    cfg: MomentumConfig | None = None,
    *,
    extra_factors: dict[str, dict[str, float | None]] | None = None,
) -> dict[str, MomentumScore]:
    """Cross-sectional Pass B: turn per-name raw factors into final MomentumScores.

    ``raw_by_symbol``: {symbol: momentum_raw_latest(...) dict}.
    ``extra_factors``: optional {factor_name: {symbol: value}} for fundamental blends
        (revision/quality/valuation); weighted by cfg.w_revision/w_quality/w_valuation.

    Trend-gate-failing names are scored 0 (or downweighted) and labelled "No Trend"; the
    rest are ranked by the weighted z-composite and mapped to a 0-100 percentile.
    """
    cfg = cfg or MomentumConfig.improved()
    if not raw_by_symbol:
        return {}

    eligible_syms = [s for s, r in raw_by_symbol.items()
                     if (cfg.gate_mode != "exclude" or r.get("eligible"))]
    if not eligible_syms:
        eligible_syms = list(raw_by_symbol.keys()) if cfg.gate_mode != "exclude" else []

    # z-score each core factor across the eligible set.
    z_by_factor: dict[str, dict[str, float]] = {}
    for fac in CORE_FACTORS:
        vals = {s: raw_by_symbol[s].get("raw", {}).get(fac) for s in eligible_syms}
        z_by_factor[fac] = _zscore_cross_section(vals, cfg.z_cap)

    # Optional fundamental factors.
    extra_weight = {"revision": cfg.w_revision, "quality": cfg.w_quality, "valuation": cfg.w_valuation}
    extra_z: dict[str, dict[str, float]] = {}
    if extra_factors:
        for name, vals in extra_factors.items():
            w = extra_weight.get(name, 0.0)
            if w <= 0:
                continue
            extra_z[name] = _zscore_cross_section({s: vals.get(s) for s in eligible_syms}, cfg.z_cap)

    # Weighted composite over present factors (renormalize by active weight).
    composite: dict[str, float] = {}
    for s in eligible_syms:
        parts, wsum = 0.0, 0.0
        for fac in CORE_FACTORS:
            w = getattr(cfg, _CORE_WEIGHT_ATTR[fac])
            if w > 0:
                parts += w * z_by_factor[fac][s]
                wsum += w
        for name, zmap in extra_z.items():
            w = extra_weight[name]
            parts += w * zmap[s]
            wsum += w
        composite[s] = parts / wsum if wsum > 0 else 0.0

    core_pct = _percentile_map({s: composite[s] for s in eligible_syms})

    out: dict[str, MomentumScore] = {}
    for s, r in raw_by_symbol.items():
        is_elig = bool(r.get("eligible"))
        band = r.get("overext_band", "normal")
        closeness = r.get("raw", {}).get("closeness_52w")
        if s in core_pct:
            score = core_pct[s]
            if cfg.gate_mode == "downweight" and not is_elig:
                score *= cfg.gate_downweight
        else:
            score = 0.0  # gated out
        score_i = int(round(float(np.clip(score, 0.0, 100.0))))
        components = {
            "raw": r.get("raw", {}),
            "composite_z": round(composite.get(s, 0.0), 4),
            "core_z_by_factor": {f: round(z_by_factor[f].get(s, 0.0), 4) for f in CORE_FACTORS},
            "overextension": r.get("overextension"),
            "overext_band": band,
            "dist_from_52w_high": closeness,
            "extra_z": {n: round(z.get(s, 0.0), 4) for n, z in extra_z.items()},
        }
        out[s] = MomentumScore(
            symbol=s,
            score=score_i,
            stage=_improved_stage_label(float(score_i), is_elig, band, closeness, cfg),
            components=components,
            latest_50dma=r.get("latest_50dma"),
            latest_200dma=r.get("latest_200dma"),
            last_close=r.get("last_close"),
            as_of=r.get("as_of"),
            core_rank=round(float(score), 1),
            overextension=r.get("overextension"),
            overext_band=band,
            eligible=is_elig,
        )
    return out


def score_momentum_universe(
    panels: dict[str, Panel],
    cfg: MomentumConfig | None = None,
    *,
    extra_factors: dict[str, dict[str, float | None]] | None = None,
) -> dict[str, MomentumScore]:
    """Convenience: run Pass A over every panel then Pass B. Production scanner path."""
    cfg = cfg or MomentumConfig.improved()
    raw = {}
    for sym, p in panels.items():
        r = momentum_raw_latest(p, cfg)
        if r is not None:
            raw[sym] = r
    return score_universe(raw, cfg, extra_factors=extra_factors)


# ── Standalone improved score (single panel; own-trailing z, NOT cross-sectional) ──


def _score_momentum_improved_standalone(panel: Panel, cfg: MomentumConfig) -> MomentumScore | None:
    """One-panel improved score for fallback/diagnostics. Uses each factor's OWN trailing
    z-score (point-in-time) instead of cross-sectional z, then a logistic map to 0-100."""
    if panel is None or len(panel) < _MIN_MOMENTUM_ROWS:
        return None
    frame = compute_momentum_frame(panel, cfg)
    parts, wsum = None, 0.0
    for fac in CORE_FACTORS:
        w = getattr(cfg, _CORE_WEIGHT_ATTR[fac])
        if w <= 0:
            continue
        z = rolling_zscore(frame[fac], cfg.z_window, cfg.z_cap)
        contrib = z.fillna(0.0) * w
        parts = contrib if parts is None else parts + contrib
        wsum += w
    composite_z = (parts / wsum) if (parts is not None and wsum > 0) else pd.Series(0.0, index=frame.index)
    score_series = 100.0 / (1.0 + np.exp(-composite_z))

    last = frame.iloc[-1]
    if not np.isfinite(last.get("vam_12_1", np.nan)):
        return None
    is_elig = bool(last.get("eligible", False))
    overext = float(last["overextension"]) if np.isfinite(last["overextension"]) else None
    band = overext_band(overext, cfg)
    closeness = float(last["closeness_52w"]) if np.isfinite(last["closeness_52w"]) else None
    score = 0.0 if (cfg.gate_mode == "exclude" and not is_elig) else float(score_series.iloc[-1])
    if cfg.gate_mode == "downweight" and not is_elig:
        score *= cfg.gate_downweight
    score_i = int(round(float(np.clip(score, 0.0, 100.0))))

    components = {
        "raw": {k: (float(last[k]) if np.isfinite(last[k]) else None) for k in CORE_FACTORS},
        "composite_z": round(float(composite_z.iloc[-1]), 4),
        "overextension": overext,
        "overext_band": band,
        "dist_from_52w_high": closeness,
        "standalone": True,
    }
    return MomentumScore(
        symbol=panel.symbol,
        score=score_i,
        stage=_improved_stage_label(float(score_i), is_elig, band, closeness, cfg),
        components=components,
        latest_50dma=float(last["sma50"]) if np.isfinite(last["sma50"]) else None,
        latest_200dma=float(last["sma200"]) if np.isfinite(last["sma200"]) else None,
        last_close=float(last["close"]) if np.isfinite(last["close"]) else None,
        as_of=frame.index[-1],
        core_rank=round(score, 1),
        overextension=overext,
        overext_band=band,
        eligible=is_elig,
    )


# ════════════════════════════════════════════════════════════════════════
# Public dispatcher
# ════════════════════════════════════════════════════════════════════════


def score_momentum(panel: Panel, cfg: MomentumConfig | None = None) -> MomentumScore | None:
    """Score one panel under the given profile. cfg defaults to the legacy profile so
    existing callers are unchanged. For the improved profile this returns the STANDALONE
    (non-cross-sectional) score; use ``score_momentum_universe`` for the ranked number."""
    cfg = cfg or MomentumConfig.legacy()
    if cfg.profile == "legacy":
        return score_momentum_legacy(panel)
    return _score_momentum_improved_standalone(panel, cfg)
