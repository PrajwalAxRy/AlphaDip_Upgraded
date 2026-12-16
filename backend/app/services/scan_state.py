"""In-memory state for the (single) in-flight momentum scan.

Single-user app -> only one scan runs at a time. This module wraps that single
piece of mutable state behind a thread-safe interface so the API layer can poll
status while the scanner thread writes to it.

State shape (also the GET /scan/status response):
  {
    "status":       "idle" | "running" | "succeeded" | "failed",
    "phase":        human-readable label e.g. "Scoring prices" or "Fetching fundamentals"
    "processed":    int — items completed in the current phase
    "total":        int — items total in the current phase
    "percent":      0..100 — overall progress estimate
    "started_at":   ISO 8601 UTC or null
    "elapsed_seconds": float
    "result":       ScanResult dict when status == "succeeded"
    "error":        str when status == "failed"
  }

Progress weighting (overall percent):
  Price scoring phase  = 70% of the bar
  Fundamentals phase   = 30% of the bar
This roughly matches the empirical 2.5min / 1min split.
"""
from __future__ import annotations

import threading
import time
from datetime import datetime, timezone

_PHASE_WEIGHTS = {
    "price": 0.70,
    "fundamentals": 0.30,
}


class ScanState:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._reset()

    def _reset(self) -> None:
        self.status: str = "idle"
        self.phase: str = ""
        self.processed: int = 0
        self.total: int = 0
        self.phase_key: str = ""        # "price" | "fundamentals" | ""
        self.price_processed: int = 0
        self.price_total: int = 0
        self.fund_processed: int = 0
        self.fund_total: int = 0
        self.started_at: float | None = None
        self.result: dict | None = None
        self.error: str | None = None

    # ---- writer helpers (scanner thread) ----------------------------
    def begin(self, universe_size: int) -> bool:
        """Mark a scan as started. Returns False if one was already running."""
        with self._lock:
            if self.status == "running":
                return False
            self._reset()
            self.status = "running"
            self.started_at = time.time()
            self.price_total = universe_size
            self.phase_key = "price"
            self.phase = "Scoring prices"
            self.total = universe_size
            return True

    def update_price(self, processed: int, total: int | None = None) -> None:
        with self._lock:
            self.price_processed = processed
            if total is not None and total > 0:
                self.price_total = total
            if self.phase_key == "price":
                self.processed = processed
                if total is not None and total > 0:
                    self.total = total

    def start_fundamentals(self, total: int) -> None:
        with self._lock:
            self.phase_key = "fundamentals"
            self.phase = "Fetching fundamentals"
            self.fund_total = total
            self.fund_processed = 0
            self.processed = 0
            self.total = total

    def update_fundamentals(self, processed: int, total: int | None = None) -> None:
        with self._lock:
            self.fund_processed = processed
            if total is not None and total > 0:
                self.fund_total = total
            if self.phase_key == "fundamentals":
                self.processed = processed
                if total is not None and total > 0:
                    self.total = total

    def finish_success(self, result: dict) -> None:
        with self._lock:
            self.status = "succeeded"
            self.result = result
            self.phase = "Done"
            # Force the bar to 100% so the UI doesn't sit at 99 on success.
            self.processed = self.total or 1
            self.price_processed = self.price_total
            self.fund_processed = self.fund_total

    def finish_failure(self, error: str) -> None:
        with self._lock:
            self.status = "failed"
            self.error = error
            self.phase = "Failed"

    # ---- reader (API thread) ----------------------------------------
    def snapshot(self) -> dict:
        with self._lock:
            elapsed = (time.time() - self.started_at) if self.started_at else 0.0
            # Overall percent: weighted by phase.
            price_pct = (
                (self.price_processed / self.price_total) if self.price_total else 0.0
            )
            fund_pct = (
                (self.fund_processed / self.fund_total) if self.fund_total else 0.0
            )
            overall = 100.0 * (
                _PHASE_WEIGHTS["price"] * price_pct
                + _PHASE_WEIGHTS["fundamentals"] * fund_pct
            )
            if self.status == "succeeded":
                overall = 100.0
            return {
                "status": self.status,
                "phase": self.phase,
                "phase_key": self.phase_key,
                "processed": self.processed,
                "total": self.total,
                "percent": round(overall, 1),
                "price_processed": self.price_processed,
                "price_total": self.price_total,
                "fund_processed": self.fund_processed,
                "fund_total": self.fund_total,
                "started_at": (
                    datetime.fromtimestamp(self.started_at, tz=timezone.utc).isoformat()
                    if self.started_at else None
                ),
                "elapsed_seconds": round(elapsed, 1),
                "result": self.result,
                "error": self.error,
            }


# Single module-level singleton — single-user app, one scan at a time.
_state = ScanState()


def get_state() -> ScanState:
    return _state
