"""Point-in-time normalization helpers (numpy/pandas only).

z-scoring is how we de-correlate the oversold factors: each factor is standardized
against its OWN trailing distribution so a weighted sum doesn't double-count whichever
factor happens to have the larger raw scale.
"""
from __future__ import annotations

import numpy as np
import pandas as pd


def rolling_zscore(
    series: pd.Series,
    window: int = 252,
    cap: float = 3.0,
    min_periods: int | None = None,
) -> pd.Series:
    """Trailing rolling z-score, capped at +/- ``cap``.

    Point-in-time safe: the value at row t uses only rows [t-window+1, t] (pandas
    ``rolling`` is inclusive of the current row and never looks ahead). Rows with
    insufficient history or zero std return NaN.
    """
    if min_periods is None:
        min_periods = max(20, window // 4)

    roll = series.rolling(window=window, min_periods=min_periods)
    mean = roll.mean()
    std = roll.std(ddof=1)

    z = (series - mean) / std.replace(0.0, np.nan)
    if cap is not None:
        z = z.clip(lower=-cap, upper=cap)
    return z


def rolling_orthogonalize(
    target: pd.Series,
    factor: pd.Series,
    window: int = 252,
    min_periods: int | None = None,
) -> pd.Series:
    """Residual of ``target`` after removing its rolling linear dependence on ``factor``.

    For each row t we fit, on the trailing window only, target ~ a + b*factor via
    closed-form OLS (no scipy/statsmodels) and return the residual at t:
        resid_t = target_t - (a + b * factor_t)
    This strips the shared "oversold" component that makes range-position and RSI
    ~70% correlated, leaving the part of ``target`` that is genuinely independent.
    """
    if min_periods is None:
        min_periods = max(30, window // 4)

    t = target.to_numpy(dtype="float64")
    f = factor.to_numpy(dtype="float64")
    n = len(t)
    out = np.full(n, np.nan)

    for i in range(n):
        lo = max(0, i - window + 1)
        ys = t[lo : i + 1]
        xs = f[lo : i + 1]
        m = np.isfinite(ys) & np.isfinite(xs)
        if m.sum() < min_periods:
            continue
        y = ys[m]
        x = xs[m]
        xmean = x.mean()
        xvar = ((x - xmean) ** 2).sum()
        if xvar <= 0:
            # factor is constant on this window -> nothing to remove; residual = demeaned target
            out[i] = t[i] - y.mean()
            continue
        b = ((x - xmean) * (y - y.mean())).sum() / xvar
        a = y.mean() - b * xmean
        if np.isfinite(t[i]) and np.isfinite(f[i]):
            out[i] = t[i] - (a + b * f[i])

    return pd.Series(out, index=target.index)
