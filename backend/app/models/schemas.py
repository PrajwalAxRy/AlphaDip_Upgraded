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
