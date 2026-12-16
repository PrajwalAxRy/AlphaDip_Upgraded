from __future__ import annotations

# Validate TLS against the OS certificate store (Windows/macOS/Linux) instead of
# certifi's bundled CAs. On corporate networks an intercepting proxy presents its
# own root CA — trusted by the OS but unknown to certifi — which otherwise breaks
# every outbound HTTPS call (Wikipedia universe refresh, yfinance downloads) with
# CERTIFICATE_VERIFY_FAILED. Must run before any networking module opens a socket.
try:
    import truststore

    truststore.inject_into_ssl()
except ImportError:
    pass

from fastapi import FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware

from app.config.settings import get_settings
from app.config.watchlist import get_watchlist, parse_watchlist
from app.models.schemas import (
    AddPositionRequest,
    BacktestRequest,
    BacktestResponse,
    CheckTodayResponse,
    CloseRequest,
    DashboardResponse,
    MomentumCandidate,
    MomentumCandidatesResponse,
    MomentumPositionsResponse,
    OpenPosition,
    ClosedPosition,
    ScanResultResponse,
    SellSignalBlock,
    StockDetailResponse,
    TodaySignalRow,
    UniverseStatusResponse,
)
import threading

from app.services import momentum_scanner
from app.services.market_data import MarketDataService, StockDataError, is_market_open, fetch_live_prices_batch
from app.services.position_store import PositionStore, PositionStoreError
from app.services.scan_state import get_state as get_scan_state
from app.services.sell_signals import compute_signal, compute_today_signal
from app.services.sp500_universe import (
    get_universe_status,
    refresh_sp500_universe,
)
from app.services.yf_fetch import FetchError, fetch_history

settings = get_settings()
market_service = MarketDataService(cache_ttl_seconds=settings.cache_ttl_seconds)
position_store = PositionStore()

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


# ════════════════════════════════════════════════════════════════════════
# Momentum tab endpoints (7 routes)
# ════════════════════════════════════════════════════════════════════════


def _nan_to_none(value):
    """Coerce float NaN -> None. Cache rows come from pandas, so missing numeric fields
    arrive as float('nan'). Pydantic accepts NaN but Starlette's JSONResponse serializes
    with allow_nan=False, which would 500 the request on any NaN field.
    """
    if value is None:
        return None
    # NaN is the only float that compares unequal to itself.
    if isinstance(value, float) and value != value:
        return None
    return value


def _candidate_from_row(row: dict) -> MomentumCandidate:
    as_of = row.get("as_of")
    days_above = row.get("days_above_50dma")
    return MomentumCandidate(
        symbol=row["symbol"],
        score=int(row["score"]),
        stage=row["stage"],
        last_close=_nan_to_none(row.get("last_close")),
        dist_from_52w_high=_nan_to_none(row.get("dist_from_52w_high")),
        dist_from_50dma=_nan_to_none(row.get("dist_from_50dma")),
        mom_12_1=_nan_to_none(row.get("mom_12_1")),
        rsi_14=_nan_to_none(row.get("rsi_14")),
        days_above_50dma=(int(days_above) if days_above is not None and days_above == days_above else None),
        latest_50dma=_nan_to_none(row.get("latest_50dma")),
        latest_200dma=_nan_to_none(row.get("latest_200dma")),
        as_of=str(as_of) if as_of is not None else None,
        core_rank=_nan_to_none(row.get("core_rank")),
        overextension=_nan_to_none(row.get("overextension")),
        overext_band=row.get("overext_band") or None,
        eligible=(bool(row["eligible"]) if row.get("eligible") is not None
                  and row.get("eligible") == row.get("eligible") else None),
        sector=row.get("sector") or None,
        trailing_pe=_nan_to_none(row.get("trailing_pe")),
        revenue_growth_yoy=_nan_to_none(row.get("revenue_growth_yoy")),
        quality=row.get("quality") or "UNKNOWN",
        quality_reason=row.get("quality_reason") or None,
        quality_score=_nan_to_none(row.get("quality_score")),
        valuation_room=_nan_to_none(row.get("valuation_room")),
        revision_score=_nan_to_none(row.get("revision_score")),
        price_confidence=_nan_to_none(row.get("price_confidence")),
        fundamental_confidence=_nan_to_none(row.get("fundamental_confidence")),
        analyst_confidence=_nan_to_none(row.get("analyst_confidence")),
        confidence=_nan_to_none(row.get("confidence")),
        suggested_weight=_nan_to_none(row.get("suggested_weight")),
        suggested_dollars=_nan_to_none(row.get("suggested_dollars")),
    )


