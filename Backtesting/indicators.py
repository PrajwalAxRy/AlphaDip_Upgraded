"""
Alpha Score Backtesting Framework — Indicators
Pure-function technical indicator calculations.
"""

import numpy as np
import pandas as pd
from scipy.stats import linregress, percentileofscore

import config


# ════════════════════════════════════════════════════════════
# Moving Averages
# ════════════════════════════════════════════════════════════

def sma(series: pd.Series, period: int) -> pd.Series:
    return series.rolling(period).mean()


def ema(series: pd.Series, span: int) -> pd.Series:
    return series.ewm(span=span, adjust=False).mean()


# ════════════════════════════════════════════════════════════
# RSI
# ════════════════════════════════════════════════════════════

def rsi(close: pd.Series, period: int = None) -> pd.Series:
    period = period or config.RSI_PERIOD
    delta = close.diff()
    gain = delta.where(delta > 0, 0.0).rolling(period).mean()
    loss = (-delta.where(delta < 0, 0.0)).rolling(period).mean()
    rs = gain / loss
    return 100.0 - (100.0 / (1.0 + rs))


# ════════════════════════════════════════════════════════════
# MACD
# ════════════════════════════════════════════════════════════

def macd(close: pd.Series) -> tuple[pd.Series, pd.Series, pd.Series]:
    ema_fast = ema(close, config.MACD_FAST)
    ema_slow = ema(close, config.MACD_SLOW)
    macd_line = ema_fast - ema_slow
    signal_line = ema(macd_line, config.MACD_SIGNAL)
    histogram = macd_line - signal_line
    return macd_line, signal_line, histogram


# ════════════════════════════════════════════════════════════
# Drawdown
# ════════════════════════════════════════════════════════════

def rolling_drawdown(close: pd.Series, window: int = None) -> pd.Series:
    """1 - (close / rolling_max).  0 = at high, positive = below high."""
    window = window or config.DRAWDOWN_ROLLING
    rolling_high = close.rolling(window).max()
    return 1.0 - (close / rolling_high)


# ════════════════════════════════════════════════════════════
# MA200 Distance
# ════════════════════════════════════════════════════════════

def ma200_distance(close: pd.Series) -> pd.Series:
    """(MA200 - close) / MA200.  Positive when price is below MA200."""
    ma = sma(close, config.MA200_PERIOD)
    return (ma - close) / ma


# ════════════════════════════════════════════════════════════
# Percentile Rank (point-in-time safe)
# ════════════════════════════════════════════════════════════

def percentile_rank(series: pd.Series, value: float) -> float:
    """Return percentile of *value* within *series* as 0–1."""
    clean = series.dropna()
    if len(clean) == 0:
        return 0.0
    return percentileofscore(clean, value, kind="rank") / 100.0


# ════════════════════════════════════════════════════════════
# Linear Regression Slope
# ════════════════════════════════════════════════════════════

def slope(series: pd.Series, window: int) -> float:
    vals = series.iloc[-window:].dropna().values
    if len(vals) < window:
        return np.nan
    return linregress(range(len(vals)), vals).slope
