"""Granular data-confidence scoring (improved-thesis Phase 6).

The thesis is explicit: a single "fields available / total" ratio is too crude. Score
PRICE, FUNDAMENTAL, and ANALYST confidence separately, then let the decision confidence be
a weighted blend of only the pieces a given decision actually used. yfinance is a public-API
wrapper with no field-level SLAs, so surfacing confidence (rather than pretending precision)
is the honest design.

All pure functions returning 0..1 — unit-testable offline.
"""
from __future__ import annotations

import math


def price_confidence(n_rows: int, expected_rows: int, *, n_repaired: int = 0,
                     staleness_days: int = 0) -> float:
    """Confidence in the price history: coverage, repaired fraction, freshness."""
    if expected_rows <= 0:
        return 0.0
    coverage = min(1.0, n_rows / expected_rows)
    repaired_frac = (n_repaired / n_rows) if n_rows > 0 else 0.0
    freshness = 1.0 if staleness_days <= 2 else max(0.0, 1.0 - (staleness_days - 2) / 10.0)
    return round(max(0.0, min(1.0, coverage * (1.0 - 0.5 * repaired_frac) * freshness)), 3)


def fundamental_confidence(fields_present: int, *, total_fields: int = 10,
                           from_statements: bool = True) -> float:
    """Confidence in fundamentals: completeness, scaled down when info-only (no statements)."""
    if total_fields <= 0:
        return 0.0
    completeness = min(1.0, fields_present / total_fields)
    provenance = 1.0 if from_statements else 0.7
    return round(max(0.0, min(1.0, completeness * provenance)), 3)


def analyst_confidence(num_analysts: int | None) -> float:
    """Confidence in revision data, driven by analyst coverage (saturates ~20 analysts)."""
    if not num_analysts or num_analysts <= 0:
        return 0.0
    return round(min(1.0, math.log1p(num_analysts) / math.log1p(20)), 3)


def decision_confidence(*, price: float | None = None, fundamental: float | None = None,
                        analyst: float | None = None,
                        weights: tuple[float, float, float] = (0.5, 0.3, 0.2)) -> float:
    """Blend the pieces actually used (non-None). Weighted mean, renormalized.

    A near-zero in any used component drags the blend down (it is a mean, not a max), which
    is the desired behavior: a great price signal on a name with zero fundamental coverage
    is a lower-confidence decision than one backed by all three.
    """
    parts = [(weights[0], price), (weights[1], fundamental), (weights[2], analyst)]
    used = [(w, v) for w, v in parts if v is not None]
    if not used:
        return 0.0
    wsum = sum(w for w, _ in used)
    return round(sum(w * v for w, v in used) / wsum, 3) if wsum else 0.0
