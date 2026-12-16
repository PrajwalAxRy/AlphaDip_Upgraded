"""Offline tests for granular data-confidence scoring."""
from __future__ import annotations

import os
import sys

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from app.services.confidence import (
    analyst_confidence,
    decision_confidence,
    fundamental_confidence,
    price_confidence,
)


def test_price_confidence_full_history():
    assert price_confidence(504, 504, staleness_days=0) == 1.0


def test_price_confidence_partial_and_stale():
    full = price_confidence(504, 504, staleness_days=0)
    partial = price_confidence(250, 504, staleness_days=0)
    stale = price_confidence(504, 504, staleness_days=12)
    assert partial < full
    assert stale < full


def test_price_confidence_repaired_penalty():
    clean = price_confidence(500, 504, n_repaired=0)
    repaired = price_confidence(500, 504, n_repaired=250)
    assert repaired < clean


def test_fundamental_confidence_provenance():
    stmt = fundamental_confidence(10, total_fields=10, from_statements=True)
    info = fundamental_confidence(10, total_fields=10, from_statements=False)
    assert stmt == 1.0 and info < stmt


def test_analyst_confidence_saturates():
    assert analyst_confidence(None) == 0.0
    assert analyst_confidence(0) == 0.0
    assert analyst_confidence(1) < analyst_confidence(10) <= analyst_confidence(40)
    assert analyst_confidence(40) == 1.0


def test_decision_confidence_blends_used_only():
    # Only price present -> equals price.
    assert decision_confidence(price=0.8) == 0.8
    # Low component drags the mean down.
    blended = decision_confidence(price=0.9, fundamental=0.1, analyst=0.5)
    assert 0.1 < blended < 0.9


def test_decision_confidence_none_is_zero():
    assert decision_confidence() == 0.0
