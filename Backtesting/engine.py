"""Backtest engine — moved into the shared alphadip_quant package.

The implementation now lives in ``alphadip_quant.backtest`` so the FastAPI backend and this
CLI import the exact same code (single source of truth). This module re-exports it for the
existing flat-import CLI (main.py / api.py) and tests.
"""
from __future__ import annotations

from alphadip_quant.backtest import (  # noqa: F401
    ExecConfig,
    Position,
    Trade,
    run_backtest,
    week_starts_from_weeks,
)

__all__ = ["ExecConfig", "Position", "Trade", "run_backtest", "week_starts_from_weeks"]
