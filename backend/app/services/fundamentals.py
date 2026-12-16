"""Fundamentals overlay — statement-based quality + sector-relative valuation room.

Replaces the original "trailingPE + revenueGrowth -> one bucket" overlay (improved-thesis
Phase 4). Quality is computed from quarterly/TTM statements rather than two ``info`` keys,
valuation is SECTOR-RELATIVE, and financials are routed to a P/B + ROE model (a bank's
headline P/E is not comparable to a software name's, per Damodaran).

Two stages, mirroring revisions.py:
  1. ``fetch_fundamentals(symbol)`` — best-effort per-name raw metrics (never raises).
  2. cross-sectional blends — ``blend_quality_scores`` / ``blend_valuation_room`` standardize
     each metric WITHIN its sector peer group (fallback: universe) and weight-blend into a
     per-name quality factor and valuation-room factor for ``score_universe`` extra_factors.

Backward compatibility: the dataclass still exposes ``trailing_pe`` / ``revenue_growth_yoy``
/ ``quality`` / ``quality_reason`` and ``fetch_fundamentals`` / ``QUALITY_*`` so the current
scanner keeps working until Phase 6 rewires it.
"""
from __future__ import annotations

import math
from dataclasses import asdict, dataclass, field

import yfinance as yf

from .sectors import FINANCIAL_SECTORS, get_sector

QUALITY_STRONG = "STRONG"
QUALITY_GOOD = "GOOD"
QUALITY_FAIR = "FAIR"
QUALITY_POOR = "POOR"
QUALITY_UNKNOWN = "UNKNOWN"


@dataclass
class Fundamentals:
    # ── Backward-compatible fields (existing scanner/schema read these) ──
    trailing_pe: float | None
    revenue_growth_yoy: float | None
    quality: str
    quality_reason: str
    # ── Valuation inputs ──
    forward_pe: float | None = None
    price_to_book: float | None = None
    price_to_sales: float | None = None
    fcf_yield: float | None = None
    dividend_yield: float | None = None
    # ── Quality inputs (from statements) ──
    operating_margin: float | None = None
    roe: float | None = None
    fcf_margin: float | None = None
    bs_safety: float | None = None          # higher = safer (equity/assets - debt/equity blend)
    # ── Classification + cross-sectional results ──
    sector: str | None = None
    is_financial: bool = False
    quality_score: float | None = None      # cross-sectional z-blend (filled by blender)
    valuation_room: float | None = None     # cross-sectional z-blend (filled by blender)
    data_fields_present: int = 0            # crude fundamental-confidence input

    def to_dict(self) -> dict:
        return asdict(self)


# ── Robust statement parsing ────────────────────────────────────────────────────────


def _num(x) -> float | None:
    try:
        v = float(x)
        return v if v == v and math.isfinite(v) else None
    except (TypeError, ValueError):
        return None


def _latest(df, names: tuple[str, ...], col: str | None = None) -> float | None:
    """Latest value for the first matching row name (case-insensitive substring match).

    yfinance statement frames are indexed by line item, columns = periods (most recent
    first), except TTM frames which have a 'TTM' column. ``col`` forces a column.
    """
    if df is None or getattr(df, "empty", True):
        return None
    try:
        idx_lower = {str(i).lower(): i for i in df.index}
        row = None
        for name in names:
            nl = name.lower()
            # exact then substring
            if nl in idx_lower:
                row = df.loc[idx_lower[nl]]
                break
            for low, orig in idx_lower.items():
                if nl in low:
                    row = df.loc[orig]
                    break
            if row is not None:
                break
        if row is None:
            return None
        if col is not None and col in row.index:
            return _num(row[col])
        # most-recent non-null period
        for v in row:
            n = _num(v)
            if n is not None:
                return n
    except Exception:  # noqa: BLE001
        return None
    return None


def _safe(callable_):
    try:
        return callable_()
    except Exception:  # noqa: BLE001
        return None


