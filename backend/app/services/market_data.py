from __future__ import annotations

import math
import threading
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

import pandas as pd
import yfinance as yf

from alphadip_quant import (
    ExecConfig,
    ScoreConfig,
    build_panel,
    compute_bh_metrics,
    compute_confidence_latest,
    run_backtest,
    spy_buy_and_hold,
    week_starts_from_weeks,
)

from app.models.schemas import (
    BacktestPoint,
    BacktestRequest,
    BacktestResponse,
    BacktestStrategyStats,
    DashboardResponse,
    HoldingRow,
    StockDetailResponse,
    StockDipRow,
    StockError,
    StockTrendPoint,
)

# Active scoring profile for the live dashboard. "Current strategy" = the improved,
# evidence-based score; the legacy score is computed alongside for side-by-side display.
SCORE_CONFIG = ScoreConfig.improved()
LEGACY_CONFIG = ScoreConfig.legacy()


def _num(value) -> float | None:
    """Coerce a possibly-NaN/None numeric to a JSON-safe float or None."""
    if value is None:
        return None
    try:
        f = float(value)
    except (TypeError, ValueError):
        return None
    return f if math.isfinite(f) else None


class StockDataError(Exception):
    pass


@dataclass
class CacheEntry:
    expires_at: datetime
    value: object