@app.get("/api/momentum/candidates", response_model=MomentumCandidatesResponse)
def get_momentum_candidates(top_n: int = Query(default=20, ge=1, le=500)) -> MomentumCandidatesResponse:
    df = momentum_scanner.read_cache()
    if df is None or df.empty:
        return MomentumCandidatesResponse(candidates=[], scanned_at=None, cache_size=0)
    # Cache is already sorted desc by score in run_scan, but defensively re-sort.
    df = df.sort_values("score", ascending=False).head(top_n)
    rows = df.to_dict(orient="records")
    candidates = [_candidate_from_row(r) for r in rows]

    # Enrich with live price when market is open; fall back to last_close when closed.
    symbols = [c.symbol for c in candidates]
    if is_market_open():
        try:
            live = fetch_live_prices_batch(symbols)
            for c in candidates:
                c.current_price = live.get(c.symbol.upper()) or c.last_close
        except Exception:
            for c in candidates:
                c.current_price = c.last_close
    else:
        for c in candidates:
            c.current_price = c.last_close

    # Derive scanned_at from the cache file's mtime to surface "last refreshed" in the UI.
    cache_file = momentum_scanner.cache_path()
    scanned_at = None
    if cache_file.exists():
        from datetime import datetime, timezone
        scanned_at = datetime.fromtimestamp(cache_file.stat().st_mtime, tz=timezone.utc).isoformat()
    return MomentumCandidatesResponse(candidates=candidates, scanned_at=scanned_at, cache_size=len(df))


def _run_scan_in_background() -> None:
    """Worker invoked in a daemon thread by the /scan endpoint."""
    state = get_scan_state()
    try:
        result = momentum_scanner.run_scan(
            position_store=position_store,
            progress_callback=state.update_price,
            fundamentals_progress_callback=lambda done, total: (
                # The first fundamentals callback (done=0) is the phase-start signal.
                state.start_fundamentals(total) if done == 0 else state.update_fundamentals(done)
            ),
        )
        state.finish_success({
            "scanned_at": result.scanned_at,
            "universe_size": result.universe_size,
            "succeeded": result.succeeded,
            "skipped": result.skipped,
            "duration_seconds": result.duration_seconds,
        })
    except Exception as exc:  # noqa: BLE001
        state.finish_failure(str(exc))


@app.post("/api/momentum/scan")
def trigger_momentum_scan() -> dict:
    """Kick off a scan in the background. Returns immediately with the initial status.

    Poll GET /api/momentum/scan/status for progress + final result.
    Returns 409 if a scan is already in flight.
    """
    state = get_scan_state()
    # Read the SP500 size up-front so the bar has a sensible total even on the first poll.
    from app.services.sp500_universe import get_universe as _gu
    universe = _gu()
    if not state.begin(len(universe)):
        raise HTTPException(status_code=409, detail="A scan is already in progress.")
    thread = threading.Thread(target=_run_scan_in_background, daemon=True)
    thread.start()
    return state.snapshot()


@app.get("/api/momentum/scan/status")
def get_scan_status() -> dict:
    """Poll endpoint for the active or last-finished scan. Always returns 200."""
    return get_scan_state().snapshot()


@app.get("/api/momentum/universe", response_model=UniverseStatusResponse)
def get_momentum_universe() -> UniverseStatusResponse:
    status = get_universe_status()
    return UniverseStatusResponse(
        count=status.count,
        last_refreshed_at=status.last_refreshed_at,
        next_due_at=status.next_due_at,
        overdue=status.overdue,
    )


@app.post("/api/momentum/universe/refresh", response_model=UniverseStatusResponse)
def refresh_momentum_universe() -> UniverseStatusResponse:
    try:
        status = refresh_sp500_universe()
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(status_code=502, detail=f"Wikipedia refresh failed: {exc}") from exc
    return UniverseStatusResponse(
        count=status.count,
        last_refreshed_at=status.last_refreshed_at,
        next_due_at=status.next_due_at,
        overdue=status.overdue,
    )


