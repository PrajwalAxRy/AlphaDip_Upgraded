"""AlphaDip Backtesting — REST API (rebuilt).

Serves the signal-based backtest (scored by the shared alphadip_quant engine) plus
walk-forward validation (Deflated Sharpe Ratio + PBO) to the React dashboard.
"""
from __future__ import annotations

import glob
import os

import pandas as pd
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

import config
from alphadip_quant import ScoreConfig, build_panel
from data_loader import CACHE_DIR, build_panels, fetch_data
from engine import ExecConfig, run_backtest
from metrics import compute_metrics
from validation import walk_forward

app = FastAPI(title="AlphaDip Backtesting API")
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173"],
    allow_methods=["GET"],
    allow_headers=["*"],
)

_cache: dict = {}


def _load_panels(offline: bool, profile: str) -> dict:
    if offline:
        files = [f for f in glob.glob(os.path.join(CACHE_DIR, "*.parquet")) if ".earnings" not in f]
        data = {os.path.basename(f).replace(".parquet", ""): pd.read_parquet(f) for f in files}
        spy = data.get(config.BENCHMARK)
        return {tk: build_panel(tk, df, spy_close=spy["close"] if spy is not None else None)
                for tk, df in data.items() if tk != config.BENCHMARK}
    data = fetch_data(config.UNIVERSE)
    return build_panels(data, config.BENCHMARK,
                        with_earnings=(profile != "legacy"), with_shares=(profile != "legacy"))


def _serialize_trades(trades) -> list[dict]:
    out = []
    for t in trades:
        out.append({
            "ticker": t.ticker,
            "entry_date": str(t.entry_date.date()) if t.entry_date is not None else None,
            "entry_price": round(t.entry_price, 2),
            "shares": t.shares,
            "exit_date": str(t.exit_date.date()) if t.exit_date is not None else None,
            "exit_price": round(t.exit_price, 2) if t.exit_price is not None else None,
            "exit_reason": t.exit_reason,
            "score": round(t.score, 2) if t.score is not None else None,
            "gross_pnl": t.gross_pnl,
            "net_pnl": t.net_pnl,
            "return_pct": round(t.return_pct, 4) if t.return_pct is not None else None,
            "costs": t.costs,
        })
    return out


def _serialize_equity(equity_df: pd.DataFrame) -> list[dict]:
    if equity_df.empty:
        return []
    eq = equity_df["equity"]
    dd = (eq - eq.cummax()) / eq.cummax()
    out = []
    for i, (_, row) in enumerate(equity_df.iterrows()):
        out.append({
            "date": str(row["date"].date()) if hasattr(row["date"], "date") else str(row["date"]),
            "cash": row["cash"], "holdings": row["holdings"],
            "equity": row["equity"], "drawdown": round(float(dd.iloc[i]), 4),
        })
    return out


def _run_once(profile: str = "improved", offline: bool = True) -> dict:
    key = f"{profile}:{offline}"
    if key in _cache:
        return _cache[key]

    panels = _load_panels(offline, profile)
    cfg = ScoreConfig.legacy() if profile == "legacy" else ScoreConfig.improved()
    exec_cfg = ExecConfig()

    trades, equity_df, diag = run_backtest(panels, cfg, exec_cfg)
    metrics = compute_metrics(trades, equity_df)

    ticker_counts: dict[str, int] = {}
    for t in trades:
        ticker_counts[t.ticker] = ticker_counts.get(t.ticker, 0) + 1

    result = {
        "profile": profile,
        "trades": _serialize_trades(trades),
        "equity": _serialize_equity(equity_df),
        "metrics": {k: v for k, v in metrics.items() if k not in ("trade_returns", "daily_returns")},
        "ticker_counts": ticker_counts,
        "caveats": [
            "yfinance fundamentals (earnings/shares) are not point-in-time; possible "
            "survivorship/restatement bias.",
            "Single-pass metrics are in-sample; see /api/walk-forward for OOS validation.",
        ],
        "config": {"universe": list(panels.keys()), "benchmark": config.BENCHMARK,
                   "exec": exec_cfg.__dict__},
    }
    _cache[key] = result
    return result


@app.get("/api/backtest")
def get_backtest(profile: str = "improved", offline: bool = True):
    return _run_once(profile, offline)


@app.get("/api/walk-forward")
def get_walk_forward(offline: bool = True):
    if "wf" in _cache:
        return _cache["wf"]
    panels = _load_panels(offline, "improved")
    space = [ScoreConfig.legacy()]
    for bt in (55, 60, 65):
        for w in [(0.30, 0.30, 0.25, 0.15), (0.25, 0.35, 0.25, 0.15)]:
            c = ScoreConfig.improved()
            c.buy_threshold = bt
            c.w_ibs, c.w_rsi2, c.w_atr_dist, c.w_range = w
            space.append(c)
    res = walk_forward(panels, space, ExecConfig(), is_years=2, oos_years=1, step_years=1)
    res["windows"] = [
        {**w, "is_start": str(w["is_start"].date()), "is_end": str(w["is_end"].date()),
         "oos_start": str(w["oos_start"].date()), "oos_end": str(w["oos_end"].date())}
        for w in res.get("windows", [])
    ]
    _cache["wf"] = res
    return res


@app.get("/api/health")
def health():
    return {"status": "ok"}


if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="127.0.0.1", port=8000)
