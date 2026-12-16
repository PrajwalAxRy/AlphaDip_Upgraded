"""On-demand S&P 500 momentum scanner — two-pass, cross-sectional (improved-thesis Phase 6).

Triggered by POST /api/momentum/scan. The improved momentum score is UNIVERSE-RELATIVE, so
scanning is two-pass:

  Pass A (per-name): fetch 2y prices (cached daily), build a panel benchmarked to the name's
    SECTOR ETF (relative strength), and compute the raw momentum factors + overextension.
  Pass B (cross-sectional): z-score the core factors across the universe and map to a 0-100
    percentile. The top names are then enriched with analyst revisions + statement-based
    quality + sector-relative valuation (cached), and Pass B is re-run so those fundamentals
    refine the ranking of the leaders. Confidence and a suggested vol-based size are attached.

Legacy profile is still available (per-name absolute score) for comparison/fallback.

Also maintains per-position score-history buffers and the rank-decay counter on biweekly/
monthly anchor dates, so the sell-signal layer has what it needs.
"""
from __future__ import annotations

import time
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd

from alphadip_quant import (
    MomentumConfig,
    build_panel,
    factors as F,
    momentum_raw_latest,
    score_momentum_legacy,
    score_universe,
)

from . import confidence as C
from .data_cache import cached_parquet
from .fundamentals import (
    QUALITY_UNKNOWN,
    blend_quality_scores,
    blend_valuation_room,
    fetch_fundamentals,
    finalize_badges,
)
from .position_sizing import suggest_position_sizes
from .position_store import PositionStore
from .revisions import blend_revision_scores, fetch_revisions
from .sectors import get_sector, get_sector_etf
from .sell_signals import update_rank_decay
from .sp500_universe import get_universe
from .yf_fetch import FetchError, fetch_history, fetch_spy_close

_CACHE_PATH = Path(__file__).resolve().parent.parent.parent / "data" / "momentum_scores_cache.parquet"
_BATCH_SIZE = 25
_INTER_BATCH_SLEEP_SECONDS = 1.0
_FUNDAMENTALS_TOP_N = 50            # enrich the top-N by core rank with fundamentals/revisions
_SIZING_EQUITY = 100_000.0


def _default_config() -> MomentumConfig:
    """Improved profile with modest fundamental weights (fundamentals refine the leaders)."""
    cfg = MomentumConfig.improved()
    cfg.w_revision = 0.15
    cfg.w_quality = 0.10
    cfg.w_valuation = 0.10
    return cfg


@dataclass
class ScanResult:
    scanned_at: str
    universe_size: int
    succeeded: int
    skipped: int
    duration_seconds: float
    cache_path: str


# ════════════════════════════════════════════════════════════════════════
# Price fetch (cached) + sector-ETF benchmark
# ════════════════════════════════════════════════════════════════════════


def _cached_history(symbol: str) -> pd.DataFrame:
    df = cached_parquet("prices", symbol, lambda: fetch_history(symbol, period="2y", interval="1d"))
    return df if isinstance(df, pd.DataFrame) else pd.DataFrame()


def _etf_close(etf: str) -> pd.Series | None:
    df = cached_parquet("prices", etf, lambda: fetch_history(etf, period="2y", interval="1d"))
    if df is None or df.empty:
        return None
    col = "Adj Close" if "Adj Close" in df.columns else ("adj_close" if "adj_close" in df.columns else "Close")
    if col not in df.columns:
        col = df.columns[0]
    return df[col].rename(etf)


# ════════════════════════════════════════════════════════════════════════
# Row building
# ════════════════════════════════════════════════════════════════════════


def _display_fields(panel) -> dict:
    """Legacy-compatible display fields (the candidates table still shows these)."""
    close = panel.df["adj_close"]
    try:
        atr_v = float(F.atr(panel.df["high"], panel.df["low"], close, 20).iloc[-1])
    except Exception:  # noqa: BLE001
        atr_v = None
    try:
        return {
            "mom_12_1": float(F.mom_12_1(close).iloc[-1]),
            "dist_from_50dma": float(F.dist_from_50dma(close).iloc[-1]),
            "rsi_14": float(F.rsi_wilder(close, 14).iloc[-1]),
            "days_above_50dma": int(F.days_above_50dma(close).iloc[-1]),
            "latest_atr": atr_v,
        }
    except Exception:  # noqa: BLE001
        return {"mom_12_1": None, "dist_from_50dma": None, "rsi_14": None,
                "days_above_50dma": 0, "latest_atr": atr_v}