def fetch_fundamentals(symbol: str) -> Fundamentals:
    """Best-effort statement-based fundamentals for one symbol. Never raises."""
    sector = get_sector(symbol)
    is_fin = sector in FINANCIAL_SECTORS

    info = _safe(lambda: yf.Ticker(symbol).info) or {}
    tkr = yf.Ticker(symbol)

    trailing_pe = _num(info.get("trailingPE"))
    forward_pe = _num(info.get("forwardPE"))
    pb = _num(info.get("priceToBook"))
    ps = _num(info.get("priceToSalesTrailing12Months"))
    div_yield = _num(info.get("dividendYield"))
    rev_growth = _num(info.get("revenueGrowth"))
    market_cap = _num(info.get("marketCap"))

    # Statements (TTM preferred for flows/margins; quarterly/annual as fallback).
    inc_ttm = _safe(lambda: tkr.ttm_income_stmt)
    inc_q = _safe(lambda: tkr.quarterly_income_stmt)
    inc_a = _safe(lambda: tkr.income_stmt)
    bs = _safe(lambda: tkr.balance_sheet)
    cf_ttm = _safe(lambda: tkr.ttm_cashflow)
    cf_q = _safe(lambda: tkr.quarterly_cashflow)

    def inc(names):
        return (_latest(inc_ttm, names, col="TTM") or _latest(inc_ttm, names)
                or _latest(inc_q, names) or _latest(inc_a, names))

    def cf(names):
        return (_latest(cf_ttm, names, col="TTM") or _latest(cf_ttm, names)
                or _latest(cf_q, names))

    revenue = inc(("Total Revenue", "Operating Revenue", "Revenue"))
    op_income = inc(("Operating Income", "Operating Income Loss", "EBIT"))
    net_income = inc(("Net Income", "Net Income Common Stockholders"))

    equity = _latest(bs, ("Stockholders Equity", "Total Stockholder Equity",
                          "Common Stock Equity", "Total Equity Gross Minority Interest"))
    total_debt = _latest(bs, ("Total Debt",))
    total_assets = _latest(bs, ("Total Assets",))

    fcf = cf(("Free Cash Flow",))
    if fcf is None:
        ocf = cf(("Operating Cash Flow", "Total Cash From Operating Activities",
                  "Cash Flow From Continuing Operating Activities"))
        capex = cf(("Capital Expenditure", "Capital Expenditures"))
        if ocf is not None:
            fcf = ocf + (capex or 0.0)  # capex is negative in yfinance

    # Derived metrics.
    operating_margin = (op_income / revenue) if (op_income is not None and revenue) else None
    roe = (net_income / equity) if (net_income is not None and equity and equity != 0) else None
    fcf_margin = (fcf / revenue) if (fcf is not None and revenue) else None
    fcf_yield = (fcf / market_cap) if (fcf is not None and market_cap) else None

    # Balance-sheet safety: equity/assets (capitalization) minus debt/equity (leverage),
    # bounded. Higher = safer. Skipped for financials (leverage is structural for banks).
    bs_safety = None
    if not is_fin and equity and total_assets:
        cap_ratio = equity / total_assets
        lev = (total_debt / equity) if (total_debt is not None and equity) else 0.0
        bs_safety = cap_ratio - 0.25 * max(lev, 0.0)

    present = sum(x is not None for x in
                  (trailing_pe, forward_pe, pb, ps, rev_growth, operating_margin,
                   roe, fcf_margin, fcf_yield, div_yield))

    f = Fundamentals(
        trailing_pe=trailing_pe,
        revenue_growth_yoy=rev_growth,
        quality=QUALITY_UNKNOWN,
        quality_reason="Pending cross-sectional scoring.",
        forward_pe=forward_pe,
        price_to_book=pb,
        price_to_sales=ps,
        fcf_yield=fcf_yield,
        dividend_yield=div_yield,
        operating_margin=operating_margin,
        roe=roe,
        fcf_margin=fcf_margin,
        bs_safety=bs_safety,
        sector=sector,
        is_financial=is_fin,
        data_fields_present=present,
    )
    # Provide a standalone badge immediately (refined by blender when available).
    f.quality, f.quality_reason = _standalone_badge(f)
    return f


# ── Standalone badge (used before/without cross-section) ──────────────────────────────