class MarketDataService:
    def __init__(self, cache_ttl_seconds: int = 120) -> None:
        self.cache_ttl_seconds = cache_ttl_seconds
        self._cache: dict[str, CacheEntry] = {}
        self._cache_lock = threading.Lock()

    def get_dashboard_snapshot(self, symbols: list[str]) -> DashboardResponse:
        rows: list[StockDipRow] = []
        errors: list[StockError] = []

        for symbol in symbols:
            try:
                rows.append(self._build_stock_row(symbol))
            except StockDataError as exc:
                errors.append(StockError(symbol=symbol, message=str(exc)))

        return DashboardResponse(stocks=rows, errors=errors)

    def run_interactive_backtest(self, req: BacktestRequest, universe: list[str]) -> BacktestResponse:
        """Run a dollar-cost-averaging buy-and-hold backtest for BOTH score profiles plus
        a SPY benchmark, over the user's chosen window / amount / weeks / top-N.

        Strategy: each chosen week of the month, invest (monthly_amount / #weeks) split
        across the top-N highest-scored names that week; never sell; hold to the end.
        Returns three aligned equity curves + per-strategy stats + current-profile holdings.
        """
        weeks = sorted(set(req.weeks))
        if not weeks:
            raise StockDataError("Select at least one week of the month to buy.")
        start = pd.Timestamp(req.start_date)
        end = pd.Timestamp(req.end_date) if req.end_date else pd.Timestamp.now().normalize()
        if end <= start:
            raise StockDataError("End date must be after the start date.")

        # Build panels for the universe + SPY benchmark, sliced to the window.
        spy_full = self._get_spy_close()
        if spy_full is None or spy_full.empty:
            raise StockDataError("Could not load the SPY benchmark series.")
        spy_window = spy_full[(spy_full.index >= start) & (spy_full.index <= end)]

        panels: dict = {}
        for symbol in universe:
            clean = symbol.strip().upper()
            try:
                history = self._get_history(clean, period="max", interval="1d")
            except StockDataError:
                continue
            if history.empty:
                continue
            # yfinance returns a tz-aware index; make it tz-naive so date slicing against
            # plain Timestamps works (mirrors _get_price_series).
            if getattr(history.index, "tz", None) is not None:
                history = history.copy()
                history.index = history.index.tz_localize(None)
            window = history[(history.index >= start) & (history.index <= end)]
            if len(window) < 30:
                continue
            earnings = self._get_earnings_dates(clean)
            panels[clean] = build_panel(
                clean, window, spy_close=spy_full, earnings_dates=earnings,
            )

        if not panels:
            raise StockDataError("No symbols had enough data in the selected window.")

        per_window = req.monthly_amount / len(weeks)
        exec_cfg = ExecConfig(
            rebalance="custom_weeks",
            week_starts=week_starts_from_weeks(weeks),
            buy_and_hold=True,
            contribution_per_window=per_window,
            max_new_per_window=max(1, req.top_n),
            fractional_shares=True,
        )

        # Run both profiles on the SAME panels / schedule.
        legacy_trades, legacy_eq, legacy_diag = run_backtest(panels, LEGACY_CONFIG, exec_cfg)
        cur_trades, cur_eq, cur_diag = run_backtest(panels, SCORE_CONFIG, exec_cfg)

        legacy_stats = compute_bh_metrics(
            legacy_trades, legacy_eq, legacy_diag.get("contributed") or 0.0,
            legacy_diag.get("contributions"),
        )
        cur_stats = compute_bh_metrics(
            cur_trades, cur_eq, cur_diag.get("contributed") or 0.0,
            cur_diag.get("contributions"),
        )

        # SPY benchmark on the current profile's contribution schedule (same dollars/dates).
        spy_dates = pd.DatetimeIndex(cur_eq["date"]) if not cur_eq.empty else pd.DatetimeIndex([])
        spy_res = spy_buy_and_hold(
            cur_diag.get("contributions") or [], spy_window, spy_dates,
            exec_cfg.commission_bps, exec_cfg.slippage_bps,
        ) if len(spy_dates) else {}

        points = self._align_curves(legacy_eq, cur_eq, spy_res.get("equity"))
        holdings = self._summarize_holdings(cur_trades)

        return BacktestResponse(
            start_date=str(start.date()),
            end_date=str(end.date()),
            monthly_amount=req.monthly_amount,
            weeks=weeks,
            top_n=req.top_n,
            per_window_amount=round(per_window, 2),
            contributed=cur_stats.get("contributed", 0.0),
            points=points,
            current=self._to_strategy_stats("Current (Improved)", cur_stats),
            legacy=self._to_strategy_stats("Legacy", legacy_stats),
            spy=self._spy_to_strategy_stats(spy_res),
            holdings=holdings,
            caveats=[
                "Survivorship bias: the watchlist is today's winners, chosen with hindsight; "
                "real-time results would include names that later failed.",
                "Fundamentals (earnings) are not point-in-time and may be sparse or restated.",
                "These are in-sample results on one historical window — not a guarantee of "
                "future performance.",
                "IRR (money-weighted) is the honest return for steady contributions; CAGR "
                "overstates it because it ignores that money was added gradually.",
            ],
        )

    @staticmethod
    def _align_curves(legacy_eq, cur_eq, spy_eq) -> list[BacktestPoint]:
        """Join the three equity curves on date into a single list of points."""
        frames = []
        if legacy_eq is not None and not legacy_eq.empty:
            frames.append(legacy_eq.set_index("date")["equity"].rename("legacy"))
        if cur_eq is not None and not cur_eq.empty:
            frames.append(cur_eq.set_index("date")["equity"].rename("current"))
        if spy_eq is not None and not spy_eq.empty:
            frames.append(spy_eq.set_index("date")["equity"].rename("spy"))
        if not frames:
            return []
        merged = pd.concat(frames, axis=1).sort_index().ffill()
        points = []
        for idx, row in merged.iterrows():
            points.append(BacktestPoint(
                date=str(pd.Timestamp(idx).date()),
                legacy_equity=_num(row.get("legacy")),
                current_equity=_num(row.get("current")),
                spy_equity=_num(row.get("spy")),
            ))
        return points

    @staticmethod
    def _to_strategy_stats(name: str, m: dict) -> BacktestStrategyStats:
        note = None
        if not m.get("n_lots"):
            note = ("Bought nothing in this window — its filters (e.g. only buying above the "
                    "200-day trend) found no qualifying stocks, so the money stayed in cash.")
        return BacktestStrategyStats(
            name=name,
            final_equity=_num(m.get("final_equity")),
            contributed=_num(m.get("contributed")),
            total_return_on_contrib=_num(m.get("total_return_on_contrib")),
            irr=_num(m.get("irr")),
            cagr=_num(m.get("cagr")),
            max_drawdown=_num(m.get("max_drawdown")),
            sharpe=_num(m.get("sharpe_net")),
            n_lots=m.get("n_lots"),
            n_names=m.get("n_names"),
            pct_lots_up=_num(m.get("pct_lots_up")),
            note=note,
        )

    @staticmethod
    def _spy_to_strategy_stats(m: dict) -> BacktestStrategyStats:
        return BacktestStrategyStats(
            name="SPY (benchmark)",
            final_equity=_num(m.get("final_equity")),
            contributed=_num(m.get("contributed")),
            total_return_on_contrib=_num(m.get("total_return_on_contrib")),
            irr=_num(m.get("irr")),
            cagr=_num(m.get("cagr")),
            max_drawdown=_num(m.get("max_drawdown")),
            sharpe=None, n_lots=None, n_names=None, pct_lots_up=None,
        )

    @staticmethod
    def _summarize_holdings(trades: list) -> list[HoldingRow]:
        """Aggregate held lots by ticker for the 'what it bought' table."""
        by_ticker: dict[str, dict] = {}
        for t in trades:
            agg = by_ticker.setdefault(t.ticker, {"shares": 0.0, "cost": 0.0, "value": 0.0, "lots": 0})
            agg["shares"] += t.shares
            agg["cost"] += t.entry_price * t.shares
            agg["value"] += (t.exit_price or t.entry_price) * t.shares
            agg["lots"] += 1
        rows = []
        for tk, a in by_ticker.items():
            gain_pct = ((a["value"] - a["cost"]) / a["cost"] * 100.0) if a["cost"] else None
            safe_gain = _num(gain_pct)
            rows.append(HoldingRow(
                ticker=tk, lots=a["lots"], shares=round(a["shares"], 4),
                invested=round(a["cost"], 2), current_value=round(a["value"], 2),
                gain_pct=round(safe_gain, 2) if safe_gain is not None else None,
            ))
        rows.sort(key=lambda r: r.current_value, reverse=True)
        return rows

    def get_stock_trend(self, symbol: str, range_key: str = "1y") -> StockDetailResponse:
        if range_key != "1y":
            raise StockDataError("Only the 1y range is supported right now.")

        clean_symbol = symbol.strip().upper()
        history = self._get_history(clean_symbol, period="1y", interval="1d")
        if history.empty:
            raise StockDataError("No historical trend data found.")

        series = self._get_price_series(history)
        if series.empty:
            raise StockDataError("No close price values available for the selected stock.")

        points = [
            StockTrendPoint(date=index.strftime("%Y-%m-%d"), close=round(float(value), 2))
            for index, value in series.items()
        ]

        ticker = yf.Ticker(clean_symbol)
        current_price = self._extract_current_price(ticker, history)
        if current_price is None:
            current_price = round(float(series.iloc[-1]), 2)

        change_1d_pct = None
        if len(series) >= 2:
            previous_close = float(series.iloc[-2])
            if previous_close > 0:
                change_1d_pct = round(((float(series.iloc[-1]) - previous_close) / previous_close) * 100, 2)

        return StockDetailResponse(
            symbol=clean_symbol,
            range=range_key,
            current_price=current_price,
            change_1d_pct=change_1d_pct,
            points=points,
        )

    def _build_stock_row(self, symbol: str) -> StockDipRow:
        clean_symbol = symbol.strip().upper()
        history = self._get_history(clean_symbol, period="5y", interval="1d")
        if history.empty:
            raise StockDataError("No historical data available from yfinance.")

        series = self._get_price_series(history)
        if series.empty:
            raise StockDataError("Missing adjusted close data.")

        ticker = yf.Ticker(clean_symbol)
        current_price = self._extract_current_price(ticker, history)
        if current_price is None:
            current_price = round(float(series.iloc[-1]), 2)
        pe_ratio = self._extract_pe_ratio(ticker)

        high_6m = self._window_high(series, months=6)
        high_1y = self._window_high(series, years=1)
        high_3y = self._window_high(series, years=3)
        high_5y = self._window_high(series, years=5)

        # The improved (current) profile uses SPY/earnings/shares; legacy ignores them.
        # Fetch the extras when the current profile needs them, then score with BOTH
        # profiles for the side-by-side dashboard columns.
        spy_close = self._get_spy_close() if SCORE_CONFIG.use_spy_residual else None
        earnings_dates = self._get_earnings_dates(clean_symbol) if SCORE_CONFIG.use_earnings_mask else None
        shares_out = self._get_shares_outstanding(ticker) if SCORE_CONFIG.use_pth_turnover else None

        confidence_score, confidence_label, confidence_components = self._compute_confidence(
            series, history,
            cfg=SCORE_CONFIG,
            spy_close=spy_close,
            earnings_dates=earnings_dates,
            shares_out=shares_out,
        )
        legacy_score, legacy_label, _ = self._compute_confidence(
            series, history, cfg=LEGACY_CONFIG,
        )

        return StockDipRow(
            symbol=clean_symbol,
            current_price=current_price,
            pe_ratio=pe_ratio,
            high_6m=high_6m,
            high_1y=high_1y,
            high_3y=high_3y,
            high_5y=high_5y,
            down_from_6m_high_pct=self._drawdown_pct(current_price, high_6m),
            down_from_1y_high_pct=self._drawdown_pct(current_price, high_1y),
            down_from_3y_high_pct=self._drawdown_pct(current_price, high_3y),
            down_from_5y_high_pct=self._drawdown_pct(current_price, high_5y),
            confidence_score=confidence_score,
            confidence_label=confidence_label,
            confidence_components=confidence_components,
            legacy_confidence_score=legacy_score,
            legacy_confidence_label=legacy_label,
        )

    def _compute_confidence(
        self,
        series: pd.Series,
        history: pd.DataFrame,
        *,
        cfg: ScoreConfig | None = None,
        spy_close: pd.Series | None = None,
        earnings_dates: list[pd.Timestamp] | None = None,
        shares_out: float | None = None,
    ) -> tuple[float | None, str | None, dict | None]:
        """Delegate to the shared alphadip_quant engine (single source of truth).

        ``cfg`` selects the scoring profile (defaults to the active SCORE_CONFIG). The
        dashboard computes BOTH the current (improved) and legacy scores by calling this
        twice. Optional spy_close/earnings/shares enable the regime/conditioning factors
        used by the improved profile (ignored by legacy).
        """
        cfg = cfg or SCORE_CONFIG
        try:
            panel = build_panel(
                "DASH",
                history,
                spy_close=spy_close,
                earnings_dates=earnings_dates,
                shares_out=shares_out,
            )
            score, label, components = compute_confidence_latest(panel, cfg)
            return score, label, (components or None)
        except Exception:
            return None, None, None

    def _extract_pe_ratio(self, ticker: yf.Ticker) -> float | None:
        fast_info = None
        try:
            fast_info = ticker.fast_info
        except Exception:
            fast_info = None

        if fast_info is not None:
            if hasattr(fast_info, "get"):
                for key in ("trailingPE", "forwardPE", "trailing_pe", "forward_pe"):
                    pe_value = self._to_valid_pe_ratio(fast_info.get(key))
                    if pe_value is not None:
                        return pe_value

            for attr_name in ("trailing_pe", "forward_pe"):
                pe_value = self._to_valid_pe_ratio(getattr(fast_info, attr_name, None))
                if pe_value is not None:
                    return pe_value

        info = None
        try:
            info = ticker.info
        except Exception:
            info = None

        if isinstance(info, dict):
            for key in ("trailingPE", "forwardPE"):
                pe_value = self._to_valid_pe_ratio(info.get(key))
                if pe_value is not None:
                    return pe_value

        return None

    def _drawdown_pct(self, current_price: float | None, high_price: float | None) -> float | None:
        if current_price is None or high_price is None or high_price <= 0:
            return None

        drawdown = ((high_price - current_price) / high_price) * 100
        return round(max(drawdown, 0.0), 2)

    def _window_high(
        self,
        series: pd.Series,
        *,
        months: int | None = None,
        years: int | None = None,
    ) -> float | None:
        if series.empty:
            return None

        latest_date = series.index.max()
        if months is not None:
            cutoff = latest_date - pd.DateOffset(months=months)
        elif years is not None:
            cutoff = latest_date - pd.DateOffset(years=years)
        else:
            cutoff = series.index.min()

        window_series = series[series.index >= cutoff]
        if window_series.empty:
            return None

        return round(float(window_series.max()), 2)

    def _get_price_series(self, history: pd.DataFrame) -> pd.Series:
        price_column = "Adj Close" if "Adj Close" in history.columns else "Close"
        if price_column not in history:
            return pd.Series(dtype="float64")

        series = history[price_column].dropna().sort_index()
        if getattr(series.index, "tz", None) is not None:
            series.index = series.index.tz_localize(None)

        return series

    def _extract_current_price(self, ticker: yf.Ticker, history: pd.DataFrame) -> float | None:
        fast_info = None
        try:
            fast_info = ticker.fast_info
        except Exception:
            fast_info = None

        if fast_info is not None:
            for attr_name in ("last_price", "regular_market_price"):
                price = self._to_valid_price(getattr(fast_info, attr_name, None))
                if price is not None:
                    return price

            if hasattr(fast_info, "get"):
                for key in ("lastPrice", "regularMarketPrice", "last_price", "regular_market_price"):
                    price = self._to_valid_price(fast_info.get(key))
                    if price is not None:
                        return price

        close_series = history.get("Close")
        if close_series is not None:
            close_series = close_series.dropna()
            if not close_series.empty:
                return round(float(close_series.iloc[-1]), 2)

        return None

    def _to_valid_price(self, value: object) -> float | None:
        if value is None:
            return None

        try:
            as_float = float(value)
        except (TypeError, ValueError):
            return None

        if not math.isfinite(as_float) or as_float <= 0:
            return None

        return round(as_float, 2)

    def _to_valid_pe_ratio(self, value: object) -> float | None:
        if value is None:
            return None

        try:
            as_float = float(value)
        except (TypeError, ValueError):
            return None

        if not math.isfinite(as_float) or as_float <= 0:
            return None

        return round(as_float, 2)

    def clear_cache(self) -> None:
        with self._cache_lock:
            self._cache.clear()

    def _cache_get(self, key: str) -> object | None:
        now = datetime.now(timezone.utc)
        with self._cache_lock:
            entry = self._cache.get(key)
            if entry is None:
                return None
            if now >= entry.expires_at:
                self._cache.pop(key, None)
                return None
            return entry.value

    def _cache_set(self, key: str, value: object) -> None:
        with self._cache_lock:
            self._cache[key] = CacheEntry(
                value=value,
                expires_at=datetime.now(timezone.utc) + timedelta(seconds=self.cache_ttl_seconds),
            )

    def _get_history(self, symbol: str, *, period: str, interval: str) -> pd.DataFrame:
        cache_key = f"history:{symbol}:{period}:{interval}"
        cached = self._cache_get(cache_key)
        if isinstance(cached, pd.DataFrame):
            return cached.copy(deep=True)

        try:
            history = yf.Ticker(symbol).history(
                period=period,
                interval=interval,
                auto_adjust=False,
                actions=False,
            )
        except Exception as exc:
            raise StockDataError(f"Failed to fetch data from yfinance: {exc}") from exc

        if isinstance(history, pd.DataFrame):
            history = history.sort_index()
            self._cache_set(cache_key, history)
            return history.copy(deep=True)

        raise StockDataError("Unexpected response while fetching stock history.")

    def _get_spy_close(self) -> pd.Series | None:
        """Cached SPY adjusted-close series for market-relative residualization.

        Only fetched/used by the improved scoring profile; failures degrade gracefully
        to None (factor layer then treats the SPY-residual as neutral).
        """
        cache_key = "spy_close:5y"
        cached = self._cache_get(cache_key)
        if isinstance(cached, pd.Series):
            return cached.copy(deep=True)
        try:
            spy_hist = self._get_history("SPY", period="5y", interval="1d")
            series = self._get_price_series(spy_hist)
            if series.empty:
                return None
            self._cache_set(cache_key, series)
            return series.copy(deep=True)
        except Exception:
            return None

    def _get_earnings_dates(self, symbol: str) -> list[pd.Timestamp]:
        """Cached, best-effort past earnings dates. Non-point-in-time; missing -> []."""
        cache_key = f"earnings:{symbol}"
        cached = self._cache_get(cache_key)
        if isinstance(cached, list):
            return list(cached)
        dates: list[pd.Timestamp] = []
        try:
            ed = yf.Ticker(symbol).get_earnings_dates(limit=24)
            if ed is not None and len(ed) > 0:
                idx = pd.DatetimeIndex(ed.index)
                idx = idx.tz_localize(None) if idx.tz is not None else idx
                now = pd.Timestamp.now()
                dates = [pd.Timestamp(d) for d in idx if pd.Timestamp(d) <= now]
        except Exception:
            dates = []
        self._cache_set(cache_key, dates)
        return dates

    def _get_shares_outstanding(self, ticker: yf.Ticker) -> float | None:
        """Best-effort shares outstanding for turnover. None if unavailable."""
        try:
            fi = ticker.fast_info
            for key in ("shares", "shares_outstanding"):
                val = fi.get(key) if hasattr(fi, "get") else getattr(fi, key, None)
                if val:
                    return float(val)
        except Exception:
            pass
        return None


