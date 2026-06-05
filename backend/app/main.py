from __future__ import annotations

from fastapi import FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware

from app.config.settings import get_settings
from app.config.watchlist import get_watchlist, parse_watchlist
from app.models.schemas import (
    BacktestRequest,
    BacktestResponse,
    DashboardResponse,
    StockDetailResponse,
)
from app.services.market_data import MarketDataService, StockDataError

settings = get_settings()
market_service = MarketDataService(cache_ttl_seconds=settings.cache_ttl_seconds)

app = FastAPI(title=settings.app_name)
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.allowed_origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.get("/health")
def healthcheck() -> dict[str, str]:
    return {"status": "ok"}


@app.get("/api/dashboard", response_model=DashboardResponse)
def get_dashboard(symbols: str | None = Query(default=None, description="Comma-separated stock symbols.")) -> DashboardResponse:
    selected_symbols = parse_watchlist(symbols) if symbols else get_watchlist()
    if not selected_symbols:
        raise HTTPException(status_code=400, detail="At least one stock symbol is required.")

    return market_service.get_dashboard_snapshot(selected_symbols)


@app.post("/api/backtest", response_model=BacktestResponse)
def run_backtest(request: BacktestRequest) -> BacktestResponse:
    universe = get_watchlist()
    if not universe:
        raise HTTPException(status_code=400, detail="Watchlist is empty.")
    try:
        return market_service.run_interactive_backtest(request, universe)
    except StockDataError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.post("/api/cache/clear")
def clear_cache() -> dict[str, str]:
    market_service.clear_cache()
    return {"status": "ok"}


@app.get("/api/stocks/{symbol}/trend", response_model=StockDetailResponse)
def get_stock_trend(
    symbol: str,
    range_key: str = Query(default="1y", alias="range", description="Time range for chart data."),
) -> StockDetailResponse:
    try:
        return market_service.get_stock_trend(symbol, range_key=range_key)
    except StockDataError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
