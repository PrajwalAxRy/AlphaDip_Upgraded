"""
Alpha Score Backtesting Framework — Data Loader
Fetches OHLCV data via yfinance with caching.
"""

import os
import time
import pandas as pd
import yfinance as yf
from datetime import datetime, timedelta

import config

CACHE_DIR = os.path.join(os.path.dirname(__file__), ".cache")


def fetch_data(
    tickers: list[str],
    start: str | None = None,
    end: str | None = None,
    extra_lookback_days: int = 800,
    use_cache: bool = True,
) -> dict[str, pd.DataFrame]:
    """
    Download adjusted OHLCV data for *tickers* (plus SPY benchmark).
    Caches to disk so subsequent runs don't hit the API again.
    """
    start = start or config.BACKTEST_START
    end = end or (config.BACKTEST_END or datetime.today().strftime("%Y-%m-%d"))

    fetch_start = (
        pd.Timestamp(start) - timedelta(days=extra_lookback_days)
    ).strftime("%Y-%m-%d")

    all_tickers = list(set(tickers + [config.BENCHMARK]))

    if use_cache:
        os.makedirs(CACHE_DIR, exist_ok=True)

    print(f"Loading data for {len(all_tickers)} tickers "
          f"({fetch_start} → {end}) ...")

    data: dict[str, pd.DataFrame] = {}
    for ticker in all_tickers:
        cache_path = os.path.join(CACHE_DIR, f"{ticker}.parquet")

        # Try cache first
        if use_cache and os.path.exists(cache_path):
            df = pd.read_parquet(cache_path)
            if len(df) >= config.MIN_DATA_DAYS:
                data[ticker] = df
                print(f"  ✓  {ticker}: {len(df)} days (cached)")
                continue

        # Download
        for attempt in range(3):
            try:
                raw = yf.download(
                    ticker,
                    start=fetch_start,
                    end=end,
                    auto_adjust=True,
                    progress=False,
                )
                if raw.empty:
                    # yfinance returns empty on rate limit — treat as retryable
                    wait = 15 * (attempt + 1)
                    print(f"  ⏳ {ticker}: empty response, waiting {wait}s (attempt {attempt+1}/3) ...")
                    time.sleep(wait)
                    continue

                df = raw.rename(columns={
                    "Open": "open", "High": "high", "Low": "low",
                    "Close": "close", "Volume": "volume",
                })
                if isinstance(df.columns, pd.MultiIndex):
                    df.columns = df.columns.droplevel("Ticker")

                df = df[["open", "high", "low", "close", "volume"]].dropna()
                df = df.sort_index()
                df.index.name = "date"

                if len(df) < config.MIN_DATA_DAYS:
                    print(f"  ⚠  {ticker}: only {len(df)} days — skipping")
                    break

                # Cache to disk
                if use_cache:
                    df.to_parquet(cache_path)

                data[ticker] = df
                print(f"  ✓  {ticker}: {len(df)} days loaded")
                break
            except Exception as e:
                if "Rate" in str(e) or "429" in str(e):
                    wait = 10 * (attempt + 1)
                    print(f"  ⏳ {ticker}: rate limited, waiting {wait}s ...")
                    time.sleep(wait)
                else:
                    print(f"  ✗  {ticker}: {e}")
                    break

        time.sleep(1.5)  # delay between tickers

    return data