def _base_row(ms, panel, sector) -> dict:
    disp = _display_fields(panel)
    comp = ms.components or {}
    return {
        "symbol": ms.symbol,
        "score": int(ms.score),
        "stage": ms.stage,
        "last_close": ms.last_close,
        "latest_50dma": ms.latest_50dma,
        "latest_200dma": ms.latest_200dma,
        "sector": sector,
        # Improved fields
        "core_rank": ms.core_rank,
        "overextension": ms.overextension,
        "overext_band": ms.overext_band,
        "eligible": bool(ms.eligible) if ms.eligible is not None else None,
        # Display / legacy-compatible
        "mom_12_1": comp.get("raw", {}).get("vam_12_1", disp["mom_12_1"]),
        "dist_from_52w_high": comp.get("dist_from_52w_high"),
        "dist_from_50dma": disp["dist_from_50dma"],
        "rsi_14": disp["rsi_14"],
        "days_above_50dma": disp["days_above_50dma"],
        "latest_atr": disp.get("latest_atr"),
        "as_of": pd.Timestamp(ms.as_of) if ms.as_of is not None else pd.NaT,
        # Fundamentals (filled for top-N).
        "trailing_pe": None,
        "revenue_growth_yoy": None,
        "quality": QUALITY_UNKNOWN,
        "quality_reason": "",
        "quality_score": None,
        "valuation_room": None,
        "revision_score": None,
        # Confidence + sizing
        "price_confidence": None,
        "fundamental_confidence": None,
        "analyst_confidence": None,
        "confidence": None,
        "suggested_weight": None,
        "suggested_dollars": None,
    }


# ════════════════════════════════════════════════════════════════════════
# Scan
# ════════════════════════════════════════════════════════════════════════