# ════════════════════════════════════════════════════════════════════════
# Live price helpers (module-level, no class state needed)
# ════════════════════════════════════════════════════════════════════════

_NY = timezone(timedelta(hours=-5))  # ET standard; close enough for open/close check
_MARKET_OPEN_HOUR = 9
_MARKET_OPEN_MINUTE = 30
_MARKET_CLOSE_HOUR = 16


def is_market_open() -> bool:
    """Return True if US equity market is currently open (Mon–Fri, 09:30–16:00 ET).

    Ignores holidays — good enough for a "use live vs close" heuristic.
    """
    # Use UTC and shift to approximate ET (handles DST conservatively).
    try:
        import zoneinfo
        ny = zoneinfo.ZoneInfo("America/New_York")
        now_ny = datetime.now(tz=ny)
    except Exception:
        # Fallback: UTC-5 (standard time; pre-market shows live prices anyway)
        now_ny = datetime.now(tz=timezone.utc).astimezone(timezone(timedelta(hours=-5)))

    if now_ny.weekday() >= 5:  # Saturday=5, Sunday=6
        return False
    open_time = now_ny.replace(hour=_MARKET_OPEN_HOUR, minute=_MARKET_OPEN_MINUTE, second=0, microsecond=0)
    close_time = now_ny.replace(hour=_MARKET_CLOSE_HOUR, minute=0, second=0, microsecond=0)
    return open_time <= now_ny < close_time


