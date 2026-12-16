"""Sell-signal computation for held momentum positions.

Pure functions: given a position + current price + current score + latest 50/200dma,
return HOLD / WATCH / SELL_SOFT / SELL_HARD verdicts at biweekly and monthly cadences,
plus the live daily trend-break and trailing-stop checks (which take precedence).

Rules (locked design decisions):
  * Trailing stop: 20% off highest-price-since-entry  -> SELL_HARD
  * Trend break:   50dma < 200dma                     -> SELL_HARD
  * Soft stop:     last 2 readings at the cadence < 40 -> SELL_SOFT
  * Watch:         last 1 reading at the cadence < 40  -> WATCH
  * Else:          HOLD

When the score-history buffer for a cadence has <2 readings, the SOFT verdict is
suppressed and a "warming up" hint is returned so the UI can label it clearly.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass
from datetime import date, datetime

_TRAILING_STOP_PCT = 0.20      # 20% off high-since-entry
_SOFT_SCORE_THRESHOLD = 40     # below this for 2 consecutive readings -> SELL_SOFT
_ATR_TRAIL_MULT = 3.0          # SELL_HARD if close < high_since_entry - k*ATR
_RANK_DECAY_CHECKS = 2         # below-universe-median for N consecutive checks -> SELL_SOFT
_EARNINGS_BLACKOUT_DAYS = 3    # don't open within N calendar days of earnings


@dataclass
class SellSignal:
    level: str          # "HOLD" | "WATCH" | "SELL_SOFT" | "SELL_HARD"
    reason: str
    warming_up: bool = False

    def to_dict(self) -> dict:
        return asdict(self)


def _cadence_signal(buffer: list[dict], cadence_label: str) -> SellSignal:
    """Compute HOLD/WATCH/SELL_SOFT from a single-cadence score buffer."""
    if not buffer:
        return SellSignal(level="HOLD", reason=f"No {cadence_label} reading yet.", warming_up=True)
    last = buffer[-1]
    last_score = last.get("score", 100)
    if len(buffer) < 2:
        # Single reading: can't trigger SOFT yet; show WATCH if it's already below threshold.
        if last_score < _SOFT_SCORE_THRESHOLD:
            return SellSignal(
                level="WATCH",
                reason=f"{cadence_label.title()} score {last_score} < {_SOFT_SCORE_THRESHOLD} (1 of 2 readings).",
                warming_up=True,
            )
        return SellSignal(
            level="HOLD",
            reason=f"{cadence_label.title()} score {last_score} (1 reading so far).",
            warming_up=True,
        )

    prev = buffer[-2]
    prev_score = prev.get("score", 100)
    if last_score < _SOFT_SCORE_THRESHOLD and prev_score < _SOFT_SCORE_THRESHOLD:
        return SellSignal(
            level="SELL_SOFT",
            reason=(f"{cadence_label.title()} score {prev_score} -> {last_score}, "
                    f"both below {_SOFT_SCORE_THRESHOLD}."),
        )
    if last_score < _SOFT_SCORE_THRESHOLD:
        return SellSignal(
            level="WATCH",
            reason=f"{cadence_label.title()} score dropped to {last_score} (< {_SOFT_SCORE_THRESHOLD}); 1 of 2 readings.",
        )
    return SellSignal(
        level="HOLD",
        reason=f"{cadence_label.title()} score {last_score}.",
    )


def compute_signal(
    position: dict,
    *,
    current_price: float | None,
    current_score: int | None,
    latest_50dma: float | None,
    latest_200dma: float | None,
    latest_atr: float | None = None,
    universe_median_score: float | None = None,
) -> dict:
    """Return a dict with biweekly + monthly cadence signals plus live exit checks.

    Live SELL_HARD (trend break, 20% trailing stop, or ATR-trail) takes precedence over
    everything. A rank-decay SELL_SOFT (score below the universe median for N consecutive
    cadence readings) overrides the cadence-only soft verdict when no SELL_HARD fired.
    All new inputs are optional so existing callers keep their original behavior.
    """
    history = position.get("score_history", {"biweekly": [], "monthly": []})
    bi_buf = history.get("biweekly", [])
    mo_buf = history.get("monthly", [])

    biweekly = _cadence_signal(bi_buf, "biweekly")
    monthly = _cadence_signal(mo_buf, "monthly")

    # Live daily checks (override).
    high_since_entry = float(position.get("high_since_entry", position.get("entry_price", 0.0)))
    trailing_stop_price = high_since_entry * (1.0 - _TRAILING_STOP_PCT)
    trailing_stop_hit = (
        current_price is not None
        and high_since_entry > 0
        and current_price <= trailing_stop_price
    )
    trend_break = (
        latest_50dma is not None
        and latest_200dma is not None
        and latest_50dma < latest_200dma
    )
    # ATR-trail: chandelier-style stop that adapts to volatility. Effective stop is the
    # HIGHER of the ATR trail and the 200dma (don't hold below the long-term trend).
    atr_trail_price = None
    atr_trail_hit = False
    if latest_atr is not None and high_since_entry > 0 and current_price is not None:
        atr_stop = high_since_entry - _ATR_TRAIL_MULT * latest_atr
        atr_trail_price = max(atr_stop, latest_200dma) if latest_200dma is not None else atr_stop
        atr_trail_hit = current_price < atr_trail_price

    # Rank-decay: below the universe median for N consecutive cadence checks.
    rank_decay_count = int(position.get("rank_decay_count", 0) or 0)
    rank_decay_soft = rank_decay_count >= _RANK_DECAY_CHECKS
    below_median = (
        universe_median_score is not None
        and current_score is not None
        and current_score < universe_median_score
    )

    if trailing_stop_hit:
        hard = SellSignal(
            level="SELL_HARD",
            reason=(f"Trailing stop hit: ${current_price:.2f} <= "
                    f"${trailing_stop_price:.2f} (20% off high ${high_since_entry:.2f})."),
        )
        biweekly = monthly = hard
    elif atr_trail_hit:
        hard = SellSignal(
            level="SELL_HARD",
            reason=(f"ATR trail hit: ${current_price:.2f} < ${atr_trail_price:.2f} "
                    f"({_ATR_TRAIL_MULT:.0f}×ATR below high ${high_since_entry:.2f}, "
                    f"floored at 200dma)."),
        )
        biweekly = monthly = hard
    elif trend_break:
        hard = SellSignal(
            level="SELL_HARD",
            reason=(f"Trend break: 50dma ${latest_50dma:.2f} < 200dma ${latest_200dma:.2f} "
                    f"(death cross)."),
        )
        biweekly = monthly = hard
    elif rank_decay_soft:
        soft = SellSignal(
            level="SELL_SOFT",
            reason=(f"Rank decay: below the universe median for {rank_decay_count} "
                    f"consecutive checks — momentum leadership lost."),
        )
        # Only downgrade HOLD/WATCH; never override a cadence SELL_SOFT/HARD.
        if biweekly.level in ("HOLD", "WATCH"):
            biweekly = soft
        if monthly.level in ("HOLD", "WATCH"):
            monthly = soft

    return {
        "biweekly": biweekly.to_dict(),
        "monthly": monthly.to_dict(),
        "trend_break": bool(trend_break),
        "trailing_stop_hit": bool(trailing_stop_hit),
        "atr_trail_hit": bool(atr_trail_hit),
        "atr_trail_price": round(atr_trail_price, 2) if atr_trail_price is not None else None,
        "trailing_stop_price": round(trailing_stop_price, 2) if high_since_entry > 0 else None,
        "high_since_entry": round(high_since_entry, 2),
        "rank_decay_count": rank_decay_count,
        "below_universe_median": bool(below_median),
        "current_score": current_score,
    }


def compute_today_signal(
    position: dict,
    *,
    current_score: int | None,
    current_price: float | None,
    latest_50dma: float | None,
    latest_200dma: float | None,
    today: str | None = None,
) -> dict:
    """As-if-today verdict: append today's score (in memory only) to each cadence buffer
    and re-run the cadence rules. The persistent score_history is NOT mutated.

    Live SELL_HARD (trend break or trailing stop) overrides both cadence verdicts, same
    as compute_signal.
    """
    if current_score is None:
        unavailable = SellSignal(
            level="HOLD",
            reason="Current score unavailable — run a scan first.",
            warming_up=True,
        )
        return {
            "biweekly": unavailable.to_dict(),
            "monthly": unavailable.to_dict(),
        }

    history = position.get("score_history", {"biweekly": [], "monthly": []})
    # Shallow-copy the buffers so the append doesn't bleed into the stored dict.
    bi_buf = list(history.get("biweekly", []))
    mo_buf = list(history.get("monthly", []))
    today_label = today or "today"
    # Don't duplicate if the buffer already ends with today (e.g. ran the scan on an anchor).
    today_snap = {"date": today_label, "score": int(current_score)}
    if not bi_buf or bi_buf[-1].get("date") != today_label:
        bi_buf.append(today_snap)
    if not mo_buf or mo_buf[-1].get("date") != today_label:
        mo_buf.append(today_snap)

    biweekly = _cadence_signal(bi_buf, "biweekly")
    monthly = _cadence_signal(mo_buf, "monthly")

    # Mirror compute_signal's live-override logic so the "today" verdict matches what
    # the regular biweekly/monthly columns would show if SELL_HARD fires.
    high_since_entry = float(position.get("high_since_entry", position.get("entry_price", 0.0)))
    trailing_stop_price = high_since_entry * (1.0 - _TRAILING_STOP_PCT)
    trailing_stop_hit = (
        current_price is not None
        and high_since_entry > 0
        and current_price <= trailing_stop_price
    )
    trend_break = (
        latest_50dma is not None
        and latest_200dma is not None
        and latest_50dma < latest_200dma
    )
    if trailing_stop_hit:
        hard = SellSignal(
            level="SELL_HARD",
            reason=(f"Today: trailing stop hit — ${current_price:.2f} <= "
                    f"${trailing_stop_price:.2f} (20% off high ${high_since_entry:.2f})."),
        )
        biweekly = hard
        monthly = hard
    elif trend_break:
        hard = SellSignal(
            level="SELL_HARD",
            reason=(f"Today: trend break — 50dma ${latest_50dma:.2f} < "
                    f"200dma ${latest_200dma:.2f} (death cross)."),
        )
        biweekly = hard
        monthly = hard

    return {
        "biweekly": biweekly.to_dict(),
        "monthly": monthly.to_dict(),
    }


# ════════════════════════════════════════════════════════════════════════
# Rank-decay maintenance + earnings-blackout entry gate (Phase 5)
# ════════════════════════════════════════════════════════════════════════


def update_rank_decay(position: dict, current_score: int | None,
                      universe_median_score: float | None) -> int:
    """Update a position's consecutive below-median counter (call on cadence dates).

    Returns the new count. Resets to 0 on/above the median or when data is missing, so a
    single strong reading clears the decay. The scanner persists the result on the position.
    """
    if current_score is None or universe_median_score is None:
        return int(position.get("rank_decay_count", 0) or 0)
    count = int(position.get("rank_decay_count", 0) or 0)
    count = count + 1 if current_score < universe_median_score else 0
    position["rank_decay_count"] = count
    return count


def _coerce_date(d) -> date | None:
    if d is None:
        return None
    if isinstance(d, datetime):
        return d.date()
    if isinstance(d, date):
        return d
    try:
        return datetime.fromisoformat(str(d)[:10]).date()
    except ValueError:
        return None


def earnings_blackout(earnings_dates, today=None,
                      blackout_days: int = _EARNINGS_BLACKOUT_DAYS) -> dict:
    """Whether a new entry should be blocked/sized-down for an upcoming earnings event.

    Returns {"blocked": bool, "days_to_earnings": int|None, "reason": str}. PEAD aside, a
    fresh momentum entry right before a print is mostly a coin flip — block within the
    window. Unknown date -> not blocked, but low confidence (caller can reflect that).
    """
    today = _coerce_date(today) or date.today()
    upcoming = []
    for d in (earnings_dates or []):
        cd = _coerce_date(d)
        if cd is not None and cd >= today:
            upcoming.append((cd - today).days)
    if not upcoming:
        return {"blocked": False, "days_to_earnings": None,
                "reason": "No upcoming earnings date known (low confidence)."}
    days = min(upcoming)
    if days <= blackout_days:
        return {"blocked": True, "days_to_earnings": days,
                "reason": f"Earnings in {days}d — within {blackout_days}d blackout."}
    return {"blocked": False, "days_to_earnings": days,
            "reason": f"Earnings in {days}d — outside blackout."}
