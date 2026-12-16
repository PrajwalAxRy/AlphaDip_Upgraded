"""Deferred valuation features (improved-thesis Phase 7) — APPROXIMATE, LOW CONFIDENCE.

The thesis is emphatic that yfinance does NOT expose a point-in-time fundamentals archive,
so own-history valuation percentiles can only be RECONSTRUCTED quarterly:
    quarter-end price ÷ trailing-4-quarter EPS  (positive denominators only)
and require enough quarters (>=12) to mean anything. Likewise "buyback yield" is really a
SHARE-COUNT-CHANGE proxy (it also reflects dilution / SBC / issuance / M&A), not a clean
capital-return measure. Both are surfaced with an explicit ``confidence`` and are OFF by
default in the live blend — they exist so they can be enabled and validated, not trusted
blindly.

Math is separated from yfinance I/O so it is unit-testable offline.
"""
from __future__ import annotations

import math
from dataclasses import dataclass

import pandas as pd

_MIN_QUARTERS = 12  # below this, the percentile is too sparse to use


@dataclass
class ValuationHistory:
    pe_percentile: float | None     # 0-1, current PE vs own history (low = cheap vs history)
    pb_percentile: float | None
    n_quarters: int
    share_count_yield: float | None  # >0 = net buybacks (share count shrank YoY) — PROXY
    confidence: float                # 0-1, low when sparse / reconstructed
    note: str


# ── Pure math ────────────────────────────────────────────────────────────────────────


def trailing_4q(values: list[float]) -> list[float | None]:
    """Rolling sum of the trailing 4 quarters (None until 4 are available)."""
    out: list[float | None] = []
    for i in range(len(values)):
        if i < 3:
            out.append(None)
        else:
            window = values[i - 3:i + 1]
            out.append(sum(window) if all(v is not None for v in window) else None)
    return out


def reconstruct_ratio_series(quarter_ends: list[pd.Timestamp],
                             denom_ttm: list[float | None],
                             prices: pd.Series) -> pd.Series:
    """Quarterly valuation-ratio series: price_at_quarter_end / positive trailing denom.

    ``denom_ttm`` is trailing-4Q EPS (for P/E) or book-value-per-share (for P/B). Quarters
    with a non-positive denominator or no price are dropped.
    """
    if prices is None or prices.empty:
        return pd.Series(dtype="float64")
    px = prices.sort_index()
    rows: dict[pd.Timestamp, float] = {}
    for qe, d in zip(quarter_ends, denom_ttm):
        if d is None or d <= 0:
            continue
        sl = px.loc[px.index <= qe]
        if sl.empty:
            continue
        price = float(sl.iloc[-1])
        if price > 0:
            rows[pd.Timestamp(qe)] = price / d
    return pd.Series(rows).sort_index()


def percentile_of_latest(series: pd.Series) -> tuple[float | None, int]:
    """Percentile rank (0-1) of the latest value within the series. (value, n_points)."""
    s = series.dropna()
    n = len(s)
    if n < 2:
        return None, n
    latest = float(s.iloc[-1])
    pct = float((s <= latest).mean())
    return pct, n


def share_count_yield_from_series(shares: pd.Series, lookback_days: int = 365) -> float | None:
    """Approx net buyback yield = (shares_then - shares_now) / shares_then over ~1 year.

    Positive = share count shrank (net buybacks). PROXY only — also captures dilution/SBC.
    """
    if shares is None or shares.empty:
        return None
    s = shares.dropna().sort_index()
    if len(s) < 2:
        return None
    now = float(s.iloc[-1])
    cutoff = s.index[-1] - pd.Timedelta(days=lookback_days)
    past_slice = s.loc[s.index <= cutoff]
    then = float(past_slice.iloc[-1]) if not past_slice.empty else float(s.iloc[0])
    if then <= 0:
        return None
    return (then - now) / then


def _confidence(n_quarters: int, has_shares: bool) -> float:
    if n_quarters <= 0 and not has_shares:
        return 0.0
    # Reconstructed quarterly data is inherently low confidence; cap at ~0.6 even when full.
    q = min(1.0, n_quarters / 20.0)
    return round(0.6 * q + (0.1 if has_shares else 0.0), 3)


# ── I/O wrapper (best-effort) ──────────────────────────────────────────────────────────


def _eps_quarterly(tkr) -> tuple[list[pd.Timestamp], list[float | None]]:
    try:
        df = tkr.quarterly_income_stmt
        if df is None or df.empty:
            return [], []
        idx_lower = {str(i).lower(): i for i in df.index}
        row_key = None
        for name in ("diluted eps", "basic eps"):
            if name in idx_lower:
                row_key = idx_lower[name]
                break
        if row_key is None:
            return [], []
        ser = df.loc[row_key]
        # Columns are period dates, most recent first -> sort ascending.
        pairs = sorted(((pd.Timestamp(c), float(v)) for c, v in ser.items()
                        if v == v), key=lambda x: x[0])
        ends = [p[0] for p in pairs]
        eps_ttm = trailing_4q([p[1] for p in pairs])
        return ends, eps_ttm
    except Exception:  # noqa: BLE001
        return [], []


def fetch_valuation_history(symbol: str, prices: pd.Series | None) -> ValuationHistory:
    """Best-effort reconstructed own-history valuation percentiles + share-count yield."""
    import yfinance as yf

    pe_pct = pb_pct = None
    n_q = 0
    sc_yield = None
    try:
        tkr = yf.Ticker(symbol)
        ends, eps_ttm = _eps_quarterly(tkr)
        if ends and prices is not None:
            pe_series = reconstruct_ratio_series(ends, eps_ttm, prices)
            pe_pct, n_q = percentile_of_latest(pe_series)
        try:
            shares = tkr.get_shares_full(start=None, end=None)
            if isinstance(shares, pd.Series):
                sc_yield = share_count_yield_from_series(shares)
        except Exception:  # noqa: BLE001
            pass
    except Exception:  # noqa: BLE001
        pass

    conf = _confidence(n_q, sc_yield is not None)
    note = ("Reconstructed quarterly approximation (NOT point-in-time clean); "
            f"{n_q} quarters." if n_q else "Insufficient quarterly data.")
    if n_q and n_q < _MIN_QUARTERS:
        note += " Below minimum quarters — treat as indicative only."
    return ValuationHistory(pe_percentile=pe_pct, pb_percentile=pb_pct, n_quarters=n_q,
                            share_count_yield=sc_yield, confidence=conf, note=note)
