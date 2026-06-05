"""pandas 2.x / 3.x compatibility shims, isolated in one place.

The package must run under both backend/.venv (pandas 2.3.1, Py 3.12) and the root
.venv (pandas 3.0.2, Py 3.14). Behavioral differences between the two majors are
absorbed here so the rest of the code can stay version-agnostic.
"""
from __future__ import annotations

import pandas as pd

PANDAS_MAJOR = int(pd.__version__.split(".")[0])


def pct_change(series: pd.Series, periods: int = 1) -> pd.Series:
    """pct_change with explicit fill_policy.

    pandas 3.x removed the implicit ``fill_method='pad'`` default and warns/errs
    when it is left unset. We always want "no filling" (NaN propagates), so pass
    ``fill_method=None`` explicitly on both majors.
    """
    return series.pct_change(periods=periods, fill_method=None)


def safe_std(series: pd.Series, ddof: int = 1) -> float:
    """Sample std as a float, NaN-safe (returns nan for <2 valid points)."""
    clean = series.dropna()
    if len(clean) < 2:
        return float("nan")
    return float(clean.std(ddof=ddof))
