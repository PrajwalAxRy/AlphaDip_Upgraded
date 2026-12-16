"""Single-user JSON store for momentum positions.

Schema lives at ``backend/data/momentum_positions.json`` (gitignored). Writes are
atomic (write to .tmp -> fsync -> rename) and a .bak of the last-known-good file is
kept so a corruption never wipes the user's positions silently.
"""
from __future__ import annotations

import json
import os
import threading
import uuid
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

_STORE_PATH = Path(__file__).resolve().parent.parent.parent / "data" / "momentum_positions.json"


def _empty_state() -> dict:
    return {"open": [], "closed": []}


class PositionStoreError(Exception):
    pass


@dataclass
class PositionStore:
    """Thread-safe JSON-file-backed position store. Construct once per process."""
    path: Path = _STORE_PATH
    _lock: threading.Lock = None  # type: ignore[assignment]

    def __post_init__(self):
        # Dataclass + Lock interplay: replace the sentinel with a real Lock after init.
        if self._lock is None:
            self._lock = threading.Lock()
        self.path.parent.mkdir(parents=True, exist_ok=True)

    # ---- IO ---------------------------------------------------------------
    def _read(self) -> dict:
        if not self.path.exists():
            return _empty_state()
        try:
            return json.loads(self.path.read_text(encoding="utf-8"))
        except (json.JSONDecodeError, OSError):
            # Try the .bak fallback so a corrupted main file doesn't lose data.
            bak = self.path.with_suffix(self.path.suffix + ".bak")
            if bak.exists():
                try:
                    return json.loads(bak.read_text(encoding="utf-8"))
                except (json.JSONDecodeError, OSError):
                    pass
            return _empty_state()

    def _write(self, state: dict) -> None:
        # Snapshot current good file -> .bak before overwriting.
        if self.path.exists():
            bak = self.path.with_suffix(self.path.suffix + ".bak")
            try:
                bak.write_bytes(self.path.read_bytes())
            except OSError:
                pass

        tmp = self.path.with_suffix(self.path.suffix + ".tmp")
        with tmp.open("w", encoding="utf-8") as f:
            json.dump(state, f, indent=2, sort_keys=False)
            f.flush()
            os.fsync(f.fileno())
        tmp.replace(self.path)

    # ---- CRUD -------------------------------------------------------------
    def list_open(self) -> list[dict]:
        with self._lock:
            return list(self._read().get("open", []))

    def list_closed(self) -> list[dict]:
        with self._lock:
            return list(self._read().get("closed", []))

    def has_open_for(self, symbol: str) -> bool:
        symbol = symbol.upper()
        return any(p["symbol"].upper() == symbol for p in self.list_open())

    def add_position(
        self, *, symbol: str, entry_price: float, entry_date: str, notes: str | None = None
    ) -> dict:
        """Append a new open position. Raises if an open position already exists for the symbol."""
        symbol = symbol.strip().upper()
        with self._lock:
            state = self._read()
            for p in state.get("open", []):
                if p["symbol"].upper() == symbol:
                    raise PositionStoreError(f"Open position already exists for {symbol}.")
            new_pos = {
                "id": str(uuid.uuid4()),
                "symbol": symbol,
                "entry_price": float(entry_price),
                "entry_date": entry_date,
                "notes": notes or "",
                "high_since_entry": float(entry_price),
                "score_history": {"biweekly": [], "monthly": []},
                "created_at": datetime.now(tz=timezone.utc).isoformat(),
            }
            state.setdefault("open", []).append(new_pos)
            self._write(state)
            return new_pos

    def update_position(self, position_id: str, **fields) -> dict | None:
        """Update arbitrary fields on an open position. Returns updated row or None."""
        with self._lock:
            state = self._read()
            for p in state.get("open", []):
                if p["id"] == position_id:
                    p.update(fields)
                    self._write(state)
                    return p
            return None

    def close_position(
        self, position_id: str, *, exit_price: float, exit_reason: str | None = None
    ) -> dict | None:
        """Move an open position to closed; compute return_pct. Returns closed row or None."""
        with self._lock:
            state = self._read()
            open_list = state.get("open", [])
            idx = next((i for i, p in enumerate(open_list) if p["id"] == position_id), None)
            if idx is None:
                return None
            pos = open_list.pop(idx)
            entry = float(pos["entry_price"])
            ex = float(exit_price)
            return_pct = ((ex - entry) / entry * 100.0) if entry > 0 else 0.0
            closed = {
                **pos,
                "exit_price": ex,
                "exit_date": datetime.now(tz=timezone.utc).date().isoformat(),
                "exit_reason": exit_reason or "manual",
                "return_pct": round(return_pct, 2),
                "closed_at": datetime.now(tz=timezone.utc).isoformat(),
            }
            state.setdefault("closed", []).append(closed)
            self._write(state)
            return closed
