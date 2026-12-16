"""Offline tests for the analyst-revision blend (no network — math only)."""
from __future__ import annotations

import os
import sys

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from app.services.revisions import Revisions, blend_revision_scores


def _rev(eps=None, net=None, rg=None, surp=None, n=None):
    return Revisions(eps_trend_delta=eps, net_revisions=net, revenue_est_growth=rg,
                     avg_surprise=surp, num_analysts=n, reason="test")


def test_blend_ranks_improving_above_deteriorating():
    raw = {
        "UP": _rev(eps=0.10, net=0.8, rg=0.25, surp=8.0, n=25),
        "FLAT": _rev(eps=0.0, net=0.0, rg=0.05, surp=0.0, n=15),
        "DOWN": _rev(eps=-0.10, net=-0.8, rg=-0.05, surp=-6.0, n=10),
    }
    scores = blend_revision_scores(raw)
    assert scores["UP"] > scores["FLAT"] > scores["DOWN"]


def test_blend_all_missing_is_none():
    raw = {"A": _rev(), "B": _rev(eps=0.1, n=5)}
    scores = blend_revision_scores(raw)
    assert scores["A"] is None
    assert scores["B"] is not None


def test_blend_empty():
    assert blend_revision_scores({}) == {}


def test_blend_single_symbol_neutral():
    # With <2 finite values per sub-component, z-scores collapse to 0 → blended 0.
    raw = {"ONLY": _rev(eps=0.2, net=0.5, rg=0.1, surp=3.0, n=20)}
    scores = blend_revision_scores(raw)
    assert scores["ONLY"] == 0.0
