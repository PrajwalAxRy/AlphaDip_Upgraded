"""Volatility-based position sizing (improved-thesis Phase 5).

A simple, explainable rule beats a heap of +1%/-1% heuristics:
    raw weight  ∝ 1 / vol_63d
    × overextension-band multiplier (normal 1.0, reduced 0.5, wait 0.0)
    cap each name at ``max_weight``; cap each sector at ``sector_cap``
    renormalize across the approved names

Returns suggested weights AND dollar amounts so the candidates table and the Mark-Bought
modal can prefill a size. Pure / offline-testable — no I/O.
"""
from __future__ import annotations

_BAND_MULT = {"normal": 1.0, "reduced": 0.5, "wait": 0.0}


def _band_mult(band: str | None) -> float:
    return _BAND_MULT.get(band or "normal", 1.0)


def suggest_position_sizes(
    candidates: list[dict],
    *,
    equity: float = 100_000.0,
    max_weight: float = 0.05,
    sector_cap: float = 0.20,
    vol_floor: float = 0.05,
) -> dict[str, dict]:
    """Inverse-vol weights with per-name + per-sector caps.

    Each candidate dict needs: ``symbol``; optional ``vol`` (annualized 63d vol),
    ``overext_band``, ``sector``. Returns {symbol: {weight, dollars, capped, reason}}.
    """
    if not candidates:
        return {}

    # 1. Raw inverse-vol * band multiplier.
    raw: dict[str, float] = {}
    meta: dict[str, dict] = {}
    for c in candidates:
        sym = c["symbol"]
        vol = c.get("vol")
        band = c.get("overext_band")
        v = max(float(vol), vol_floor) if (vol is not None and vol == vol) else None
        inv = (1.0 / v) if v else 1.0  # unknown vol -> neutral weight
        w = inv * _band_mult(band)
        raw[sym] = max(w, 0.0)
        meta[sym] = {"sector": c.get("sector"), "band": band}

    total = sum(raw.values())
    if total <= 0:
        return {c["symbol"]: {"weight": 0.0, "dollars": 0.0, "capped": False,
                              "reason": "All candidates throttled (wait band) or zero weight."}
                for c in candidates}
    weights = {s: w / total for s, w in raw.items()}

    # 2. Per-name cap, then iterative renormalization of the uncapped remainder.
    capped_names: set[str] = set()
    for _ in range(len(weights)):
        over = {s: w for s, w in weights.items() if w > max_weight + 1e-9 and s not in capped_names}
        if not over:
            break
        for s in over:
            weights[s] = max_weight
            capped_names.add(s)
        free = [s for s in weights if s not in capped_names]
        used = sum(weights[s] for s in capped_names)
        free_sum = sum(weights[s] for s in free)
        remaining = max(0.0, 1.0 - used)
        if free_sum > 0 and remaining > 0:
            for s in free:
                weights[s] = weights[s] / free_sum * remaining

    # 3. Per-sector cap (scale a sector's names down proportionally if it exceeds the cap).
    sector_sums: dict[str | None, float] = {}
    for s, w in weights.items():
        sec = meta[s]["sector"]
        sector_sums[sec] = sector_sums.get(sec, 0.0) + w
    for sec, ssum in sector_sums.items():
        if sec is not None and ssum > sector_cap + 1e-9 and ssum > 0:
            scale = sector_cap / ssum
            for s in weights:
                if meta[s]["sector"] == sec:
                    weights[s] *= scale
                    capped_names.add(s)

    out: dict[str, dict] = {}
    for c in candidates:
        s = c["symbol"]
        w = round(weights.get(s, 0.0), 4)
        out[s] = {
            "weight": w,
            "dollars": round(w * equity, 2),
            "capped": s in capped_names,
            "reason": (f"inverse-vol, band={meta[s]['band'] or 'normal'}"
                       + (", capped" if s in capped_names else "")),
        }
    return out
