"""Factor library — pure functions on pandas Series/DataFrame, point-in-time safe.

Every function returns a full-history Series (value at t uses only data <= t) unless
documented otherwise, so the same code drives the live dashboard (last row) and the
backtest (every row).

Two groups:
  * Legacy components — reproduce today's dashboard score exactly (golden test).
  * Evidence-based factors — IBS, RSI(2), ATR-distance, volume gate, regime filters,
    plus conditioning inputs (PTH, turnover, SPY-residual, earnings mask).
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from .compat import pct_change

# ════════════════════════════════════════════════════════════════════════
# Shared primitives
# ════════════════════════════════════════════════════════════════════════


def sma(series: pd.Series, period: int) -> pd.Series:
    return series.rolling(period).mean()


def rsi_sma(close: pd.Series, period: int = 14) -> pd.Series:
    """RSI using simple rolling means of gains/losses.

    This matches the LEGACY dashboard implementation exactly (it used
    ``rolling(period).mean()``, not Wilder smoothing). Used by the legacy golden score.
    """
    delta = close.diff()
    gain = delta.clip(lower=0).rolling(period).mean()
    loss = (-delta.clip(upper=0)).rolling(period).mean()
    rs = gain / loss
    return 100.0 - (100.0 / (1.0 + rs))


def rsi_wilder(close: pd.Series, period: int = 14) -> pd.Series:
    """RSI with Wilder's exponential smoothing (the textbook definition)."""
    delta = close.diff()
    gain = delta.clip(lower=0)
    loss = -delta.clip(upper=0)
    avg_gain = gain.ewm(alpha=1.0 / period, adjust=False, min_periods=period).mean()
    avg_loss = loss.ewm(alpha=1.0 / period, adjust=False, min_periods=period).mean()
    rs = avg_gain / avg_loss
    return 100.0 - (100.0 / (1.0 + rs))


def rsi2(close: pd.Series) -> pd.Series:
    """Connors-style very-short RSI(2). Deeper oversold (toward 0) = stronger signal."""
    return rsi_wilder(close, period=2)


def atr(high: pd.Series, low: pd.Series, close: pd.Series, period: int = 14) -> pd.Series:
    """Average True Range (Wilder). Volatility unit for normalizing dip depth."""
    prev_close = close.shift(1)
    tr = pd.concat(
        [(high - low), (high - prev_close).abs(), (low - prev_close).abs()],
        axis=1,
    ).max(axis=1)
    return tr.ewm(alpha=1.0 / period, adjust=False, min_periods=period).mean()


# ════════════════════════════════════════════════════════════════════════
# Legacy score components (reproduce today's dashboard exactly)
# ════════════════════════════════════════════════════════════════════════


def legacy_range_score(high: pd.Series, low: pd.Series, close: pd.Series, period: int = 21) -> pd.Series:
    """100 - position-in-trailing-band (%). Low in range -> high score."""
    month_high = high.rolling(period).max()
    month_low = low.rolling(period).min()
    span = month_high - month_low
    range_pct = (close - month_low) / span.replace(0.0, np.nan) * 100.0
    return (100.0 - range_pct).clip(lower=0.0)


def legacy_rsi_score(close: pd.Series, period: int = 14) -> pd.Series:
    """(70 - RSI) * 2 clamped to [0,100]. Non-finite RSI -> treated as 50 (neutral)."""
    rsi = rsi_sma(close, period).replace([np.inf, -np.inf], np.nan).fillna(50.0)
    return ((70.0 - rsi) * 2.0).clip(lower=0.0, upper=100.0)


def legacy_trend_score(close: pd.Series, fast: int = 20, slow: int = 50) -> pd.Series:
    """Binary 65/35 on SMA(fast) > SMA(slow)."""
    up = sma(close, fast) > sma(close, slow)
    return up.map({True: 65.0, False: 35.0}).astype("float64")


def legacy_volume_score(close: pd.Series, volume: pd.Series, period: int = 21) -> pd.Series:
    """vol_ratio*50 capped at 100 on a down day; flat 50 otherwise."""
    vol_avg = volume.rolling(period).mean()
    vol_ratio = volume / vol_avg
    price_fell = close < close.shift(1)
    scored = (vol_ratio * 50.0).clip(upper=100.0)
    return scored.where(price_fell, 50.0)


# ════════════════════════════════════════════════════════════════════════
# Evidence-based factors
# ════════════════════════════════════════════════════════════════════════


def ibs(high: pd.Series, low: pd.Series, close: pd.Series) -> pd.Series:
    """Internal Bar Strength = (Close - Low) / (High - Low), in [0,1].

    Low IBS (<0.2) = close near the day's low = bullish next-day mean reversion.
    """
    span = (high - low).replace(0.0, np.nan)
    return ((close - low) / span).clip(lower=0.0, upper=1.0)


