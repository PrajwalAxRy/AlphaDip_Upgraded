"""Analyst revision overlay for momentum candidates (improved-thesis Phase 3).

The highest-value NON-price feature: yfinance's analyst tables have documented columns, so
estimate revisions are the most reliable fundamental signal a free model can use. We pull
five tables per name (all best-effort — never raise), extract raw sub-components, then blend
them CROSS-SECTIONALLY (each sub-component z-scored across the scanned universe) into a
single revision factor the scanner feeds to ``score_universe`` as ``extra_factors["revision"]``.

Blend (each term standardized across the universe before weighting):
    0.35 * eps_trend_delta      (current EPS estimate vs 30 days ago, scaled)
  + 0.25 * net_revisions        ((up30 - down30) / (up30 + down30 + 1))
  + 0.20 * revenue_est_growth
  + 0.10 * avg_surprise         (avg surprise% over last 2 reports)
  + 0.10 * log1p(num_analysts)  (coverage / confidence)

Price targets are intentionally excluded from the score (yfinance exposes only a shallow
current/low/high/mean/median dict) — surface them as a UI diagnostic instead.
"""
from __future__ import annotations

import math
from dataclasses import asdict, dataclass

import yfinance as yf

# Sub-component weights (applied after cross-sectional standardization).
_W = {
    "eps_trend_delta": 0.35,
    "net_revisions": 0.25,
    "revenue_est_growth": 0.20,
    "avg_surprise": 0.10,
    "log_num_analysts": 0.10,
}


@dataclass
class Revisions:
    eps_trend_delta: float | None
    net_revisions: float | None
    revenue_est_growth: float | None
    avg_surprise: float | None
    num_analysts: int | None
    reason: str

    def to_dict(self) -> dict:
        return asdict(self)


def _num(x) -> float | None:
    try:
        v = float(x)
        return v if v == v and math.isfinite(v) else None
    except (TypeError, ValueError):
        return None


def _pick_row(df, prefer=("0y", "+1y", "0q")):
    """Pick a representative estimate row (current fiscal year by default)."""
    if df is None or getattr(df, "empty", True):
        return None
    try:
        idx = [str(i) for i in df.index]
        for key in prefer:
            if key in idx:
                return df.iloc[idx.index(key)]
        return df.iloc[0]
    except Exception:  # noqa: BLE001
        return None


def _pull_raw(symbol: str) -> Revisions:
    """yfinance I/O isolated here so the blend math stays unit-testable offline."""
    eps_trend_delta = net_revisions = rev_growth = avg_surprise = None
    num_analysts = None
    notes: list[str] = []
    tkr = yf.Ticker(symbol)

    # EPS trend: (current - 30daysAgo) scaled by |current| so it is a relative drift.
    try:
        row = _pick_row(tkr.get_eps_trend())
        if row is not None:
            cur = _num(row.get("current"))
            d30 = _num(row.get("30daysAgo"))
            if cur is not None and d30 is not None:
                denom = max(abs(cur), 0.01)
                eps_trend_delta = (cur - d30) / denom
    except Exception:  # noqa: BLE001
        notes.append("eps_trend missing")

    # Net revisions: (up30 - down30) / (up30 + down30 + 1).
    try:
        row = _pick_row(tkr.get_eps_revisions())
        if row is not None:
            up = _num(row.get("upLast30days")) or 0.0
            dn = _num(row.get("downLast30days")) or 0.0
            net_revisions = (up - dn) / (up + dn + 1.0)
    except Exception:  # noqa: BLE001
        notes.append("eps_revisions missing")

    # Revenue estimate growth + analyst coverage.
    try:
        row = _pick_row(tkr.get_revenue_estimate())
        if row is not None:
            rev_growth = _num(row.get("growth"))
            num_analysts = _num(row.get("numberOfAnalysts"))
    except Exception:  # noqa: BLE001
        notes.append("revenue_estimate missing")

    if num_analysts is None:
        try:
            row = _pick_row(tkr.get_earnings_estimate())
            if row is not None:
                num_analysts = _num(row.get("numberOfAnalysts"))
        except Exception:  # noqa: BLE001
            pass

    # Average surprise% over the last 2 reports.
    try:
        hist = tkr.get_earnings_history()
        if hist is not None and not hist.empty and "surprisePercent" in hist.columns:
            vals = [v for v in (_num(x) for x in hist["surprisePercent"].tail(2)) if v is not None]
            if vals:
                avg_surprise = sum(vals) / len(vals)
    except Exception:  # noqa: BLE001
        notes.append("earnings_history missing")

    reason = "; ".join(notes) if notes else "ok"
    return Revisions(
        eps_trend_delta=eps_trend_delta,
        net_revisions=net_revisions,
        revenue_est_growth=rev_growth,
        avg_surprise=avg_surprise,
        num_analysts=int(num_analysts) if num_analysts is not None else None,
        reason=reason,
    )


def fetch_revisions(symbol: str) -> Revisions:
    """Best-effort revision sub-components for one symbol. Never raises."""
    try:
        return _pull_raw(symbol)
    except Exception:  # noqa: BLE001 — overlay is best-effort; never abort a scan
        return Revisions(None, None, None, None, None, "fetch failed")


# ── Cross-sectional blend ──────────────────────────────────────────────────────────


def _zscores(values: dict[str, float | None]) -> dict[str, float]:
    finite = {k: v for k, v in values.items() if v is not None and math.isfinite(v)}
    if len(finite) < 2:
        return {k: 0.0 for k in values}
    xs = list(finite.values())
    mu = sum(xs) / len(xs)
    var = sum((x - mu) ** 2 for x in xs) / (len(xs) - 1)
    sd = math.sqrt(var)
    if sd == 0:
        return {k: 0.0 for k in values}
    return {k: ((finite[k] - mu) / sd if k in finite else 0.0) for k in values}


def blend_revision_scores(raw: dict[str, Revisions]) -> dict[str, float | None]:
    """Standardize each sub-component across the universe, weight-blend → per-symbol factor.

    Returns {symbol: revision_factor or None}. None for symbols whose every sub-component
    is missing (so the scanner can treat them as neutral rather than artificially zero).
    """
    if not raw:
        return {}
    syms = list(raw)
    sub = {
        "eps_trend_delta": {s: raw[s].eps_trend_delta for s in syms},
        "net_revisions": {s: raw[s].net_revisions for s in syms},
        "revenue_est_growth": {s: raw[s].revenue_est_growth for s in syms},
        "avg_surprise": {s: raw[s].avg_surprise for s in syms},
        "log_num_analysts": {s: (math.log1p(raw[s].num_analysts)
                                 if raw[s].num_analysts else None) for s in syms},
    }
    z = {name: _zscores(vals) for name, vals in sub.items()}

    out: dict[str, float | None] = {}
    for s in syms:
        has_any = any(sub[name][s] is not None for name in sub)
        if not has_any:
            out[s] = None
            continue
        out[s] = sum(_W[name] * z[name][s] for name in _W)
    return out
