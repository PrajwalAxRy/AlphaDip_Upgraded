"""Per-data-family disk cache with TTLs (improved-thesis Phase 6).

Expanding fundamentals/revisions enrichment from top-50 to a wider set would blow past the
~3-4 min scan budget without caching. Cache by data family at the cadence each family
actually changes: prices daily, statements weekly, revisions daily, info/sectors daily.

Lightweight on purpose — JSON for dict-shaped payloads, parquet for DataFrames — keyed by
``family/key``. Stale or missing entries return None so the caller refetches.
"""
from __future__ import annotations

import json
import time
from pathlib import Path
from typing import Any, Callable

import pandas as pd

_CACHE_ROOT = Path(__file__).resolve().parent.parent.parent / "data" / "cache"

# Default TTLs per family (seconds).
TTL = {
    "prices": 24 * 3600,
    "info": 24 * 3600,
    "revisions": 24 * 3600,
    "statements": 7 * 24 * 3600,
    "fundamentals": 24 * 3600,
    "events": 24 * 3600,
}


def _safe_key(key: str) -> str:
    return "".join(c if c.isalnum() or c in "-_." else "_" for c in key)


def _path(family: str, key: str, suffix: str) -> Path:
    d = _CACHE_ROOT / family
    d.mkdir(parents=True, exist_ok=True)
    return d / f"{_safe_key(key)}{suffix}"


def _fresh(path: Path, ttl: int) -> bool:
    try:
        return path.exists() and (time.time() - path.stat().st_mtime) < ttl
    except OSError:
        return False


def cached_json(family: str, key: str, producer: Callable[[], Any],
                *, ttl: int | None = None) -> Any:
    """Return cached JSON for family/key, else call producer(), cache, and return it."""
    ttl = ttl if ttl is not None else TTL.get(family, 24 * 3600)
    path = _path(family, key, ".json")
    if _fresh(path, ttl):
        try:
            return json.loads(path.read_text())
        except (OSError, ValueError):
            pass
    value = producer()
    try:
        path.write_text(json.dumps(value, default=str))
    except (OSError, TypeError):
        pass
    return value


def cached_parquet(family: str, key: str, producer: Callable[[], pd.DataFrame | None],
                   *, ttl: int | None = None) -> pd.DataFrame | None:
    """Return cached DataFrame for family/key, else call producer(), cache, and return it."""
    ttl = ttl if ttl is not None else TTL.get(family, 24 * 3600)
    path = _path(family, key, ".parquet")
    if _fresh(path, ttl):
        try:
            return pd.read_parquet(path)
        except Exception:  # noqa: BLE001
            pass
    value = producer()
    if isinstance(value, pd.DataFrame) and not value.empty:
        try:
            value.to_parquet(path)
        except Exception:  # noqa: BLE001
            pass
    return value


def clear(family: str | None = None) -> None:
    """Delete a family's cache (or the whole cache root). Best-effort."""
    import shutil
    target = _CACHE_ROOT / family if family else _CACHE_ROOT
    try:
        shutil.rmtree(target)
    except OSError:
        pass
