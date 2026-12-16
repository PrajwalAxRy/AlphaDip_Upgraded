"""Point-in-time S&P 500 membership, reconstructed from the committed change timeline.

Reads ``backend/data/sp500_membership.json`` (built by scripts/build_sp500_history.py) and
answers "who was in the index on date D" by walking the change list backward from the scraped
current snapshot.

Reconstruction (uniform, handles FUTURE-dated changes too):
    members_on(D) = current, with every change whose effective_date > D REVERSED
                    (discard the 'added', re-add the 'removed'), applied newest -> oldest.

So members_on(today) reverses only the future-scheduled changes; members_on(2022-01-01)
reverses everything that happened after that date. No separate normalization needed.

Caveat: the Wikipedia changes table is good but imperfect (occasional missing rows, ticker
reuse, announcement-vs-effective edge cases). Reconstruction error grows the further back you
go; over a ~5-year window it is acceptable for research, not audit.
"""
from __future__ import annotations

import json
from datetime import date, datetime
from pathlib import Path

_PATH = Path(__file__).resolve().parent.parent.parent / "data" / "sp500_membership.json"


def _to_date(d) -> date:
    # NB: datetime / pandas.Timestamp are subclasses of date, so check datetime FIRST
    # and normalize to a plain date to keep comparisons type-consistent.
    if isinstance(d, datetime):
        return d.date()
    if hasattr(d, "date") and not isinstance(d, date):  # pandas.Timestamp etc.
        return d.date()
    if isinstance(d, date):
        return d
    return datetime.strptime(str(d)[:10], "%Y-%m-%d").date()


class SP500History:
    """Loaded membership timeline with point-in-time queries."""

    def __init__(self, payload: dict):
        self.as_of = _to_date(payload["as_of"])
        self.current = set(payload["current"])
        # Newest -> oldest, each with a parsed date.
        self.changes = sorted(
            ({"date": _to_date(c["date"]), "added": c.get("added"), "removed": c.get("removed")}
             for c in payload["changes"]),
            key=lambda c: c["date"], reverse=True,
        )

    @classmethod
    def load(cls, path: Path | None = None) -> "SP500History":
        p = path or _PATH
        return cls(json.loads(p.read_text()))

    def members_on(self, d) -> set[str]:
        """Set of tickers that were S&P 500 members on date ``d``."""
        d = _to_date(d)
        members = set(self.current)
        for ch in self.changes:           # newest -> oldest
            if ch["date"] > d:            # this change happened AFTER d -> reverse it
                if ch["added"]:
                    members.discard(ch["added"])
                if ch["removed"]:
                    members.add(ch["removed"])
            else:
                break                     # changes are sorted desc; the rest are <= d
        return members

    def union_in_range(self, start, end) -> set[str]:
        """Every ticker that was a member at any point in [start, end].

        = members at the start of the window  ∪  everything ADDED during the window.
        (Names removed during the window were members at start, so already included.)
        """
        start, end = _to_date(start), _to_date(end)
        u = self.members_on(start)
        for ch in self.changes:
            if start < ch["date"] <= end and ch["added"]:
                u.add(ch["added"])
        return u

    def membership_provider(self):
        """Return a callable date -> set[str] for the backtester (pandas Timestamp ok)."""
        def provider(d) -> set[str]:
            return self.members_on(d)
        return provider


def load_history(path: Path | None = None) -> SP500History:
    return SP500History.load(path)
