"""Offline tests for Phase 5: ATR-trail / rank-decay exits, earnings gate, vol sizing."""
from __future__ import annotations

import os
import sys
from datetime import date

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from app.services.position_sizing import suggest_position_sizes
from app.services.sell_signals import (
    compute_signal,
    earnings_blackout,
    update_rank_decay,
)


def _pos(**kw):
    base = {"entry_price": 100.0, "high_since_entry": 150.0,
            "score_history": {"biweekly": [], "monthly": []}}
    base.update(kw)
    return base


# ── Exits ───────────────────────────────────────────────────────────────────────────


def test_trailing_stop_still_fires():
    sig = compute_signal(_pos(), current_price=110.0, current_score=70,
                         latest_50dma=120.0, latest_200dma=100.0)
    assert sig["biweekly"]["level"] == "SELL_HARD"
    assert sig["trailing_stop_hit"] is True


def test_atr_trail_hard_exit():
    # high=150, ATR=8, k=3 -> atr stop 126 (TIGHTER than the 20% stop at 120).
    # price 124 is below the ATR stop but above the 20% stop, isolating the ATR exit.
    sig = compute_signal(_pos(), current_price=124.0, current_score=70,
                         latest_50dma=130.0, latest_200dma=100.0, latest_atr=8.0)
    assert sig["trailing_stop_hit"] is False
    assert sig["atr_trail_hit"] is True
    assert sig["biweekly"]["level"] == "SELL_HARD"
    assert "ATR trail" in sig["biweekly"]["reason"]


def test_atr_trail_not_hit_when_above():
    sig = compute_signal(_pos(), current_price=140.0, current_score=70,
                         latest_50dma=130.0, latest_200dma=100.0, latest_atr=10.0)
    assert sig["atr_trail_hit"] is False
    assert sig["biweekly"]["level"] != "SELL_HARD"


def test_rank_decay_soft_exit():
    sig = compute_signal(_pos(rank_decay_count=2), current_price=140.0, current_score=30,
                         latest_50dma=130.0, latest_200dma=100.0, latest_atr=10.0,
                         universe_median_score=55.0)
    assert sig["biweekly"]["level"] == "SELL_SOFT"
    assert "Rank decay" in sig["biweekly"]["reason"]
    assert sig["below_universe_median"] is True


def test_hard_overrides_rank_decay():
    # Both ATR trail and rank decay -> SELL_HARD wins.
    sig = compute_signal(_pos(rank_decay_count=5), current_price=110.0, current_score=20,
                         latest_50dma=130.0, latest_200dma=100.0, latest_atr=10.0,
                         universe_median_score=55.0)
    assert sig["biweekly"]["level"] == "SELL_HARD"


def test_update_rank_decay_counter():
    pos = _pos()
    assert update_rank_decay(pos, 30, 55.0) == 1
    assert update_rank_decay(pos, 35, 55.0) == 2
    assert update_rank_decay(pos, 60, 55.0) == 0   # back above median resets
    assert pos["rank_decay_count"] == 0


# ── Earnings gate ─────────────────────────────────────────────────────────────────────


def test_earnings_blackout_blocks_close_event():
    g = earnings_blackout([date(2026, 6, 10)], today=date(2026, 6, 8))
    assert g["blocked"] is True and g["days_to_earnings"] == 2


def test_earnings_blackout_clears_when_far():
    g = earnings_blackout([date(2026, 7, 1)], today=date(2026, 6, 8))
    assert g["blocked"] is False and g["days_to_earnings"] == 23


def test_earnings_blackout_unknown_date():
    g = earnings_blackout([], today=date(2026, 6, 8))
    assert g["blocked"] is False and g["days_to_earnings"] is None


# ── Sizing ────────────────────────────────────────────────────────────────────────────


def test_inverse_vol_low_vol_gets_more():
    cands = [
        {"symbol": "CALM", "vol": 0.15, "overext_band": "normal", "sector": "Technology"},
        {"symbol": "WILD", "vol": 0.60, "overext_band": "normal", "sector": "Healthcare"},
    ]
    sizes = suggest_position_sizes(cands, equity=100_000, max_weight=0.9, sector_cap=0.9)
    assert sizes["CALM"]["weight"] > sizes["WILD"]["weight"]


def test_wait_band_zero_weight():
    cands = [
        {"symbol": "A", "vol": 0.2, "overext_band": "normal", "sector": "Technology"},
        {"symbol": "B", "vol": 0.2, "overext_band": "wait", "sector": "Technology"},
    ]
    sizes = suggest_position_sizes(cands)
    assert sizes["B"]["weight"] == 0.0
    assert sizes["A"]["weight"] > 0.0


def test_per_name_cap_enforced():
    cands = [{"symbol": s, "vol": 0.2, "overext_band": "normal", "sector": "Technology"}
             for s in ("A", "B", "C")]
    sizes = suggest_position_sizes(cands, max_weight=0.05, sector_cap=0.20)
    for s in ("A", "B", "C"):
        assert sizes[s]["weight"] <= 0.05 + 1e-9


def test_sector_cap_enforced():
    cands = [{"symbol": s, "vol": 0.2, "overext_band": "normal", "sector": "Technology"}
             for s in ("A", "B", "C", "D", "E")]
    cands.append({"symbol": "F", "vol": 0.2, "overext_band": "normal", "sector": "Energy"})
    sizes = suggest_position_sizes(cands, max_weight=0.10, sector_cap=0.20)
    tech = sum(sizes[s]["weight"] for s in ("A", "B", "C", "D", "E"))
    assert tech <= 0.20 + 1e-6