def atr_distance(close: pd.Series, ma_period: int = 50, atr_period: int = 14,
                 high: pd.Series | None = None, low: pd.Series | None = None) -> pd.Series:
    """Distance below a moving average measured in ATR units: (MA - close) / ATR.

    Positive = price is below its MA (a dip); magnitude is volatility-normalized so
    a 3% drop in a calm name and a 3% drop in a wild name are comparable. If high/low
    are not supplied, ATR falls back to an absolute-return proxy on close.
    """
    ma = sma(close, ma_period)
    if high is not None and low is not None:
        a = atr(high, low, close, atr_period)
    else:
        a = close.diff().abs().ewm(alpha=1.0 / atr_period, adjust=False,
                                   min_periods=atr_period).mean()
    return (ma - close) / a.replace(0.0, np.nan)


def volume_gate(close: pd.Series, volume: pd.Series, period: int = 21,
                max_boost: float = 0.5, ref_ratio: float = 2.0) -> pd.Series:
    """Multiplier in [1, 1+max_boost]; >1 ONLY on high-volume down days (capitulation).

    Research: the mean-reversion edge concentrates on high-volume days. On up days or
    normal-volume days the gate is neutral (1.0), so it amplifies rather than dilutes.
    """
    vol_avg = volume.rolling(period).mean()
    vol_ratio = (volume / vol_avg).clip(lower=0.0)
    price_fell = close < close.shift(1)
    excess = ((vol_ratio - 1.0) / (ref_ratio - 1.0)).clip(lower=0.0, upper=1.0)
    boost = 1.0 + max_boost * excess
    return boost.where(price_fell, 1.0)


def trend_filter_200(close: pd.Series, period: int = 200) -> pd.Series:
    """Boolean Series: True when close >= SMA(period). Connors regime gate."""
    return close >= sma(close, period)


def vol_regime_scaler(close: pd.Series, window: int = 20, lookback: int = 252,
                      floor: float = 0.5) -> pd.Series:
    """Scaler in [floor, 1]: dip-buying is rewarded more in higher-volatility regimes.

    Realized vol is ranked against its own trailing distribution; low-vol (calm)
    regimes are scaled toward ``floor``, high-vol regimes toward 1.0.
    """
    daily = pct_change(close)
    rv = daily.rolling(window).std()
    rank = rv.rolling(lookback, min_periods=window).apply(
        lambda a: (a[-1] >= a).mean() if np.isfinite(a[-1]) else np.nan, raw=True
    )
    return floor + (1.0 - floor) * rank


def price_to_52w_high(close: pd.Series, window: int = 252) -> pd.Series:
    """close / trailing 52-week high, in (0,1]. Low PTH = far below highs."""
    hi = close.rolling(window, min_periods=20).max()
    return close / hi.replace(0.0, np.nan)


def turnover(volume: pd.Series, shares_out: float | pd.Series | None) -> pd.Series:
    """Share turnover = volume / shares outstanding. Neutral (NaN) if shares unknown."""
    if shares_out is None:
        return pd.Series(np.nan, index=volume.index)
    return volume / shares_out


def residual_vs_spy(close: pd.Series, spy_close: pd.Series | None,
                    window: int = 20) -> pd.Series:
    """Stock's recent return minus its beta-adjusted SPY return (idiosyncratic move).

    A drop that is purely market-driven is less of a mean-reversion opportunity than an
    idiosyncratic, stock-specific drop. Negative values = stock fell more than market
    explains. Neutral (NaN) if SPY unavailable.
    """
    if spy_close is None:
        return pd.Series(np.nan, index=close.index)
    r = pct_change(close)
    rm = pct_change(spy_close.reindex(close.index).ffill())
    cov = r.rolling(window).cov(rm)
    var = rm.rolling(window).var()
    beta = cov / var.replace(0.0, np.nan)
    stock_ret = close / close.shift(window) - 1.0
    mkt_ret = spy_close.reindex(close.index).ffill()
    mkt_ret = mkt_ret / mkt_ret.shift(window) - 1.0
    return stock_ret - beta * mkt_ret


