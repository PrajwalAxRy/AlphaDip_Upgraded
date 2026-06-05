"""Standalone confidence-score CLI — thin wrapper over the shared alphadip_quant engine.

The scoring logic lives in the installable ``alphadip_quant`` package (single source of
truth shared with the backend dashboard and the backtester). Install it first:

    pip install -e ./quant

Then run:  python confidence_score.py [TICKER]
"""
from __future__ import annotations

import sys

import yfinance as yf

from alphadip_quant import ScoreConfig, build_panel, compute_confidence_latest


def get_confidence_score(ticker: str, cfg: ScoreConfig | None = None) -> dict:
    cfg = cfg or ScoreConfig.legacy()
    df = yf.download(ticker, period="3mo", interval="1d", auto_adjust=True, progress=False)
    if df.empty:
        raise ValueError(f"No data returned for {ticker}")

    panel = build_panel(ticker, df)
    score, label, components = compute_confidence_latest(panel, cfg)

    print(f"\n--- {ticker} Confidence Score ({cfg.profile}) ---")
    print(f"Composite Score : {score} / 100")
    print(f"Decision        : {label}")
    if components:
        print("Components      :")
        for key, value in components.items():
            print(f"  {key:14}: {value}")
    print()

    return {"ticker": ticker, "score": score, "label": label, "components": components}


if __name__ == "__main__":
    symbol = sys.argv[1] if len(sys.argv) > 1 else "NVDA"
    get_confidence_score(symbol)