def run_scan(
    *,
    universe: list[str] | None = None,
    cache_path: Path | None = None,
    position_store: PositionStore | None = None,
    progress_callback=None,
    fundamentals_progress_callback=None,
    config: MomentumConfig | None = None,
) -> ScanResult:
    """Run a full universe scan and write the parquet cache. Synchronous, two-pass."""
    start = time.time()
    symbols = universe if universe is not None else get_universe()
    cache = cache_path or _CACHE_PATH
    cache.parent.mkdir(parents=True, exist_ok=True)
    cfg = config or _default_config()

    # Legacy profile: the original per-name absolute score (fallback / comparison path).
    if cfg.profile == "legacy":
        return _run_scan_legacy(symbols, cache, position_store, start,
                                progress_callback, fundamentals_progress_callback)

    spy_close = fetch_spy_close(period="2y")

    # ── Pass A: per-name raw factors (price-only), benchmarked to the sector ETF ──
    raw_by_symbol: dict[str, dict] = {}
    panels: dict[str, object] = {}
    sectors: dict[str, str | None] = {}
    price_conf: dict[str, float] = {}
    skipped = 0
    total = len(symbols)
    etf_cache: dict[str, pd.Series | None] = {}

    for i, sym in enumerate(symbols):
        try:
            hist = _cached_history(sym)
            if hist.empty:
                skipped += 1
                continue
            sec = get_sector(sym)
            sectors[sym] = sec
            etf = get_sector_etf(sym)
            bench = None
            if etf:
                if etf not in etf_cache:
                    etf_cache[etf] = _etf_close(etf)
                bench = etf_cache[etf]
            if bench is None:
                bench = spy_close
            panel = build_panel(sym, hist, spy_close=bench)
            raw = momentum_raw_latest(panel, cfg)
            if raw is None:
                skipped += 1
                continue
            raw_by_symbol[sym] = raw
            panels[sym] = panel
            # Price confidence: coverage vs ~2y of trading days, freshness.
            staleness = (pd.Timestamp.utcnow().tz_localize(None).normalize()
                         - pd.Timestamp(raw["as_of"])).days
            price_conf[sym] = C.price_confidence(len(hist), 504, staleness_days=max(0, staleness))
        except (FetchError, ValueError, KeyError):
            skipped += 1
            continue
        except Exception:  # noqa: BLE001 — never let one bad symbol abort the scan
            skipped += 1
            continue

        if progress_callback is not None:
            progress_callback(i + 1, total)
        if (i + 1) % _BATCH_SIZE == 0:
            time.sleep(_INTER_BATCH_SLEEP_SECONDS)

    if not raw_by_symbol:
        return ScanResult(datetime.now(tz=timezone.utc).isoformat(), total, 0, skipped,
                          round(time.time() - start, 2), str(cache))

    # ── Pass B (core): price-only cross-sectional rank, to pick enrichment targets ──
    core_cfg = MomentumConfig.improved()  # fundamental weights = 0
    core_scores = score_universe(raw_by_symbol, core_cfg)
    ranked = sorted(core_scores.values(), key=lambda m: m.score, reverse=True)
    top_syms = [m.symbol for m in ranked[:_FUNDAMENTALS_TOP_N]]

    # ── Enrich top-N with revisions + statement fundamentals (cached) ──
    fundamentals: dict[str, object] = {}
    revisions: dict[str, object] = {}
    if fundamentals_progress_callback is not None:
        fundamentals_progress_callback(0, len(top_syms))
    for j, sym in enumerate(top_syms):
        try:
            fundamentals[sym] = fetch_fundamentals(sym)
        except Exception:  # noqa: BLE001
            pass
        try:
            revisions[sym] = fetch_revisions(sym)
        except Exception:  # noqa: BLE001
            pass
        if fundamentals_progress_callback is not None:
            fundamentals_progress_callback(j + 1, len(top_syms))

    revision_factor = blend_revision_scores(revisions) if revisions else {}
    quality_scores = blend_quality_scores(fundamentals) if fundamentals else {}
    valuation_scores = blend_valuation_room(fundamentals) if fundamentals else {}
    if fundamentals:
        finalize_badges(fundamentals, quality_scores, valuation_scores)

    extra_factors = {
        "revision": revision_factor,
        "quality": quality_scores,
        "valuation": valuation_scores,
    }

    # ── Pass B (full): re-rank with fundamentals folded in for the enriched names ──
    final_scores = score_universe(raw_by_symbol, cfg, extra_factors=extra_factors)

    # ── Suggested sizes across the eligible, in-band leaders ──
    sizing_cands = []
    for sym in top_syms:
        ms = final_scores.get(sym)
        if ms is None or not ms.eligible:
            continue
        vol_s = F.realized_vol(panels[sym].df["adj_close"], 63)
        vol = float(vol_s.iloc[-1]) if len(vol_s) and pd.notna(vol_s.iloc[-1]) else None
        sizing_cands.append({"symbol": sym, "vol": vol, "overext_band": ms.overext_band,
                             "sector": sectors.get(sym)})
    sizes = suggest_position_sizes(sizing_cands, equity=_SIZING_EQUITY)

    # ── Build rows ──
    rows: list[dict] = []
    for sym, ms in final_scores.items():
        row = _base_row(ms, panels[sym], sectors.get(sym))
        f = fundamentals.get(sym)
        analyst_conf = None
        fund_conf = None
        if f is not None:
            row["trailing_pe"] = f.trailing_pe
            row["revenue_growth_yoy"] = f.revenue_growth_yoy
            row["quality"] = f.quality
            row["quality_reason"] = f.quality_reason
            row["quality_score"] = f.quality_score
            row["valuation_room"] = f.valuation_room
            if f.sector:
                row["sector"] = f.sector  # prefer the live sector for enriched names
            fund_conf = C.fundamental_confidence(f.data_fields_present, from_statements=True)
        rv = revisions.get(sym)
        if rv is not None:
            row["revision_score"] = revision_factor.get(sym)
            analyst_conf = C.analyst_confidence(rv.num_analysts)
        pconf = price_conf.get(sym)
        row["price_confidence"] = pconf
        row["fundamental_confidence"] = fund_conf
        row["analyst_confidence"] = analyst_conf
        row["confidence"] = C.decision_confidence(price=pconf, fundamental=fund_conf, analyst=analyst_conf)
        sz = sizes.get(sym)
        if sz is not None:
            row["suggested_weight"] = sz["weight"]
            row["suggested_dollars"] = sz["dollars"]
        rows.append(row)

    # ── Write parquet ──
    if rows:
        df = pd.DataFrame(rows).sort_values("score", ascending=False).reset_index(drop=True)
        tmp = cache.with_suffix(cache.suffix + ".tmp")
        df.to_parquet(tmp, index=False)
        tmp.replace(cache)

    # ── Maintain score-history + rank-decay on anchor dates ──
    if position_store is not None and rows:
        try:
            median_score = float(pd.Series([r["score"] for r in rows
                                            if r.get("eligible")]).median()) if any(
                r.get("eligible") for r in rows) else float(pd.Series([r["score"] for r in rows]).median())
            _update_position_score_history(rows, position_store, median_score)
        except Exception:  # noqa: BLE001
            pass

    return ScanResult(
        scanned_at=datetime.now(tz=timezone.utc).isoformat(),
        universe_size=total,
        succeeded=len(rows),
        skipped=skipped,
        duration_seconds=round(time.time() - start, 2),
        cache_path=str(cache),
    )


