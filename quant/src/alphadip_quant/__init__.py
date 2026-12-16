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
from .momentum_backtest import (
    MomentumExecConfig,
    run_momentum_backtest,
    run_momentum_dca_backtest,
)
from .momentum_metrics import summarize_dca
from .datatypes import MomentumScore, Panel, build_panel, normalize_ohlcv
from .momentum import (
    MomentumConfig,
    compute_momentum_frame,
    momentum_raw_latest,
    score_momentum,
    score_momentum_legacy,
    score_momentum_universe,
    score_universe,
)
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
    "MomentumScore",
    "ScoreConfig",
    "compute_confidence_latest",
    "compute_factor_frame",
    "label_for",
    "score_momentum",
    # Momentum engine
    "MomentumConfig",
    "compute_momentum_frame",
    "momentum_raw_latest",
    "score_momentum_legacy",
    "score_momentum_universe",
    "score_universe",
    "LABEL_BUY",
    "LABEL_DCA",
    "LABEL_WAIT",
    # Backtest engine
    "ExecConfig",
    "Trade",
    "Position",
    "run_backtest",
    "week_starts_from_weeks",
    "MomentumExecConfig",
    "run_momentum_backtest",
    "run_momentum_dca_backtest",
    "summarize_dca",
    # Backtest metrics
    "compute_metrics",
    "compute_bh_metrics",
    "spy_buy_and_hold",
    "xirr",
]

__version__ = "0.1.0"