def _enrich_open_position(pos: dict, cache_by_symbol: dict[str, dict],
                          universe_median: float | None = None) -> OpenPosition:
    """Merge cached score + cached price into a stored open position and compute signals.

    Price comes from the parquet cache (most recent scan's last close), NOT a live
    yfinance fetch. Doing N live fetches per /positions call (where N = open count)
    routinely exceeded the 30s frontend timeout when yfinance was slow. The user
    clicks Refresh Scan whenever they want fresh prices.
    """
    cached = cache_by_symbol.get(pos["symbol"].upper())
    current_score = int(cached["score"]) if cached is not None else None
    current_stage = cached["stage"] if cached is not None else None
    latest_50dma = _nan_to_none(cached.get("latest_50dma")) if cached is not None else None
    latest_200dma = _nan_to_none(cached.get("latest_200dma")) if cached is not None else None
    latest_atr = _nan_to_none(cached.get("latest_atr")) if cached is not None else None
    overext_band = (cached.get("overext_band") or None) if cached is not None else None

    current_price: float | None = None
    if cached is not None:
        lc = _nan_to_none(cached.get("last_close"))
        if lc is not None:
            current_price = float(lc)

    # Maintain high_since_entry without persisting on every read (best-effort; the
    # scanner / explicit updates persist it). For the response, surface the larger of
    # stored vs current price.
    high_since_entry = max(float(pos.get("high_since_entry", pos["entry_price"])),
                           current_price if current_price is not None else 0.0)
    return_pct = None
    if current_price is not None and pos["entry_price"] > 0:
        return_pct = round((current_price - pos["entry_price"]) / pos["entry_price"] * 100.0, 2)

    signals = compute_signal(
        {**pos, "high_since_entry": high_since_entry},
        current_price=current_price,
        current_score=current_score,
        latest_50dma=latest_50dma,
        latest_200dma=latest_200dma,
        latest_atr=float(latest_atr) if latest_atr is not None else None,
        universe_median_score=universe_median,
    )

    # Persist high_since_entry update if it moved up.
    if high_since_entry > float(pos.get("high_since_entry", 0.0)):
        try:
            position_store.update_position(pos["id"], high_since_entry=high_since_entry)
        except Exception:  # noqa: BLE001
            pass

    return OpenPosition(
        id=pos["id"],
        symbol=pos["symbol"],
        entry_price=pos["entry_price"],
        entry_date=pos["entry_date"],
        notes=pos.get("notes") or None,
        high_since_entry=high_since_entry,
        current_price=current_price,
        return_pct=return_pct,
        current_score=current_score,
        current_stage=current_stage,
        biweekly=SellSignalBlock(**signals["biweekly"]),
        monthly=SellSignalBlock(**signals["monthly"]),
        trend_break=signals["trend_break"],
        trailing_stop_hit=signals["trailing_stop_hit"],
        trailing_stop_price=signals["trailing_stop_price"],
        atr_trail_hit=signals.get("atr_trail_hit", False),
        atr_trail_price=signals.get("atr_trail_price"),
        rank_decay_count=signals.get("rank_decay_count", 0),
        below_universe_median=signals.get("below_universe_median", False),
        overext_band=overext_band,
    )


@app.get("/api/momentum/positions", response_model=MomentumPositionsResponse)
def get_momentum_positions() -> MomentumPositionsResponse:
    cache_df = momentum_scanner.read_cache()
    cache_by_symbol: dict[str, dict] = {}
    universe_median: float | None = None
    if cache_df is not None and not cache_df.empty:
        for r in cache_df.to_dict(orient="records"):
            cache_by_symbol[str(r["symbol"]).upper()] = r
        # Universe median over eligible names (fallback: all) for the rank-decay check.
        elig = cache_df[cache_df["eligible"] == True] if "eligible" in cache_df.columns else cache_df  # noqa: E712
        src = elig if not elig.empty else cache_df
        try:
            universe_median = float(src["score"].median())
        except Exception:  # noqa: BLE001
            universe_median = None

    open_rows = [_enrich_open_position(p, cache_by_symbol, universe_median)
                 for p in position_store.list_open()]
    closed_rows = [
        ClosedPosition(
            id=c["id"],
            symbol=c["symbol"],
            entry_price=c["entry_price"],
            entry_date=c["entry_date"],
            exit_price=c["exit_price"],
            exit_date=c["exit_date"],
            exit_reason=c["exit_reason"],
            return_pct=c["return_pct"],
            notes=c.get("notes") or None,
        )
        for c in position_store.list_closed()
    ]
    return MomentumPositionsResponse(open=open_rows, closed=closed_rows)