# ════════════════════════════════════════════════════════════════════════
# Legacy fallback scan (original per-name absolute score)
# ════════════════════════════════════════════════════════════════════════


def _run_scan_legacy(symbols, cache, position_store, start,
                     progress_callback, fundamentals_progress_callback) -> ScanResult:
    rows: list[dict] = []
    skipped = 0
    total = len(symbols)
    for i, sym in enumerate(symbols):
        try:
            hist = _cached_history(sym)
            if hist.empty:
                skipped += 1
                continue
            panel = build_panel(sym, hist)
            ms = score_momentum_legacy(panel)
            if ms is None:
                skipped += 1
                continue
            comp = ms.components or {}
            rows.append({
                "symbol": ms.symbol, "score": int(ms.score), "stage": ms.stage,
                "last_close": ms.last_close, "latest_50dma": ms.latest_50dma,
                "latest_200dma": ms.latest_200dma, "sector": get_sector(sym),
                "core_rank": None, "overextension": None, "overext_band": None,
                "eligible": ms.eligible,
                "mom_12_1": comp.get("mom_12_1"),
                "dist_from_52w_high": comp.get("dist_from_52w_high"),
                "dist_from_50dma": comp.get("dist_from_50dma"),
                "rsi_14": comp.get("rsi_14"), "days_above_50dma": comp.get("days_above_50dma"),
                "latest_atr": _display_fields(panel).get("latest_atr"),
                "as_of": pd.Timestamp(ms.as_of) if ms.as_of is not None else pd.NaT,
                "trailing_pe": None, "revenue_growth_yoy": None,
                "quality": QUALITY_UNKNOWN, "quality_reason": "",
                "quality_score": None, "valuation_room": None, "revision_score": None,
                "price_confidence": None, "fundamental_confidence": None,
                "analyst_confidence": None, "confidence": None,
                "suggested_weight": None, "suggested_dollars": None,
            })
        except (FetchError, ValueError, KeyError):
            skipped += 1
            continue
        except Exception:  # noqa: BLE001
            skipped += 1
            continue
        if progress_callback is not None:
            progress_callback(i + 1, total)
        if (i + 1) % _BATCH_SIZE == 0:
            time.sleep(_INTER_BATCH_SLEEP_SECONDS)

    # Enrich top-N with the (statement-based) fundamentals for the table.
    ordered = sorted(rows, key=lambda r: r.get("score", 0), reverse=True)[:_FUNDAMENTALS_TOP_N]
    if fundamentals_progress_callback is not None:
        fundamentals_progress_callback(0, len(ordered))
    fund_map = {}
    for j, r in enumerate(ordered):
        try:
            fund_map[r["symbol"]] = fetch_fundamentals(r["symbol"])
        except Exception:  # noqa: BLE001
            pass
        if fundamentals_progress_callback is not None:
            fundamentals_progress_callback(j + 1, len(ordered))
    if fund_map:
        q = blend_quality_scores(fund_map)
        v = blend_valuation_room(fund_map)
        finalize_badges(fund_map, q, v)
        for r in rows:
            f = fund_map.get(r["symbol"])
            if f is not None:
                r.update({"trailing_pe": f.trailing_pe, "revenue_growth_yoy": f.revenue_growth_yoy,
                          "quality": f.quality, "quality_reason": f.quality_reason,
                          "quality_score": f.quality_score, "valuation_room": f.valuation_room})

    if rows:
        df = pd.DataFrame(rows).sort_values("score", ascending=False).reset_index(drop=True)
        tmp = cache.with_suffix(cache.suffix + ".tmp")
        df.to_parquet(tmp, index=False)
        tmp.replace(cache)
    if position_store is not None and rows:
        try:
            median_score = float(pd.Series([r["score"] for r in rows]).median())
            _update_position_score_history(rows, position_store, median_score)
        except Exception:  # noqa: BLE001
            pass

    return ScanResult(
        scanned_at=datetime.now(tz=timezone.utc).isoformat(), universe_size=total,
        succeeded=len(rows), skipped=skipped,
        duration_seconds=round(time.time() - start, 2), cache_path=str(cache))