def _standalone_badge(f: Fundamentals) -> tuple[str, str]:
    """Single-name quality bucket from raw metrics — a sensible default before the
    cross-sectional blend runs (mirrors the old rubric's spirit, sector-aware)."""
    pe = f.trailing_pe
    g = f.revenue_growth_yoy
    if f.is_financial:
        if f.roe is not None and f.price_to_book is not None:
            if f.roe >= 0.12 and f.price_to_book <= 1.5:
                return QUALITY_STRONG, f"Financial: ROE {f.roe*100:.0f}%, P/B {f.price_to_book:.1f}."
            if f.roe >= 0.08:
                return QUALITY_GOOD, f"Financial: ROE {f.roe*100:.0f}%, P/B {f.price_to_book:.1f}."
            return QUALITY_FAIR, f"Financial: ROE {f.roe*100:.0f}%, P/B {f.price_to_book:.1f}."
        return QUALITY_UNKNOWN, "Financial: ROE/P/B unavailable."

    has_pe = pe is not None and pe > 0
    if not has_pe and g is None and f.operating_margin is None:
        return QUALITY_UNKNOWN, "No PE / growth / margin available."
    if not has_pe:
        if g is not None and g >= 0.20:
            return QUALITY_GOOD, f"No PE; revenue growing {g*100:.0f}% YoY."
        if g is not None and g >= 0.05:
            return QUALITY_FAIR, f"No PE; revenue growing {g*100:.0f}% YoY."
        return QUALITY_POOR, "No PE and weak growth."
    if pe <= 30 and (g or 0) >= 0.15:
        return QUALITY_STRONG, f"PE {pe:.1f} + growth {(g or 0)*100:.0f}% YoY."
    if pe <= 40 and (g or 0) >= 0.05:
        return QUALITY_GOOD, f"PE {pe:.1f} + growth {(g or 0)*100:.0f}% YoY."
    if pe <= 60 and (g or 0) > 0:
        return QUALITY_FAIR, f"PE {pe:.1f} + growth {(g or 0)*100:.0f}% YoY."
    return QUALITY_POOR, f"PE {pe:.1f}, growth {(g or 0)*100:.0f}% (rich/shrinking)."


# ── Cross-sectional, sector-relative blends ──────────────────────────────────────────


def _sector_zscores(values: dict[str, float | None], sector_of: dict[str, str | None],
                    *, min_peers: int = 3) -> dict[str, float]:
    """z-score each value WITHIN its sector peer group; fall back to universe z when a
    sector has too few names with data. Missing -> 0.0 (neutral)."""
    # Group symbols by sector.
    by_sector: dict[str | None, list[str]] = {}
    for s in values:
        by_sector.setdefault(sector_of.get(s), []).append(s)

    universe_finite = [v for v in values.values() if v is not None and math.isfinite(v)]

    def z_of(xs_map: dict[str, float | None]) -> dict[str, float]:
        finite = {k: v for k, v in xs_map.items() if v is not None and math.isfinite(v)}
        if len(finite) < 2:
            return {}
        arr = list(finite.values())
        mu = sum(arr) / len(arr)
        sd = math.sqrt(sum((x - mu) ** 2 for x in arr) / (len(arr) - 1))
        if sd == 0:
            return {}
        return {k: (finite[k] - mu) / sd for k in finite}

    # Universe stats for fallback.
    if len(universe_finite) >= 2:
        umu = sum(universe_finite) / len(universe_finite)
        usd = math.sqrt(sum((x - umu) ** 2 for x in universe_finite) / (len(universe_finite) - 1))
    else:
        umu = usd = None

    out: dict[str, float] = {k: 0.0 for k in values}
    for sec, syms in by_sector.items():
        sub = {s: values[s] for s in syms}
        finite_count = sum(1 for s in syms if values[s] is not None and math.isfinite(values[s]))
        if finite_count >= min_peers:
            z = z_of(sub)
            for s in syms:
                out[s] = z.get(s, 0.0)
        else:
            # universe fallback
            for s in syms:
                v = values[s]
                if v is not None and math.isfinite(v) and usd not in (None, 0):
                    out[s] = (v - umu) / usd
                else:
                    out[s] = 0.0
    return out


# Quality weights (non-financials).
_QW = {"revenue_growth": 0.25, "operating_margin": 0.20, "roe": 0.20,
       "fcf_margin": 0.15, "bs_safety": 0.20}
# Quality weights (financials): ROE-centric, no FCF/BS-safety leverage terms.
_QW_FIN = {"revenue_growth": 0.30, "roe": 0.50, "operating_margin": 0.20}


def blend_quality_scores(raw: dict[str, Fundamentals]) -> dict[str, float | None]:
    """Cross-sectional, sector-relative quality factor per symbol (None if no data)."""
    if not raw:
        return {}
    syms = list(raw)
    sector_of = {s: raw[s].sector for s in syms}

    comp = {
        "revenue_growth": {s: raw[s].revenue_growth_yoy for s in syms},
        "operating_margin": {s: raw[s].operating_margin for s in syms},
        "roe": {s: raw[s].roe for s in syms},
        "fcf_margin": {s: raw[s].fcf_margin for s in syms},
        "bs_safety": {s: raw[s].bs_safety for s in syms},
    }
    z = {name: _sector_zscores(vals, sector_of) for name, vals in comp.items()}

    out: dict[str, float | None] = {}
    for s in syms:
        weights = _QW_FIN if raw[s].is_financial else _QW
        present = [name for name in weights
                   if comp[name][s] is not None and math.isfinite(comp[name][s])]
        if not present:
            out[s] = None
            continue
        wsum = sum(weights[name] for name in present)
        out[s] = sum(weights[name] * z[name][s] for name in present) / wsum if wsum else None
    return out