def fetch_data_batch(
    tickers: list[str],
    start: str,
    end: str,
    *,
    batch_size: int = 60,
    use_cache: bool = True,
) -> dict[str, pd.DataFrame]:
    """Fast bulk fetch via ``yf.download`` (many tickers per call).

    For a large universe with many DELISTED names, per-ticker fetching wastes minutes on
    retry/back-off for each empty response. Batch download pulls a whole chunk in one call;
    delisted names simply come back empty and are skipped — no per-name penalty. Non-empty
    frames are cached per ticker (same cache as ``fetch_data``).
    """
    all_tickers = list(dict.fromkeys(tickers + [config.BENCHMARK]))
    if use_cache:
        os.makedirs(CACHE_DIR, exist_ok=True)

    data: dict[str, pd.DataFrame] = {}
    to_fetch: list[str] = []
    for t in all_tickers:
        cache_path = os.path.join(CACHE_DIR, f"{t}.parquet")
        if use_cache and os.path.exists(cache_path):
            df = pd.read_parquet(cache_path)
            if len(df) >= config.MIN_DATA_DAYS:
                data[t] = df
                continue
        to_fetch.append(t)

    print(f"Batch-fetching {len(to_fetch)} tickers ({len(data)} cached) "
          f"{start} → {end} ...")

    def _store(ticker: str, raw: pd.DataFrame) -> None:
        if raw is None or raw.empty:
            return
        df = raw.rename(columns={"Open": "open", "High": "high", "Low": "low",
                                 "Close": "close", "Volume": "volume"})
        keep = [c for c in ("open", "high", "low", "close", "volume") if c in df.columns]
        if "close" not in keep:
            return
        df = df[keep].dropna()
        df = df.sort_index()
        df.index.name = "date"
        if len(df) < config.MIN_DATA_DAYS:
            return
        data[ticker] = df
        if use_cache:
            try:
                df.to_parquet(os.path.join(CACHE_DIR, f"{ticker}.parquet"))
            except Exception:  # noqa: BLE001
                pass

    for i in range(0, len(to_fetch), batch_size):
        chunk = to_fetch[i:i + batch_size]
        try:
            raw = yf.download(chunk, start=start, end=end, auto_adjust=True,
                              group_by="ticker", threads=True, progress=False)
        except Exception as e:  # noqa: BLE001
            print(f"  batch {i//batch_size} failed: {str(e)[:60]}")
            time.sleep(5)
            continue
        if raw is None or raw.empty:
            print(f"  batch {i//batch_size}: empty")
            continue
        if isinstance(raw.columns, pd.MultiIndex):
            present = {c[0] for c in raw.columns}
            for t in chunk:
                if t in present:
                    _store(t, raw[t])
        else:
            # Single surviving ticker -> flat columns.
            only = [t for t in chunk]
            _store(only[0], raw)
        got = sum(1 for t in chunk if t in data)
        print(f"  batch {i//batch_size+1}/{(len(to_fetch)+batch_size-1)//batch_size}: "
              f"{got}/{len(chunk)} have data")
        time.sleep(1.0)

    print(f"Batch fetch complete: {len(data)} of {len(all_tickers)} tickers have data.")
    return data


def get_last_trading_days(
    date_index: pd.DatetimeIndex,
    start: str,
    end: str,
) -> list[pd.Timestamp]:
    """Return the last trading day of each month within [start, end]."""
    mask = (date_index >= pd.Timestamp(start)) & (date_index <= pd.Timestamp(end))
    dates = date_index[mask]
    return list(dates.to_series().groupby(dates.to_period("M")).last())


def fetch_earnings_dates(ticker: str, use_cache: bool = True) -> list[pd.Timestamp]:
    """Best-effort historical earnings dates via yfinance (cached as parquet).

    NOTE: yfinance earnings history is NOT point-in-time — it can be sparse or restated.
    Missing data is returned as an empty list, which the factor layer treats as neutral
    (no earnings-drop mask). This caveat is surfaced in the backtest output.
    """
    cache_path = os.path.join(CACHE_DIR, f"{ticker}.earnings.parquet")
    if use_cache and os.path.exists(cache_path):
        try:
            s = pd.read_parquet(cache_path)
            return [pd.Timestamp(d) for d in pd.DatetimeIndex(s.index)]
        except Exception:
            pass
    try:
        ed = yf.Ticker(ticker).get_earnings_dates(limit=60)
        if ed is None or len(ed) == 0:
            return []
        idx = pd.DatetimeIndex(ed.index)
        idx = idx.tz_localize(None) if idx.tz is not None else idx
        if use_cache:
            os.makedirs(CACHE_DIR, exist_ok=True)
            pd.DataFrame(index=idx).to_parquet(cache_path)
        return [pd.Timestamp(d) for d in idx]
    except Exception:
        return []


def fetch_shares_outstanding(ticker: str) -> float | None:
    """Best-effort current shares outstanding (used for turnover). None if unavailable."""
    try:
        fi = yf.Ticker(ticker).fast_info
        for key in ("shares", "shares_outstanding"):
            val = getattr(fi, key, None) if not hasattr(fi, "get") else fi.get(key)
            if val:
                return float(val)
    except Exception:
        pass
    return None


def build_panels(
    data: dict[str, pd.DataFrame],
    benchmark: str | None = None,
    *,
    with_earnings: bool = False,
    with_shares: bool = False,
) -> dict:
    """Convert fetched OHLCV frames into alphadip_quant.Panel objects.

    Includes the benchmark close on each panel so the SPY-residual factor works, and
    optionally attaches earnings dates / shares outstanding for the conditioning factors.
    """
    from alphadip_quant import build_panel

    benchmark = benchmark or config.BENCHMARK
    spy_close = data[benchmark]["close"] if benchmark in data else None

    panels: dict = {}
    for ticker, df in data.items():
        if ticker == benchmark:
            continue
        earnings = fetch_earnings_dates(ticker) if with_earnings else None
        shares = fetch_shares_outstanding(ticker) if with_shares else None
        panels[ticker] = build_panel(
            ticker, df, spy_close=spy_close,
            earnings_dates=earnings, shares_out=shares,
        )
    return panels