# ════════════════════════════════════════════════════════════════════════
# Calendar-anchored snapshot detection (biweekly + monthly) + rank decay
# ════════════════════════════════════════════════════════════════════════


def _is_biweekly_anchor(d: pd.Timestamp) -> bool:
    return d.dayofweek == 4 and (d.isocalendar().week % 2 == 0)


def _is_monthly_anchor(d: pd.Timestamp, all_dates: pd.DatetimeIndex) -> bool:
    same_month = all_dates[(all_dates.year == d.year) & (all_dates.month == d.month)]
    if len(same_month) == 0:
        return False
    return d == same_month.max()


def _update_position_score_history(rows: list[dict], store: PositionStore,
                                   universe_median: float) -> None:
    """Append snapshots + update the rank-decay counter for held symbols on anchor dates."""
    today = pd.Timestamp.utcnow().normalize().tz_localize(None)
    weekdays = pd.bdate_range(end=today, periods=260)
    is_bi = _is_biweekly_anchor(today)
    is_mo = _is_monthly_anchor(today, weekdays)
    if not (is_bi or is_mo):
        return

    by_symbol = {r["symbol"]: r for r in rows}
    for pos in store.list_open():
        row = by_symbol.get(pos["symbol"])
        if row is None:
            continue
        score = int(row["score"])
        snapshot = {"date": today.strftime("%Y-%m-%d"), "score": score}
        history = pos.setdefault("score_history", {"biweekly": [], "monthly": []})
        if is_bi:
            buf = history.setdefault("biweekly", [])
            if not buf or buf[-1]["date"] != snapshot["date"]:
                buf.append(snapshot)
                if len(buf) > 130:
                    history["biweekly"] = buf[-130:]
        if is_mo:
            buf = history.setdefault("monthly", [])
            if not buf or buf[-1]["date"] != snapshot["date"]:
                buf.append(snapshot)
                if len(buf) > 60:
                    history["monthly"] = buf[-60:]
        # Rank-decay: update the consecutive below-median counter.
        decay = update_rank_decay(pos, score, universe_median)
        store.update_position(pos["id"], score_history=history, rank_decay_count=decay)


def read_cache(cache_path: Path | None = None) -> pd.DataFrame:
    p = cache_path or _CACHE_PATH
    if not p.exists():
        return pd.DataFrame()
    return pd.read_parquet(p)


def cache_path() -> Path:
    return _CACHE_PATH
