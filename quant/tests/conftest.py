import numpy as np
import pandas as pd
import pytest


@pytest.fixture
def synthetic_ohlcv():
    """Deterministic ~2.5y of daily OHLCV with trend + noise + a volatility burst."""
    n = 640
    rng = np.random.default_rng(42)
    base = pd.Timestamp("2021-01-04")
    idx = pd.bdate_range(base, periods=n)

    drift = np.linspace(0, 0.6, n)
    noise = rng.normal(0, 1, n).cumsum() * 0.02
    burst = np.where((np.arange(n) > 400) & (np.arange(n) < 460), rng.normal(0, 0.05, n), 0)
    close = 100.0 * np.exp(drift + noise + burst.cumsum() * 0.0)
    close = pd.Series(close, index=idx)

    daily_range = close * (0.01 + np.abs(rng.normal(0, 0.01, n)))
    high = close + daily_range * rng.uniform(0.2, 0.8, n)
    low = close - daily_range * rng.uniform(0.2, 0.8, n)
    open_ = low + (high - low) * rng.uniform(0, 1, n)
    volume = pd.Series(rng.integers(1_000_000, 5_000_000, n), index=idx, dtype="float64")

    return pd.DataFrame(
        {"Open": open_, "High": high, "Low": low, "Close": close,
         "Adj Close": close, "Volume": volume},
        index=idx,
    )
