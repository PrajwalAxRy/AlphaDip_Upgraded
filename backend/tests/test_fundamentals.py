"""Offline tests for sector-relative quality + valuation blends (no network)."""
from __future__ import annotations

import os
import sys

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from app.services.fundamentals import (
    QUALITY_UNKNOWN,
    Fundamentals,
    blend_quality_scores,
    blend_valuation_room,
    finalize_badges,
)


def _f(sector, *, is_fin=False, rg=None, om=None, roe=None, fcfm=None, bs=None,
       fpe=None, ps=None, pb=None, fcfy=None, div=None, pe=None):
    return Fundamentals(
        trailing_pe=pe, revenue_growth_yoy=rg, quality=QUALITY_UNKNOWN, quality_reason="",
        forward_pe=fpe, price_to_book=pb, price_to_sales=ps, fcf_yield=fcfy, dividend_yield=div,
        operating_margin=om, roe=roe, fcf_margin=fcfm, bs_safety=bs,
        sector=sector, is_financial=is_fin,
    )


def test_quality_blend_ranks_within_sector():
    raw = {
        "GOOD": _f("Technology", rg=0.30, om=0.35, roe=0.40, fcfm=0.30, bs=0.5),
        "MID":  _f("Technology", rg=0.10, om=0.20, roe=0.20, fcfm=0.15, bs=0.3),
        "BAD":  _f("Technology", rg=-0.05, om=0.05, roe=0.05, fcfm=0.02, bs=0.1),
    }
    q = blend_quality_scores(raw)
    assert q["GOOD"] > q["MID"] > q["BAD"]


def test_financials_routed_to_roe_pb():
    raw = {
        "BANKA": _f("Financial Services", is_fin=True, roe=0.18, rg=0.10, om=0.40, pb=1.0),
        "BANKB": _f("Financial Services", is_fin=True, roe=0.06, rg=0.02, om=0.30, pb=2.5),
        "BANKC": _f("Financial Services", is_fin=True, roe=0.12, rg=0.05, om=0.35, pb=1.5),
    }
    q = blend_quality_scores(raw)
    v = blend_valuation_room(raw)
    assert q["BANKA"] > q["BANKB"]          # higher ROE -> better quality
    assert v["BANKA"] > v["BANKB"]          # lower P/B + higher ROE -> more room


def test_valuation_room_cheaper_is_higher():
    raw = {
        "CHEAP": _f("Technology", fpe=15.0, ps=3.0, fcfy=0.06),
        "RICH":  _f("Technology", fpe=60.0, ps=20.0, fcfy=0.01),
        "MID":   _f("Technology", fpe=30.0, ps=8.0, fcfy=0.03),
    }
    v = blend_valuation_room(raw)
    assert v["CHEAP"] > v["MID"] > v["RICH"]


def test_finalize_badges_sets_continuous_and_badge():
    raw = {
        "A": _f("Technology", rg=0.30, om=0.35, roe=0.40, fcfm=0.30, bs=0.5, fpe=15, ps=3, fcfy=0.06),
        "B": _f("Technology", rg=-0.05, om=0.05, roe=0.05, fcfm=0.02, bs=0.1, fpe=60, ps=20, fcfy=0.01),
        "C": _f("Technology", rg=0.10, om=0.20, roe=0.20, fcfm=0.15, bs=0.3, fpe=30, ps=8, fcfy=0.03),
    }
    q = blend_quality_scores(raw)
    v = blend_valuation_room(raw)
    finalize_badges(raw, q, v)
    assert raw["A"].quality_score is not None and raw["A"].valuation_room is not None
    # Best name should not be rated worse than the worst name.
    order = {"STRONG": 3, "GOOD": 2, "FAIR": 1, "POOR": 0}
    assert order[raw["A"].quality] >= order[raw["B"].quality]


def test_blend_empty_and_all_missing():
    assert blend_quality_scores({}) == {}
    raw = {"X": _f("Technology"), "Y": _f("Technology")}
    q = blend_quality_scores(raw)
    assert q["X"] is None and q["Y"] is None
