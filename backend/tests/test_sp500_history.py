"""Tests for point-in-time S&P 500 membership reconstruction."""
from __future__ import annotations

import os
import sys
from datetime import date

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from app.services.sp500_history import SP500History, load_history

_JSON = os.path.join(os.path.dirname(__file__), "..", "data", "sp500_membership.json")


def _synthetic():
    # current (as of 2026-01-01) = {A, B, C}. History:
    #   2025-06-01: added C, removed X   (so before that: X in, C out)
    #   2024-06-01: added B, removed Y   (before: Y in, B out)
    #   2027-01-01: added Z, removed A   (FUTURE change -> reversed for any past/today date)
    return SP500History({
        "as_of": "2026-01-01",
        "current": ["A", "B", "C"],
        "changes": [
            {"date": "2025-06-01", "added": "C", "removed": "X"},
            {"date": "2024-06-01", "added": "B", "removed": "Y"},
            {"date": "2027-01-01", "added": "Z", "removed": "A"},
        ],
    })


def test_members_today_reverses_future_changes():
    h = _synthetic()
    m = h.members_on(date(2026, 1, 1))
    assert m == {"A", "B", "C"}        # future Z/A change reversed out


def test_members_before_a_change():
    h = _synthetic()
    # Just before 2025-06-01: C not yet in, X still in.
    m = h.members_on(date(2025, 1, 1))
    assert "C" not in m and "X" in m
    assert "B" in m                    # B added 2024-06 (already a member)


def test_members_far_back():
    h = _synthetic()
    m = h.members_on(date(2024, 1, 1))
    assert "B" not in m and "Y" in m
    assert "C" not in m and "X" in m


def test_union_in_range_includes_removed_and_added():
    h = _synthetic()
    u = h.union_in_range(date(2024, 1, 1), date(2026, 1, 1))
    # Window saw B & C added, X & Y removed -> all should be in the union.
    assert {"A", "B", "C", "X", "Y"} <= u


def test_real_json_loads_and_reconstructs():
    if not os.path.exists(_JSON):
        return  # builder not run in this environment
    h = load_history()
    m_now = h.members_on(date(2026, 6, 8))
    m_2022 = h.members_on(date(2022, 1, 3))
    assert 480 <= len(m_now) <= 520
    # Failed/acquired names: members in 2022, gone now.
    for t in ("SIVB", "FRC", "ATVI"):
        assert t in m_2022 and t not in m_now
    # Recent additions: not members in early 2021.
    m_2021 = h.members_on(date(2021, 1, 4))
    for t in ("PLTR", "GEV"):
        assert t in m_now and t not in m_2021
    u = h.union_in_range(date(2021, 6, 1), date(2026, 6, 1))
    assert len(u) > len(m_now)         # union must exceed any single snapshot