def blend_valuation_room(raw: dict[str, Fundamentals]) -> dict[str, float | None]:
    """Cross-sectional, sector-relative valuation-room factor (higher = more room).

    Non-financials: cheap forward P/E, high FCF yield, low P/S.
    Financials: low P/B, high ROE, dividend yield.
    Own-history percentile terms are deferred to Phase 7 (neutral here).
    """
    if not raw:
        return {}
    syms = list(raw)
    sector_of = {s: raw[s].sector for s in syms}

    # Cheapness = NEGATIVE multiple (so higher z = cheaper = more room).
    neg_fpe = {s: (-raw[s].forward_pe if (raw[s].forward_pe and raw[s].forward_pe > 0) else None) for s in syms}
    neg_ps = {s: (-raw[s].price_to_sales if (raw[s].price_to_sales and raw[s].price_to_sales > 0) else None) for s in syms}
    neg_pb = {s: (-raw[s].price_to_book if (raw[s].price_to_book and raw[s].price_to_book > 0) else None) for s in syms}
    fcf_y = {s: raw[s].fcf_yield for s in syms}
    roe = {s: raw[s].roe for s in syms}
    divy = {s: raw[s].dividend_yield for s in syms}

    z_fpe = _sector_zscores(neg_fpe, sector_of)
    z_ps = _sector_zscores(neg_ps, sector_of)
    z_pb = _sector_zscores(neg_pb, sector_of)
    z_fcf = _sector_zscores(fcf_y, sector_of)
    z_roe = _sector_zscores(roe, sector_of)
    z_div = _sector_zscores(divy, sector_of)

    out: dict[str, float | None] = {}
    for s in syms:
        if raw[s].is_financial:
            parts = [(0.45, z_pb[s], neg_pb[s]), (0.30, z_roe[s], roe[s]),
                     (0.10, z_div[s], divy[s])]
        else:
            parts = [(0.35, z_fpe[s], neg_fpe[s]), (0.25, z_fcf[s], fcf_y[s]),
                     (0.20, z_ps[s], neg_ps[s])]
        present = [(w, zv) for (w, zv, raw_v) in parts if raw_v is not None and math.isfinite(raw_v)]
        if not present:
            out[s] = None
            continue
        wsum = sum(w for w, _ in present)
        out[s] = sum(w * zv for w, zv in present) / wsum if wsum else None
    return out


def finalize_badges(raw: dict[str, Fundamentals],
                    quality_scores: dict[str, float | None],
                    valuation_scores: dict[str, float | None]) -> None:
    """In-place: write cross-sectional quality_score/valuation_room onto each Fundamentals
    and derive a STRONG/GOOD/FAIR/POOR badge from the continuous pair (UI compatibility)."""
    for s, f in raw.items():
        q = quality_scores.get(s)
        v = valuation_scores.get(s)
        f.quality_score = round(q, 4) if q is not None else None
        f.valuation_room = round(v, 4) if v is not None else None
        if q is None and v is None:
            continue  # keep standalone badge
        qz = q if q is not None else 0.0
        vz = v if v is not None else 0.0
        combined = 0.6 * qz + 0.4 * vz
        if combined >= 0.75:
            f.quality, f.quality_reason = QUALITY_STRONG, _badge_reason(f, qz, vz)
        elif combined >= 0.10:
            f.quality, f.quality_reason = QUALITY_GOOD, _badge_reason(f, qz, vz)
        elif combined >= -0.60:
            f.quality, f.quality_reason = QUALITY_FAIR, _badge_reason(f, qz, vz)
        else:
            f.quality, f.quality_reason = QUALITY_POOR, _badge_reason(f, qz, vz)


def _badge_reason(f: Fundamentals, qz: float, vz: float) -> str:
    sec = f.sector or "?"
    return (f"{sec}: quality z={qz:+.2f}, valuation-room z={vz:+.2f} "
            f"(sector-relative).")
