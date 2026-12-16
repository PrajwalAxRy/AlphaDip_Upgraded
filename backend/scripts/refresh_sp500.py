"""CLI wrapper: refresh the S&P 500 universe file from Wikipedia.

Usage (from repo root):
    python -m backend.scripts.refresh_sp500
    OR
    python backend/scripts/refresh_sp500.py
"""
from __future__ import annotations

import sys
from pathlib import Path

# Make `app.services...` importable when running this file directly.
_BACKEND = Path(__file__).resolve().parent.parent
if str(_BACKEND) not in sys.path:
    sys.path.insert(0, str(_BACKEND))

from app.services.sp500_universe import refresh_sp500_universe  # noqa: E402


def main() -> int:
    try:
        status = refresh_sp500_universe()
    except Exception as exc:  # noqa: BLE001
        print(f"FAILED: {exc}", file=sys.stderr)
        return 1
    print(
        f"OK  wrote {status.count} tickers  -> {status.path}\n"
        f"    last_refreshed_at = {status.last_refreshed_at}\n"
        f"    next_due_at       = {status.next_due_at}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
