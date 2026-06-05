"""alphadip_quant — shared mean-reversion factor & scoring engine.

Single source of truth imported by BOTH the live backend dashboard and the backtester,
so the score the user sees and the score that is validated can never diverge.
"""
from __future__ import annotations

from .backtest import (
    ExecConfig,
    Position,
    Trade,
    run_backtest,
    week_starts_from_weeks,
)
from .backtest_metrics import (
    compute_bh_metrics,
    compute_metrics,
    spy_buy_and_hold,
    xirr,
)
from .datatypes import Panel, build_panel, normalize_ohlcv
from .score import (
    LABEL_BUY,
    LABEL_DCA,
    LABEL_WAIT,
    ScoreConfig,
    compute_confidence_latest,
    compute_factor_frame,
    label_for,
)

__all__ = [
    "Panel",
    "build_panel",
    "normalize_ohlcv",
    "ScoreConfig",
    "compute_confidence_latest",
    "compute_factor_frame",
    "label_for",
    "LABEL_BUY",
    "LABEL_DCA",
    "LABEL_WAIT",
    # Backtest engine
    "ExecConfig",
    "Trade",
    "Position",
    "run_backtest",
    "week_starts_from_weeks",
    # Backtest metrics
    "compute_metrics",
    "compute_bh_metrics",
    "spy_buy_and_hold",
    "xirr",
]

__version__ = "0.1.0"
