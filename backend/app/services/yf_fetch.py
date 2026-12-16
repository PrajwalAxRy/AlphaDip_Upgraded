"""yfinance fetch helpers shared by MarketDataService and the momentum scanner.

These are stateless wrappers around yfinance — no caching here (each caller decides
its own caching strategy). yfinance already uses curl_cffi internally for browser
impersonation, so no custom session is needed in v1.
"""
from __future__ import annotations

import pandas as pd
import yfinance as yf


class FetchError(Exception):
    pass


def fetch_history(symbol: str, *, period: str = "2y", interval: str = "1d") -> pd.DataFrame:
    """Fetch raw OHLCV history for one symbol. Sorted, tz-naive index. Raises on failure.

    Returns an empty frame if yfinance returns no rows (e.g. unknown symbol).
    """
    try:
        history = yf.Ticker(symbol).history(
            period=period,
            interval=interval,
            auto_adjust=False,
            actions=False,
        )
    except Exception as exc:  # noqa: BLE001
        raise FetchError(f"yfinance fetch for {symbol} failed: {exc}") from exc
    if not isinstance(history, pd.DataFrame) or history.empty:
        return pd.DataFrame()
    history = history.sort_index()
    if getattr(history.index, "tz", None) is not None:
        history = history.copy()
        history.index = history.index.tz_localize(None)
    return history


def fetch_spy_close(period: str = "5y") -> pd.Series | None:
    """Fetch the SPY adjusted close series (None on failure — caller treats as neutral)."""
    try:
        hist = fetch_history("SPY", period=period, interval="1d")
        if hist.empty:
            return None
        col = "Adj Close" if "Adj Close" in hist.columns else "Close"
        return hist[col].rename("SPY")
    except FetchError:
        return None
