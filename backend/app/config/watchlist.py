from __future__ import annotations

from os import getenv
from pathlib import Path

DEFAULT_WATCHLIST = [
    "AAPL",
    "MSFT",
    "GOOGL",
    "AMZN",
    "NVDA",
    "META",
    "TSLA",
]

WATCHLIST_FILE_PATH = Path(__file__).resolve().parent.parent / "watchlist.txt"


def parse_watchlist(raw_symbols: str | None) -> list[str]:
    if not raw_symbols:
        return []

    clean_symbols: list[str] = []
    normalized_text = raw_symbols.replace("\n", ",")
    for symbol in normalized_text.split(","):
        normalized = symbol.strip().upper()
        if normalized and normalized not in clean_symbols:
            clean_symbols.append(normalized)

    return clean_symbols


def read_watchlist_from_file(path: Path) -> list[str]:
    try:
        content = path.read_text(encoding="utf-8")
    except OSError:
        return []

    # Allow one symbol per line and ignore comments/blank lines.
    cleaned_lines = []
    for line in content.splitlines():
        stripped = line.strip()
        if not stripped or stripped.startswith("#"):
            continue
        cleaned_lines.append(stripped)

    return parse_watchlist(",".join(cleaned_lines))


def get_watchlist() -> list[str]:
    from_file = read_watchlist_from_file(WATCHLIST_FILE_PATH)
    if from_file:
        return from_file

    configured = parse_watchlist(getenv("ALPHADIP_WATCHLIST", ""))
    return configured or DEFAULT_WATCHLIST.copy()
