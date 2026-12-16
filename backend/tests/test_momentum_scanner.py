"""End-to-end two-pass scanner test — network monkeypatched, so it runs offline."""
from __future__ import annotations

import os
import sys

import numpy as np
import pandas as pd

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from app.services import momentum_scanner as MS
from app.services.fundamentals import Fundamentals, QUALITY_UNKNOWN
from app.services.revisions import Revisions


def _ohlcv(drift, seed, n=600):
    rng = np.random.default_rng(seed)
    idx = pd.bdate_range("2022-06-01", periods=n)
    noise = rng.normal(0, 0.01, n).cumsum()
    close = pd.Series(100.0 * np.exp(drift * np.arange(n) + noise), index=idx)
    return pd.DataFrame({
        "Open": close.shift(1).fillna(close), "High": close * 1.012, "Low": close * 0.988,
        "Close": close, "Adj Close": close,
        "Volume": pd.Series(rng.integers(1e6, 5e6, n), index=idx, dtype="float64"),
    }, index=idx)


def _setup(monkeypatch):
    prices = {
        "WIN": _ohlcv(0.0020, 1), "MID": _ohlcv(0.0010, 2),
        "LAG": _ohlcv(0.0003, 3), "DN": _ohlcv(-0.0010, 4),
        "XLK": _ohlcv(0.0008, 5), "SPY": _ohlcv(0.0007, 6),
    }
    monkeypatch.setattr(MS, "_cached_history", lambda sym: prices.get(sym, pd.DataFrame()))
    monkeypatch.setattr(MS, "_etf_close", lambda etf: prices["XLK"]["Adj Close"].rename(etf))
    monkeypatch.setattr(MS, "fetch_spy_close", lambda period="2y": prices["SPY"]["Adj Close"].rename("SPY"))
    monkeypatch.setattr(MS, "get_sector", lambda s: "Technology")
    monkeypatch.setattr(MS, "get_sector_etf", lambda s: "XLK")

    def fake_fund(sym):
        bump = {"WIN": 0.30, "MID": 0.12, "LAG": -0.02, "DN": -0.05}.get(sym, 0.0)
        return Fundamentals(trailing_pe=25.0, revenue_growth_yoy=bump, quality=QUALITY_UNKNOWN,
                            quality_reason="", forward_pe=22.0, price_to_book=4.0,
                            price_to_sales=6.0, fcf_yield=0.04, dividend_yield=0.01,
                            operating_margin=0.25 + bump, roe=0.20 + bump, fcf_margin=0.18,
                            bs_safety=0.4, sector="Technology", is_financial=False,
                            data_fields_present=10)

    def fake_rev(sym):
        bump = {"WIN": 0.8, "MID": 0.1, "LAG": -0.3, "DN": -0.6}.get(sym, 0.0)
        return Revisions(eps_trend_delta=bump, net_revisions=bump, revenue_est_growth=bump,
                         avg_surprise=bump * 5, num_analysts=20, reason="ok")

    monkeypatch.setattr(MS, "fetch_fundamentals", fake_fund)
    monkeypatch.setattr(MS, "fetch_revisions", fake_rev)
    return ["WIN", "MID", "LAG", "DN"]


def test_two_pass_scan_writes_full_cache(monkeypatch, tmp_path):
    universe = _setup(monkeypatch)
    cache = tmp_path / "momentum_scores_cache.parquet"
    result = MS.run_scan(universe=universe, cache_path=cache)

    assert result.succeeded >= 1
    df = pd.read_parquet(cache)
    # All the new columns are present.
    for col in ("symbol", "score", "stage", "core_rank", "overextension", "overext_band",
                "eligible", "sector", "quality", "quality_score", "valuation_room",
                "revision_score", "price_confidence", "fundamental_confidence",
                "analyst_confidence", "confidence", "suggested_weight", "suggested_dollars"):
        assert col in df.columns, col
    # Scores are a 0-100 percentile.
    assert df["score"].between(0, 100).all()
    # WIN (strongest trend + best fundamentals/revisions) should outrank DN.
    by = df.set_index("symbol")["score"]
    if "WIN" in by and "DN" in by:
        assert by["WIN"] >= by["DN"]


def test_legacy_profile_scan(monkeypatch, tmp_path):
    universe = _setup(monkeypatch)
    cache = tmp_path / "legacy_cache.parquet"
    result = MS.run_scan(universe=universe, cache_path=cache,
                         config=MS.MomentumConfig.legacy())
    assert result.succeeded >= 1
    df = pd.read_parquet(cache)
    assert df["score"].between(0, 100).all()