def fetch_live_prices_batch(symbols: list[str]) -> dict[str, float]:
    """Fetch real-time prices for a batch of symbols via yfinance fast_info.

    Returns a dict of {symbol: price}; symbols that fail are omitted.
    Uses a single yf.download("1d") call for efficiency when >1 symbol.
    Falls back to per-ticker fast_info on download failure.
    """
    if not symbols:
        return {}

    result: dict[str, float] = {}

    # Primary: batch download of the last 2 days at 1d interval — current day's
    # bar is partial during market hours and reflects the live last price.
    try:
        raw = yf.download(
            symbols,
            period="2d",
            interval="1d",
            auto_adjust=True,
            progress=False,
            threads=True,
        )
        close = raw.get("Close") if isinstance(raw, pd.DataFrame) else None
        if close is not None:
            if len(symbols) == 1:
                # Single symbol: close is a Series
                series = close.dropna()
                if not series.empty:
                    price = series.iloc[-1]
                    if math.isfinite(float(price)) and float(price) > 0:
                        result[symbols[0].upper()] = round(float(price), 2)
            else:
                for sym in symbols:
                    col = close.get(sym.upper()) if hasattr(close, "get") else close.get(sym)
                    if col is None:
                        col = close.get(sym)
                    if col is not None:
                        series = col.dropna()
                        if not series.empty:
                            price = series.iloc[-1]
                            if math.isfinite(float(price)) and float(price) > 0:
                                result[sym.upper()] = round(float(price), 2)
    except Exception:
        pass

    # Fallback: per-ticker fast_info for anything missed above
    missing = [s for s in symbols if s.upper() not in result]
    for sym in missing:
        try:
            fi = yf.Ticker(sym).fast_info
            for attr in ("last_price", "regular_market_price"):
                val = getattr(fi, attr, None)
                if val is not None:
                    try:
                        f = float(val)
                        if math.isfinite(f) and f > 0:
                            result[sym.upper()] = round(f, 2)
                            break
                    except (TypeError, ValueError):
                        pass
        except Exception:
            pass

    return result
