"""Sector mapping: symbol -> GICS-ish sector + a tradeable sector ETF.

Used two ways by the momentum upgrade:
  * the sector ETF feeds the relative-strength factor (improved core rank), and
  * the sector label routes valuation (financials use P/B + ROE, not generic P/E) and
    defines the peer group for sector-relative z-scoring.

yfinance ``info["sector"]`` is the live source (cached daily). A committed static table is
the fallback so the scan never depends on a flaky lookup for the names we care about.
"""
from __future__ import annotations

import json
import time
from pathlib import Path

import yfinance as yf

_CACHE_PATH = Path(__file__).resolve().parent.parent.parent / "data" / "sector_cache.json"
_CACHE_TTL_SECONDS = 24 * 3600  # sectors change rarely; refresh daily

# yfinance sector string -> SPDR sector ETF.
SECTOR_ETF = {
    "Technology": "XLK",
    "Information Technology": "XLK",
    "Financial Services": "XLF",
    "Financials": "XLF",
    "Healthcare": "XLV",
    "Health Care": "XLV",
    "Consumer Cyclical": "XLY",
    "Consumer Discretionary": "XLY",
    "Consumer Defensive": "XLP",
    "Consumer Staples": "XLP",
    "Energy": "XLE",
    "Industrials": "XLI",
    "Basic Materials": "XLB",
    "Materials": "XLB",
    "Real Estate": "XLRE",
    "Utilities": "XLU",
    "Communication Services": "XLC",
}

FINANCIAL_SECTORS = {"Financial Services", "Financials"}

# Static fallback for common large caps (covers the cached backtest universe + majors).
_STATIC_SECTORS: dict[str, str] = {
    "AAPL": "Technology", "MSFT": "Technology", "NVDA": "Technology", "AVGO": "Technology",
    "ASML": "Technology", "AMD": "Technology", "ANET": "Technology", "AMAT": "Technology",
    "KLAC": "Technology", "CDNS": "Technology", "SNPS": "Technology", "INTU": "Technology",
    "ADBE": "Technology", "CRM": "Technology", "ORCL": "Technology", "TSM": "Technology",
    "ARM": "Technology", "FICO": "Technology", "PLTR": "Technology", "PANW": "Technology",
    "GOOGL": "Communication Services", "GOOG": "Communication Services",
    "META": "Communication Services", "NFLX": "Communication Services",
    "AMZN": "Consumer Cyclical", "TSLA": "Consumer Cyclical", "HD": "Consumer Cyclical",
    "MCD": "Consumer Cyclical", "BKNG": "Consumer Cyclical",
    "COST": "Consumer Defensive", "WMT": "Consumer Defensive", "PG": "Consumer Defensive",
    "KO": "Consumer Defensive", "PEP": "Consumer Defensive",
    "JPM": "Financial Services", "GS": "Financial Services", "MS": "Financial Services",
    "BAC": "Financial Services", "WFC": "Financial Services", "V": "Financial Services",
    "MA": "Financial Services", "ICE": "Financial Services", "SPGI": "Financial Services",
    "BLK": "Financial Services", "AXP": "Financial Services", "C": "Financial Services",
    "BRK-B": "Financial Services",
    "LLY": "Healthcare", "UNH": "Healthcare", "JNJ": "Healthcare", "ABBV": "Healthcare",
    "ISRG": "Healthcare", "MRK": "Healthcare", "TMO": "Healthcare",
    "XOM": "Energy", "CVX": "Energy", "COP": "Energy",
    "CAT": "Industrials", "GE": "Industrials", "HON": "Industrials", "VRT": "Industrials",
    "UNP": "Industrials", "BA": "Industrials", "ETN": "Industrials",
    "LIN": "Basic Materials", "SHW": "Basic Materials",
    "NEE": "Utilities", "DUK": "Utilities",
    "PLD": "Real Estate", "AMT": "Real Estate",
    "CNSWF": "Technology",
}


def _load_cache() -> dict:
    try:
        return json.loads(_CACHE_PATH.read_text())
    except (OSError, ValueError):
        return {}


def _save_cache(cache: dict) -> None:
    try:
        _CACHE_PATH.parent.mkdir(parents=True, exist_ok=True)
        _CACHE_PATH.write_text(json.dumps(cache, indent=0))
    except OSError:
        pass


def _fetch_sector(symbol: str) -> str | None:
    try:
        info = yf.Ticker(symbol).info or {}
        sec = info.get("sector")
        return str(sec) if sec else None
    except Exception:  # noqa: BLE001
        return None


def get_sector(symbol: str, *, use_cache: bool = True) -> str | None:
    """Best-effort sector for a symbol. Cache -> yfinance -> static fallback."""
    sym = symbol.upper()
    cache = _load_cache() if use_cache else {}
    entry = cache.get(sym)
    now = time.time()
    if entry and (now - entry.get("ts", 0)) < _CACHE_TTL_SECONDS and entry.get("sector"):
        return entry["sector"]

    sector = _fetch_sector(sym) or _STATIC_SECTORS.get(sym)
    if sector and use_cache:
        cache[sym] = {"sector": sector, "ts": now}
        _save_cache(cache)
    return sector or _STATIC_SECTORS.get(sym)


def get_sector_etf(symbol: str, *, use_cache: bool = True) -> str | None:
    """Sector ETF ticker for a symbol's sector (None if sector unknown/unmapped)."""
    sec = get_sector(symbol, use_cache=use_cache)
    return SECTOR_ETF.get(sec) if sec else None


def is_financial(symbol: str, *, use_cache: bool = True) -> bool:
    return get_sector(symbol, use_cache=use_cache) in FINANCIAL_SECTORS


def sector_etf_for_sector(sector: str | None) -> str | None:
    return SECTOR_ETF.get(sector) if sector else None
