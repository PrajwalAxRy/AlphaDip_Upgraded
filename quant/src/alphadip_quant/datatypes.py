"""Canonical data contract shared by the live backend and the backtester.

A ``Panel`` is the single-symbol input both consumers must produce, so the factor
code never sees a backend-vs-backtest difference. The backend hands us a TitleCase
yfinance frame (Open/High/Low/Close/Adj Close/Volume); the backtester hands us an
already-lowercased frame. ``build_panel`` normalizes either into the same shape.
"""
from __future__ import annotations

from dataclasses import dataclass, field

import pandas as pd

@dataclass
class MomentumScore:
    """Output of score_momentum() — distinct from the mean-reversion BUY/DCA/WAIT shape.

    score: 0-100 composite, after penalties/bonuses.
    stage: human-readable label (Strong Rally / Trending / Pullback in Uptrend /
           Neutral / Stretched / Late / No Trend).
    components: per-factor raw values + applied penalties/bonuses for inspection.
    latest_50dma, latest_200dma: surfaced so the sell-signal layer can do a live
           death-cross check without re-fetching/computing.
    """
    symbol: str
    score: int
    stage: str
    components: dict
    latest_50dma: float | None
    latest_200dma: float | None
    last_close: float | None
    as_of: pd.Timestamp | None
    # Improved-profile fields (None under the legacy profile / older caches).
    core_rank: float | None = None       # 0-100 percentile of the price-only core composite
    overextension: float | None = None   # 0-100, higher = more stretched above its MAs
    overext_band: str | None = None      # "normal" | "reduced" | "wait"
    eligible: bool | None = None         # passed the trend gate (close>200dma & 50>200)


_REQUIRED = ("open", "high", "low", "close", "volume")

# Maps the many column spellings we see in the wild -> canonical lowercase names.
_RENAME = {
    "open": "open", "Open": "open",
    "high": "high", "High": "high",
    "low": "low", "Low": "low",
    "close": "close", "Close": "close",
    "adj close": "adj_close", "Adj Close": "adj_close", "adj_close": "adj_close",
    "volume": "volume", "Volume": "volume",
}


@dataclass
class Panel:
    """Validated, point-in-time-ordered OHLCV for one symbol plus optional sidecars.

    ``df`` columns: open, high, low, close, adj_close, volume (lowercase, sorted,
    tz-naive DatetimeIndex). ``spy_close`` is the benchmark close aligned to df.index.
    ``earnings_dates`` and ``shares_out`` are optional; missing -> treated as neutral
    by the factor layer.
    """

    symbol: str
    df: pd.DataFrame
    spy_close: pd.Series | None = None
    earnings_dates: list[pd.Timestamp] = field(default_factory=list)
    shares_out: float | pd.Series | None = None

    @property
    def close(self) -> pd.Series:
        return self.df["close"]

    def __len__(self) -> int:
        return len(self.df)


def _normalize_index(df: pd.DataFrame) -> pd.DataFrame:
    idx = pd.DatetimeIndex(df.index)
    if idx.tz is not None:
        idx = idx.tz_localize(None)
    out = df.copy()
    out.index = idx
    out = out[~out.index.duplicated(keep="last")].sort_index()
    out.index.name = "date"
    return out


def normalize_ohlcv(df: pd.DataFrame) -> pd.DataFrame:
    """Rename/flatten an arbitrary OHLCV frame into the canonical lowercase contract."""
    work = df.copy()

    # Flatten a MultiIndex (single-ticker yfinance download) down to the field level.
    if isinstance(work.columns, pd.MultiIndex):
        work.columns = work.columns.get_level_values(0)

    work = work.rename(columns=_RENAME)
    work = work.loc[:, ~work.columns.duplicated(keep="first")]

    missing = [c for c in _REQUIRED if c not in work.columns]
    if missing:
        raise ValueError(f"OHLCV frame missing required columns: {missing}")

    if "adj_close" not in work.columns:
        work["adj_close"] = work["close"]

    keep = ["open", "high", "low", "close", "adj_close", "volume"]
    work = _normalize_index(work[keep])
    return work.dropna(subset=["close"])


def build_panel(
    symbol: str,
    ohlcv: pd.DataFrame,
    *,
    spy_close: pd.Series | None = None,
    earnings_dates: list[pd.Timestamp] | None = None,
    shares_out: float | pd.Series | None = None,
) -> Panel:
    """Construct a validated Panel from a raw OHLCV frame + optional sidecars."""
    df = normalize_ohlcv(ohlcv)

    aligned_spy = None
    if spy_close is not None and len(spy_close) > 0:
        s = spy_close.copy()
        s.index = pd.DatetimeIndex(s.index).tz_localize(None) if pd.DatetimeIndex(s.index).tz is not None else pd.DatetimeIndex(s.index)
        aligned_spy = s.reindex(df.index).ffill()

    ed: list[pd.Timestamp] = []
    if earnings_dates:
        ed = sorted(pd.Timestamp(d).tz_localize(None) if pd.Timestamp(d).tz is not None else pd.Timestamp(d) for d in earnings_dates)

    return Panel(
        symbol=symbol,
        df=df,
        spy_close=aligned_spy,
        earnings_dates=ed,
        shares_out=shares_out,
    )