def earnings_drop_mask(close: pd.Series, earnings_dates: list[pd.Timestamp] | None,
                       window: int = 3, drop_thresh: float = -0.05) -> pd.Series:
    """Boolean Series: True where a recent drop is earnings-driven (a falling knife).

    Earnings-driven drops tend to DRIFT (PEAD), not revert, so we exclude them. For
    each row we check whether an earnings date fell within the last ``window`` trading
    days AND the cumulative return over that window is below ``drop_thresh``. Empty
    earnings list -> all False (neutral).
    """
    mask = pd.Series(False, index=close.index)
    if not earnings_dates:
        return mask
    ret_w = close / close.shift(window) - 1.0
    ed = pd.DatetimeIndex(earnings_dates)
    for i, ts in enumerate(close.index):
        lo = close.index[max(0, i - window)]
        had_earnings = ((ed > lo) & (ed <= ts)).any()
        if had_earnings and pd.notna(ret_w.iloc[i]) and ret_w.iloc[i] <= drop_thresh:
            mask.iloc[i] = True
    return mask


# ════════════════════════════════════════════════════════════════════════
# Additional oversold factors (experiment-base extensions)
# ════════════════════════════════════════════════════════════════════════


def bollinger_pctb(close: pd.Series, period: int = 20, num_std: float = 2.0) -> pd.Series:
    """Bollinger %B: (close - lower_band) / (upper_band - lower_band).

    %B = 0 means at the lower band (max oversold), 1 means at the upper band, 0.5
    is the middle. Returned NEGATED so the convention matches other oversold factors
    where HIGHER = more oversold (bullish for mean reversion). NaN-fill to 0.0
    (treated as neutral by composition logic).
    """
    ma = close.rolling(period, min_periods=period // 2).mean()
    sd = close.rolling(period, min_periods=period // 2).std(ddof=0)
    upper = ma + num_std * sd
    lower = ma - num_std * sd
    width = (upper - lower).replace(0.0, np.nan)
    pctb = (close - lower) / width
    return (-pctb).fillna(0.0)


def stochastic_k(high: pd.Series, low: pd.Series, close: pd.Series,
                 period: int = 14, smooth: int = 3) -> pd.Series:
    """Stochastic %K (smoothed). Returns 0–100 range where LOW = oversold.

    Returned NEGATED so higher = more oversold, matching the other oversold factors
    used in the improved composition.
    """
    ll = low.rolling(period, min_periods=period // 2).min()
    hh = high.rolling(period, min_periods=period // 2).max()
    rng = (hh - ll).replace(0.0, np.nan)
    k_raw = 100.0 * (close - ll) / rng
    k = k_raw.rolling(smooth, min_periods=1).mean()
    return (-k).fillna(0.0)


# ════════════════════════════════════════════════════════════════════════
# Momentum factors (used by score_momentum)
#
# Inverted convention vs. the oversold factors above: here HIGHER = stronger
# uptrend / more momentum / more bullish for trend-following.
# ════════════════════════════════════════════════════════════════════════


def mom_12_1(close: pd.Series) -> pd.Series:
    """12-month return excluding the most recent month (classic 12-1 momentum).

    Standard academic definition: return from 12 months ago to 1 month ago. We measure
    price at t-21 vs. price at t-252, intentionally EXCLUDING the most recent 21 trading
    days (~1 month) because the recent stretch carries short-term mean-reversion noise.
    """
    return close.shift(21) / close.shift(252) - 1.0


def dist_from_52w_high(close: pd.Series, window: int = 252) -> pd.Series:
    """Proportional distance below the 52-week high, in [-1, 0].

    0 = at the high; -0.30 = 30% below. Less-negative = stronger position.
    """
    hi = close.rolling(window, min_periods=20).max()
    return close / hi.replace(0.0, np.nan) - 1.0


def dist_from_50dma(close: pd.Series, period: int = 50) -> pd.Series:
    """Proportional distance from the 50-day MA. Positive = above; negative = below."""
    ma = sma(close, period)
    return close / ma.replace(0.0, np.nan) - 1.0


def rsi_health_band(close: pd.Series, period: int = 14) -> pd.Series:
    """1.0 if RSI is in the [50, 75] health band (trending but not yet stretched), else 0.0.

    Uses Wilder RSI (textbook) — distinct from the legacy rsi_sma used by mean reversion.
    """
    r = rsi_wilder(close, period)
    in_band = (r >= 50.0) & (r <= 75.0)
    return in_band.astype("float64")


def golden_cross(close: pd.Series, fast: int = 50, slow: int = 200) -> pd.Series:
    """1.0 if SMA(fast) > SMA(slow) AND SMA(fast) is rising vs. yesterday; else 0.0."""
    fast_ma = sma(close, fast)
    slow_ma = sma(close, slow)
    rising = fast_ma > fast_ma.shift(1)
    return ((fast_ma > slow_ma) & rising).astype("float64")


def days_above_50dma(close: pd.Series, period: int = 50) -> pd.Series:
    """Consecutive trading days price has stayed above its 50-day MA."""
    ma = sma(close, period)
    above = (close > ma).astype("int64")
    # Reset counter on every day the streak breaks.
    streak = above * (above.groupby((above != above.shift()).cumsum()).cumcount() + 1)
    return streak.astype("float64")


def cci(high: pd.Series, low: pd.Series, close: pd.Series, period: int = 20) -> pd.Series:
    """Commodity Channel Index. Negative values = oversold; CCI < -100 is the
    classic "deeply oversold" zone. Used by Group G3 as a hard entry gate."""
    tp = (high + low + close) / 3.0
    ma = tp.rolling(period, min_periods=period // 2).mean()
    md = tp.rolling(period, min_periods=period // 2).apply(
        lambda x: float(np.mean(np.abs(x - x.mean()))), raw=False
    )
    return ((tp - ma) / (0.015 * md.replace(0.0, np.nan))).fillna(0.0)


# ════════════════════════════════════════════════════════════════════════
# Improved momentum factors (Phase 1 — risk-adjusted / cross-sectional core)
#
# These feed the "improved" MomentumConfig profile in momentum.py. They keep the
# point-in-time contract (value at t uses only data <= t); the cross-sectional
# z-scoring across the universe happens in momentum.py, not here.
# ════════════════════════════════════════════════════════════════════════


def realized_vol(close: pd.Series, window: int = 252, annualize: bool = True) -> pd.Series:
    """Trailing realized volatility of daily returns (annualized by default)."""
    daily = pct_change(close)
    sd = daily.rolling(window, min_periods=max(20, window // 4)).std(ddof=1)
    return sd * np.sqrt(252.0) if annualize else sd


def vol_adjusted_return(close: pd.Series, lookback: int = 252, skip: int = 21,
                        vol_window: int = 252) -> pd.Series:
    """Risk-adjusted momentum: (return from t-lookback to t-skip) / realized vol.

    The numerator is the classic 12-1 style return (skip the most recent ``skip`` days
    to drop short-term reversal noise); the denominator is trailing annualized vol over
    ``vol_window``, so a calm 30% mover ranks above a wild 30% mover. S&P's momentum
    indices volatility-adjust momentum the same way. NaN where history is insufficient
    or vol is zero.
    """
    raw = close.shift(skip) / close.shift(lookback) - 1.0
    vol = realized_vol(close, vol_window, annualize=True)
    return raw / vol.replace(0.0, np.nan)


def relative_strength(close: pd.Series, bench_close: pd.Series | None,
                      window: int = 126) -> pd.Series:
    """Stock return minus benchmark return over ``window`` (excess price strength).

    The benchmark is SPY today and a sector ETF once sector mapping exists. Positive =
    the stock is outrunning its benchmark. Neutral (NaN) if no benchmark supplied.
    """
    if bench_close is None:
        return pd.Series(np.nan, index=close.index)
    b = bench_close.reindex(close.index).ffill()
    stock_ret = close / close.shift(window) - 1.0
    bench_ret = b / b.shift(window) - 1.0
    return stock_ret - bench_ret


def ma_distance_atr(close: pd.Series, ma_period: int = 20, atr_period: int = 20,
                    high: pd.Series | None = None, low: pd.Series | None = None) -> pd.Series:
    """Signed distance ABOVE a moving average in ATR units: (close - MA) / ATR.

    Positive = stretched above the MA (overextended up); negative = below. The mirror
    image of ``atr_distance`` (which measures dip depth below the MA). Volatility-
    normalized so extension is comparable across calm and wild names.
    """
    ma = sma(close, ma_period)
    if high is not None and low is not None:
        a = atr(high, low, close, atr_period)
    else:
        a = close.diff().abs().ewm(alpha=1.0 / atr_period, adjust=False,
                                   min_periods=atr_period).mean()
    return (close - ma) / a.replace(0.0, np.nan)


def n_day_return(close: pd.Series, n: int = 21) -> pd.Series:
    """Simple trailing n-day return: close / close.shift(n) - 1."""
    return close / close.shift(n) - 1.0


def trailing_percentile(series: pd.Series, window: int = 252,
                        min_periods: int | None = None) -> pd.Series:
    """Own-history percentile rank of the current value within its trailing window, in [0,1].

    1.0 = the current value is the highest in the window; 0.0 = the lowest. Point-in-time
    safe (rolling is inclusive of t and never looks ahead). Used to put each overextension
    input on a common 0–1 scale before the weighted blend.
    """
    if min_periods is None:
        min_periods = max(20, window // 4)
    return series.rolling(window, min_periods=min_periods).apply(
        lambda a: float((a[-1] >= a).mean()) if np.isfinite(a[-1]) else np.nan, raw=True
    )
