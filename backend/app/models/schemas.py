from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel, Field


class StockError(BaseModel):
    symbol: str
    message: str


class StockDipRow(BaseModel):
    symbol: str
    current_price: float | None
    pe_ratio: float | None
    high_6m: float | None
    high_1y: float | None
    high_3y: float | None
    high_5y: float | None
    down_from_6m_high_pct: float | None
    down_from_1y_high_pct: float | None
    down_from_3y_high_pct: float | None
    down_from_5y_high_pct: float | None
    confidence_score: float | None
    confidence_label: str | None
    confidence_components: dict | None = None
    legacy_confidence_score: float | None = None
    legacy_confidence_label: str | None = None


class DashboardResponse(BaseModel):
    generated_at: datetime = Field(default_factory=datetime.utcnow)
    stocks: list[StockDipRow]
    errors: list[StockError] = Field(default_factory=list)


class BacktestRequest(BaseModel):
    start_date: str
    end_date: str | None = None
    monthly_amount: float = Field(gt=0, description="Total dollars invested per month.")
    weeks: list[int] = Field(description="Which weeks of the month to buy: 1,2,3,4.")
    top_n: int = Field(default=3, ge=1, le=20, description="Buy the top-N scored names per window.")


class BacktestPoint(BaseModel):
    date: str
    legacy_equity: float | None = None
    current_equity: float | None = None
    spy_equity: float | None = None


class BacktestStrategyStats(BaseModel):
    name: str
    final_equity: float | None = None
    contributed: float | None = None
    total_return_on_contrib: float | None = None
    irr: float | None = None
    cagr: float | None = None
    max_drawdown: float | None = None
    sharpe: float | None = None
    n_lots: int | None = None
    n_names: int | None = None
    pct_lots_up: float | None = None
    note: str | None = None


class HoldingRow(BaseModel):
    ticker: str
    lots: int
    shares: float
    invested: float
    current_value: float
    gain_pct: float | None = None


class BacktestResponse(BaseModel):
    start_date: str
    end_date: str
    monthly_amount: float
    weeks: list[int]
    top_n: int
    per_window_amount: float
    contributed: float
    points: list[BacktestPoint]
    current: BacktestStrategyStats
    legacy: BacktestStrategyStats
    spy: BacktestStrategyStats
    holdings: list[HoldingRow] = Field(default_factory=list)
    caveats: list[str] = Field(default_factory=list)


class StockTrendPoint(BaseModel):
    date: str
    close: float


class StockDetailResponse(BaseModel):
    symbol: str
    range: str
    current_price: float | None
    change_1d_pct: float | None
    points: list[StockTrendPoint]


# ════════════════════════════════════════════════════════════════════════
# Momentum tab schemas
# ════════════════════════════════════════════════════════════════════════


class MomentumCandidate(BaseModel):
    symbol: str
    score: int
    stage: str
    last_close: float | None = None
    current_price: float | None = None
    dist_from_52w_high: float | None = None
    dist_from_50dma: float | None = None
    mom_12_1: float | None = None
    rsi_14: float | None = None
    days_above_50dma: int | None = None
    latest_50dma: float | None = None
    latest_200dma: float | None = None
    as_of: str | None = None
    # Improved cross-sectional fields.
    core_rank: float | None = None
    overextension: float | None = None
    overext_band: str | None = None      # "normal" | "reduced" | "wait"
    eligible: bool | None = None
    sector: str | None = None
    # Fundamentals overlay (populated for top-N; else UNKNOWN/None).
    trailing_pe: float | None = None
    revenue_growth_yoy: float | None = None
    quality: str = "UNKNOWN"
    quality_reason: str | None = None
    quality_score: float | None = None       # cross-sectional, sector-relative
    valuation_room: float | None = None      # cross-sectional, sector-relative
    revision_score: float | None = None      # analyst-revision blend
    # Confidence + suggested sizing.
    price_confidence: float | None = None
    fundamental_confidence: float | None = None
    analyst_confidence: float | None = None
    confidence: float | None = None
    suggested_weight: float | None = None
    suggested_dollars: float | None = None


class MomentumCandidatesResponse(BaseModel):
    candidates: list[MomentumCandidate] = Field(default_factory=list)
    scanned_at: str | None = None
    cache_size: int = 0


class SellSignalBlock(BaseModel):
    level: str  # HOLD | WATCH | SELL_SOFT | SELL_HARD
    reason: str
    warming_up: bool = False


class OpenPosition(BaseModel):
    id: str
    symbol: str
    entry_price: float
    entry_date: str
    notes: str | None = None
    high_since_entry: float
    current_price: float | None = None
    return_pct: float | None = None
    current_score: int | None = None
    current_stage: str | None = None
    biweekly: SellSignalBlock | None = None
    monthly: SellSignalBlock | None = None
    trend_break: bool = False
    trailing_stop_hit: bool = False
    trailing_stop_price: float | None = None
    atr_trail_hit: bool = False
    atr_trail_price: float | None = None
    rank_decay_count: int = 0
    below_universe_median: bool = False
    overext_band: str | None = None


class ClosedPosition(BaseModel):
    id: str
    symbol: str
    entry_price: float
    entry_date: str
    exit_price: float
    exit_date: str
    exit_reason: str
    return_pct: float
    notes: str | None = None


class MomentumPositionsResponse(BaseModel):
    open: list[OpenPosition] = Field(default_factory=list)
    closed: list[ClosedPosition] = Field(default_factory=list)


class TodaySignalRow(BaseModel):
    position_id: str
    symbol: str
    current_score: int | None = None
    biweekly: SellSignalBlock
    monthly: SellSignalBlock


class CheckTodayResponse(BaseModel):
    as_of: str  # ISO date used for the hypothetical reading
    rows: list[TodaySignalRow] = Field(default_factory=list)


class AddPositionRequest(BaseModel):
    symbol: str
    entry_price: float = Field(gt=0)
    entry_date: str
    notes: str | None = None


class CloseRequest(BaseModel):
    exit_reason: str | None = None


class UniverseStatusResponse(BaseModel):
    count: int
    last_refreshed_at: str | None = None
    next_due_at: str | None = None
    overdue: bool = False


class ScanResultResponse(BaseModel):
    scanned_at: str
    universe_size: int
    succeeded: int
    skipped: int
    duration_seconds: float
