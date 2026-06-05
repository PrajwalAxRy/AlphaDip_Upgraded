"""Backtest metrics — moved into the shared alphadip_quant package.

The implementation now lives in ``alphadip_quant.backtest_metrics`` (single source of truth).
This module re-exports it for the existing flat-import CLI (main.py / api.py).
"""
from __future__ import annotations

from alphadip_quant.backtest_metrics import (  # noqa: F401
    TRADE_COUNT_FLOOR,
    compute_bh_metrics,
    compute_metrics,
    spy_buy_and_hold,
    xirr,
)

__all__ = [
    "TRADE_COUNT_FLOOR",
    "compute_bh_metrics",
    "compute_metrics",
    "spy_buy_and_hold",
    "xirr",
]
