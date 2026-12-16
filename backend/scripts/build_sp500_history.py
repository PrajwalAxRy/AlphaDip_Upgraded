"""Build a committed point-in-time S&P 500 membership timeline from Wikipedia.

Scrapes BOTH tables on the constituents page:
  * the current constituents list, and
  * the "Selected changes to the list" table (table#changes): Effective Date /
    Added (Ticker, Security) / Removed (Ticker, Security) / Reason.

Writes ``backend/data/sp500_membership.json`` so the backtest is reproducible & offline:
    { "as_of": "YYYY-MM-DD", "current": [...tickers...],
      "changes": [ {"date": "YYYY-MM-DD", "added": "X"|null, "removed": "Y"|null}, ... ] }

Run from repo root:
    python backend/scripts/build_sp500_history.py
"""
from __future__ import annotations

import json
import sys
from datetime import date, datetime
from pathlib import Path

import requests
from bs4 import BeautifulSoup

_URL = "https://en.wikipedia.org/wiki/List_of_S%26P_500_companies"
_OUT = Path(__file__).resolve().parent.parent / "data" / "sp500_membership.json"
_HEADERS = {"User-Agent": "AlphaDip/0.1 (personal research; github.com/local/alphadip)"}


def _norm(ticker: str) -> str | None:
    """Wikipedia dots -> yfinance hyphens; blank -> None."""
    t = (ticker or "").strip().upper().replace(".", "-")
    return t or None


def _parse_date(s: str) -> str | None:
    s = s.strip()
    for fmt in ("%B %d, %Y", "%b %d, %Y", "%Y-%m-%d"):
        try:
            return datetime.strptime(s, fmt).date().isoformat()
        except ValueError:
            continue
    return None


def _scrape() -> tuple[list[str], list[dict]]:
    resp = requests.get(_URL, headers=_HEADERS, timeout=30)
    resp.raise_for_status()
    soup = BeautifulSoup(resp.text, "html.parser")

    # ── Current constituents ──
    cons = soup.find("table", {"id": "constituents"}) or soup.find("table", {"class": "wikitable"})
    if cons is None:
        raise RuntimeError("constituents table not found")
    head = [c.get_text(strip=True) for c in cons.find("tr").find_all(["th", "td"])]
    col = next((i for i, h in enumerate(head) if h in ("Symbol", "Ticker", "Ticker symbol")), None)
    if col is None:
        raise RuntimeError(f"ticker column not found in {head}")
    current: list[str] = []
    seen: set[str] = set()
    for row in cons.find_all("tr")[1:]:
        cells = row.find_all(["td", "th"])
        if len(cells) <= col:
            continue
        t = _norm(cells[col].get_text(strip=True))
        if t and t not in seen:
            seen.add(t)
            current.append(t)
    if len(current) < 400:
        raise RuntimeError(f"only {len(current)} current tickers — layout changed?")

    # ── Changes table ──
    ch_tbl = soup.find("table", {"id": "changes"})
    if ch_tbl is None:
        tables = soup.find_all("table", {"class": "wikitable"})
        ch_tbl = tables[1] if len(tables) > 1 else None
    if ch_tbl is None:
        raise RuntimeError("changes table not found")

    changes: list[dict] = []
    last_date: str | None = None
    for row in ch_tbl.find_all("tr"):
        cells = [c.get_text(strip=True) for c in row.find_all(["td", "th"])]
        if not cells:
            continue
        # Skip the 2-row header ("Effective Date"/"Added"/... and "Ticker"/"Security"/...).
        if cells[0] in ("Effective Date", "Date") or cells[0] == "Ticker":
            continue
        # Full row: [date, add_t, add_sec, rem_t, rem_sec, reason]. Ragged rows (rowspan-
        # collapsed date) start with the added ticker instead of a date.
        d = _parse_date(cells[0])
        if d is not None:
            last_date = d
            add_t = cells[1] if len(cells) > 1 else ""
            rem_t = cells[3] if len(cells) > 3 else ""
        else:
            # Date was rowspanned from the previous row.
            if last_date is None:
                continue
            d = last_date
            add_t = cells[0] if len(cells) > 0 else ""
            rem_t = cells[2] if len(cells) > 2 else ""
        added, removed = _norm(add_t), _norm(rem_t)
        if added is None and removed is None:
            continue
        changes.append({"date": d, "added": added, "removed": removed})

    if len(changes) < 100:
        raise RuntimeError(f"only {len(changes)} changes parsed — layout changed?")
    return current, changes


def main() -> int:
    try:
        current, changes = _scrape()
    except Exception as exc:  # noqa: BLE001
        print(f"FAILED: {exc}", file=sys.stderr)
        return 1
    payload = {"as_of": date.today().isoformat(), "current": current, "changes": changes}
    _OUT.parent.mkdir(parents=True, exist_ok=True)
    tmp = _OUT.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(payload, indent=0))
    tmp.replace(_OUT)
    earliest = min(c["date"] for c in changes)
    print(f"OK wrote {_OUT}\n    current={len(current)} changes={len(changes)} "
          f"earliest={earliest} as_of={payload['as_of']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