@app.post("/api/momentum/positions/check-today", response_model=CheckTodayResponse)
def check_positions_today() -> CheckTodayResponse:
    """Hypothetical 'if today were a cadence anchor' verdict for each open position.

    Treats today's cached score as the next reading on both biweekly + monthly buffers
    and re-runs the SOFT/WATCH rules — lets the user sanity-check sell signals on any
    day, not just biweekly Fridays / month-end. score_history is NOT mutated.
    """
    from datetime import date

    cache_df = momentum_scanner.read_cache()
    cache_by_symbol: dict[str, dict] = {}
    if cache_df is not None and not cache_df.empty:
        for r in cache_df.to_dict(orient="records"):
            cache_by_symbol[str(r["symbol"]).upper()] = r

    today_iso = date.today().isoformat()
    rows: list[TodaySignalRow] = []
    for pos in position_store.list_open():
        cached = cache_by_symbol.get(pos["symbol"].upper())
        current_score = int(cached["score"]) if cached is not None else None
        current_price = _nan_to_none(cached.get("last_close")) if cached is not None else None
        latest_50dma = _nan_to_none(cached.get("latest_50dma")) if cached is not None else None
        latest_200dma = _nan_to_none(cached.get("latest_200dma")) if cached is not None else None
        sig = compute_today_signal(
            pos,
            current_score=current_score,
            current_price=float(current_price) if current_price is not None else None,
            latest_50dma=float(latest_50dma) if latest_50dma is not None else None,
            latest_200dma=float(latest_200dma) if latest_200dma is not None else None,
            today=today_iso,
        )
        rows.append(TodaySignalRow(
            position_id=pos["id"],
            symbol=pos["symbol"],
            current_score=current_score,
            biweekly=SellSignalBlock(**sig["biweekly"]),
            monthly=SellSignalBlock(**sig["monthly"]),
        ))
    return CheckTodayResponse(as_of=today_iso, rows=rows)


@app.post("/api/momentum/positions", response_model=OpenPosition, status_code=201)
def add_momentum_position(req: AddPositionRequest) -> OpenPosition:
    try:
        new = position_store.add_position(
            symbol=req.symbol,
            entry_price=req.entry_price,
            entry_date=req.entry_date,
            notes=req.notes,
        )
    except PositionStoreError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc

    cache_df = momentum_scanner.read_cache()
    cache_by_symbol: dict[str, dict] = {}
    if cache_df is not None and not cache_df.empty:
        for r in cache_df.to_dict(orient="records"):
            cache_by_symbol[str(r["symbol"]).upper()] = r
    return _enrich_open_position(new, cache_by_symbol)


@app.delete("/api/momentum/positions/{position_id}", response_model=ClosedPosition)
def close_momentum_position(position_id: str, req: CloseRequest | None = None) -> ClosedPosition:
    # Determine exit price from a fresh fetch on the position's symbol.
    open_rows = position_store.list_open()
    pos = next((p for p in open_rows if p["id"] == position_id), None)
    if pos is None:
        raise HTTPException(status_code=404, detail="Position not found.")

    # Exit price = most recent cached close. Avoids slow live yfinance call inline.
    exit_price: float | None = None
    cache_df = momentum_scanner.read_cache()
    if cache_df is not None and not cache_df.empty:
        match = cache_df[cache_df["symbol"].str.upper() == pos["symbol"].upper()]
        if not match.empty:
            exit_price = float(match.iloc[0]["last_close"])
    if exit_price is None:
        # No cache hit (stock not in last scan) — fall back to a quick live fetch.
        try:
            hist = fetch_history(pos["symbol"], period="5d", interval="1d")
            if not hist.empty:
                close_col = "Adj Close" if "Adj Close" in hist.columns else "Close"
                exit_price = float(hist[close_col].iloc[-1])
        except FetchError:
            pass
    if exit_price is None:
        exit_price = float(pos["entry_price"])

    closed = position_store.close_position(
        position_id,
        exit_price=exit_price,
        exit_reason=(req.exit_reason if req else None),
    )
    if closed is None:
        raise HTTPException(status_code=404, detail="Position not found.")
    return ClosedPosition(
        id=closed["id"],
        symbol=closed["symbol"],
        entry_price=closed["entry_price"],
        entry_date=closed["entry_date"],
        exit_price=closed["exit_price"],
        exit_date=closed["exit_date"],
        exit_reason=closed["exit_reason"],
        return_pct=closed["return_pct"],
        notes=closed.get("notes") or None,
    )
