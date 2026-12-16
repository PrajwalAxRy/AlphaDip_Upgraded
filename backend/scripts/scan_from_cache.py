"""Refresh the live momentum cache from LOCALLY-CACHED daily prices (no live S&P fetch).

Runs the real improved two-pass scanner, but sources each name's OHLCV from the on-disk
price cache (the last bar = "yesterday's close", used as today). Sectors come from the
static map and fundamentals/revisions are stubbed offline, so the run is fully network-free
and fast. Populates backend/data/momentum_scores_cache.parquet so the dashboard shows the
improved cross-sectional strategy (core rank, overextension band, eligibility, suggested
size, price-confidence). Fundamental columns (quality/valuation/revisions) stay UNKNOWN —
run a normal live scan when you want those enriched.

Usage (from repo root):
    python backend/scripts/scan_from_cache.py
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

import pandas as pd

_BACKEND = Path(__file__).resolve().parent.parent
if str(_BACKEND) not in sys.path:
    sys.path.insert(0, str(_BACKEND))

from app.services import momentum_scanner as MS              # noqa: E402
from app.services import sectors                              # noqa: E402
from app.services.fundamentals import Fundamentals, QUALITY_UNKNOWN  # noqa: E402
from app.services.revisions import Revisions                 # noqa: E402
from app.services.sp500_history import load_history          # noqa: E402

_PRICE_CACHE = _BACKEND.parent / "Backtesting" / ".cache"


def _load_cached(sym: str) -> pd.DataFrame:
    p = _PRICE_CACHE / f"{sym}.parquet"
    if not p.exists():
        return pd.DataFrame()
    try:
        return pd.read_parquet(p)
    except Exception:  # noqa: BLE001
        return pd.DataFrame()


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--live-fundamentals", action="store_true",
                    help="Enrich the top-N with LIVE fundamentals + revisions (network).")
    args = ap.parse_args()

    # Universe = current S&P members that we actually have cached prices for.
    hist = load_history()
    members = hist.members_on(pd.Timestamp.today().date())
    cached = {p.stem for p in _PRICE_CACHE.glob("*.parquet") if ".earnings" not in p.stem}
    universe = sorted(members & cached)
    print(f"Members with cached prices: {len(universe)} (of {len(members)} members)")
    if not universe:
        print("No cached prices found — run the DCA backtest fetch first.", file=sys.stderr)
        return 1

    spy = _load_cached("SPY")
    spy_close = spy["close"].rename("SPY") if "close" in spy.columns else None

    # ── Prices/benchmark always offline; sector lookups for the 501-name pass stay static.
    MS._cached_history = _load_cached
    MS.fetch_spy_close = lambda period="2y": spy_close
    MS.get_sector = lambda s: sectors._STATIC_SECTORS.get(s.upper())  # static only, no net
    MS.get_sector_etf = lambda s, **k: None                           # -> SPY benchmark
    if args.live_fundamentals:
        print("Live fundamentals + revisions enrichment ENABLED for the top-N (network).")
        # Leave MS.fetch_fundamentals / MS.fetch_revisions as the REAL live functions.
    else:
        MS.fetch_fundamentals = lambda s: Fundamentals(
            trailing_pe=None, revenue_growth_yoy=None, quality=QUALITY_UNKNOWN,
            quality_reason="offline scan (no live fundamentals)", data_fields_present=0)
        MS.fetch_revisions = lambda s: Revisions(None, None, None, None, None, "offline scan")

    done = {"n": 0}

    def progress(i, total):
        if i % 100 == 0 or i == total:
            print(f"  priced {i}/{total}")
    def fprog(i, total):
        if i % 10 == 0 or i == total:
            print(f"  fundamentals {i}/{total}" if args.live_fundamentals
                  else "  (fundamentals enrichment skipped — offline)")

    result = MS.run_scan(universe=universe, progress_callback=progress,
                         fundamentals_progress_callback=fprog)
    print(f"\nDONE: scanned {result.universe_size}, scored {result.succeeded}, "
          f"skipped {result.skipped} in {result.duration_seconds}s")
    print(f"Cache: {result.cache_path}")

    # Quick top-10 preview.
    df = MS.read_cache()
    if not df.empty:
        cols = ["symbol", "score", "stage", "overext_band", "eligible", "suggested_weight"]
        cols = [c for c in cols if c in df.columns]
        print("\nTop 10 by score:")
        print(df.sort_values("score", ascending=False).head(10)[cols].to_string(index=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
