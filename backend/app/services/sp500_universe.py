"""S&P 500 universe loader + Wikipedia refresh.

The list lives at ``backend/data/sp500_universe.txt`` (one ticker per line). It is
refreshed on demand by the user (POST /api/momentum/universe/refresh) — there is no
background scheduler in v1. The file's mtime is the canonical "last refreshed at",
and "next due" = mtime + 90 days as a soft quarterly reminder.

The scraper hits the Wikipedia constituents table and is intentionally tolerant of
column-name variation; if Wikipedia restructures the page the function raises and the
existing file is preserved untouched (the caller surfaces the error to the UI).
"""
from __future__ import annotations

from dataclasses import dataclass, asdict
from datetime import datetime, timedelta, timezone
from pathlib import Path

import requests
from bs4 import BeautifulSoup

_WIKIPEDIA_URL = "https://en.wikipedia.org/wiki/List_of_S%26P_500_companies"
_REFRESH_INTERVAL_DAYS = 90  # soft quarterly reminder
_UNIVERSE_PATH = Path(__file__).resolve().parent.parent.parent / "data" / "sp500_universe.txt"


@dataclass
class UniverseStatus:
    count: int
    last_refreshed_at: str | None  # ISO 8601 UTC
    next_due_at: str | None        # ISO 8601 UTC
    overdue: bool
    path: str

    def to_dict(self) -> dict:
        return asdict(self)


def _read_symbols(path: Path) -> list[str]:
    if not path.exists():
        return []
    symbols: list[str] = []
    for line in path.read_text(encoding="utf-8").splitlines():
        clean = line.strip().upper()
        if not clean or clean.startswith("#"):
            continue
        symbols.append(clean)
    return symbols


def get_universe(path: Path | None = None) -> list[str]:
    """Read the persisted S&P 500 list. Returns [] if the file doesn't exist yet."""
    return _read_symbols(path or _UNIVERSE_PATH)


def get_universe_status(path: Path | None = None) -> UniverseStatus:
    """Returns count + last-refreshed mtime + next-due ISO timestamps for the UI."""
    p = path or _UNIVERSE_PATH
    symbols = _read_symbols(p)
    if not p.exists():
        return UniverseStatus(
            count=0,
            last_refreshed_at=None,
            next_due_at=None,
            overdue=True,
            path=str(p),
        )
    mtime = datetime.fromtimestamp(p.stat().st_mtime, tz=timezone.utc)
    next_due = mtime + timedelta(days=_REFRESH_INTERVAL_DAYS)
    overdue = datetime.now(tz=timezone.utc) > next_due
    return UniverseStatus(
        count=len(symbols),
        last_refreshed_at=mtime.isoformat(),
        next_due_at=next_due.isoformat(),
        overdue=overdue,
        path=str(p),
    )


def _scrape_wikipedia() -> list[str]:
    """Fetches the SPX constituents table and returns a cleaned list of tickers."""
    headers = {
        "User-Agent": (
            "AlphaDip/0.1 (Personal dashboard; "
            "contact via repo: github.com/local/alphadip)"
        )
    }
    resp = requests.get(_WIKIPEDIA_URL, headers=headers, timeout=30)
    resp.raise_for_status()

    # Parse directly with bs4 — pandas.read_html dumps verbose error pages on
    # parser failure and adds an html5lib/lxml dependency we don't otherwise need.
    soup = BeautifulSoup(resp.text, "html.parser")
    table = soup.find("table", {"id": "constituents"})
    if table is None:
        # Fall back to the first wikitable (the constituents table is always the first one).
        table = soup.find("table", {"class": "wikitable"})
    if table is None:
        raise RuntimeError("Could not locate the constituents table on the S&P 500 Wikipedia page.")

    # Find the index of the column whose header reads "Symbol" / "Ticker".
    head_row = table.find("tr")
    headers_cells = [c.get_text(strip=True) for c in head_row.find_all(["th", "td"])]
    col_idx = None
    for i, name in enumerate(headers_cells):
        if name in ("Symbol", "Ticker", "Ticker symbol"):
            col_idx = i
            break
    if col_idx is None:
        raise RuntimeError(f"Could not find ticker column. Got headers: {headers_cells}")

    cleaned: list[str] = []
    seen: set[str] = set()
    for row in table.find_all("tr")[1:]:
        cells = row.find_all(["td", "th"])
        if len(cells) <= col_idx:
            continue
        sym = cells[col_idx].get_text(strip=True)
        # Wikipedia uses dots (BRK.B); yfinance uses hyphens (BRK-B).
        normalized = sym.strip().upper().replace(".", "-")
        if not normalized or normalized in seen:
            continue
        seen.add(normalized)
        cleaned.append(normalized)
    if len(cleaned) < 400:
        raise RuntimeError(f"Parsed only {len(cleaned)} tickers — Wikipedia layout may have changed.")
    return cleaned


def refresh_sp500_universe(path: Path | None = None) -> UniverseStatus:
    """Rescrape Wikipedia and overwrite the universe file. Returns updated status.

    Atomic write: writes to .tmp, then renames. Existing file is left untouched if the
    scrape fails (the exception propagates to the caller).
    """
    p = path or _UNIVERSE_PATH
    p.parent.mkdir(parents=True, exist_ok=True)
    symbols = _scrape_wikipedia()
    tmp = p.with_suffix(p.suffix + ".tmp")
    tmp.write_text("\n".join(symbols) + "\n", encoding="utf-8")
    tmp.replace(p)
    return get_universe_status(p)
