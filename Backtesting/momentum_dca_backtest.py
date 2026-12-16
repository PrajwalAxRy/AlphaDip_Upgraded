"""Survivorship-aware momentum DCA backtest (5y) vs DCA-into-SPY.

Bi-monthly (week-2 & week-4) contributions, buy the top-2 ranked S&P-500 MEMBERS at each
window (point-in-time membership), deploy the whole cash pool with no per-name cap (Option C),
sell per the live rules (20% trailing / ATR-trail / death-cross / rank-decay) plus forced
exits when a name leaves the index or delists. Benchmarked against the same dollars DCA'd
into SPY.

Survivorship caveat: yfinance has no prices for delisted/acquired names, so they never get
bought -> the strategy dodges the failures for free -> returns are OPTIMISTICALLY biased vs
the unbiased SPY. The coverage report quantifies the gap; read "strategy < SPY" as robust.

Run (from Backtesting/, UTF-8 so the data_loader arrow doesn't crash cp1252):
    PYTHONUTF8=1 python momentum_dca_backtest.py --years 5 --contrib 250 --json out.json
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from datetime import date, timedelta

import pandas as pd

# Make the backend's membership module importable.
_BACKEND = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "backend"))
if _BACKEND not in sys.path:
    sys.path.insert(0, _BACKEND)

from alphadip_quant import (  # noqa: E402
    MomentumConfig,
    MomentumExecConfig,
    run_momentum_dca_backtest,
    summarize_dca,
)
from app.services.sp500_history import load_history  # noqa: E402

import config  # noqa: E402
from data_loader import build_panels, fetch_data_batch  # noqa: E402


def _coverage(history, data_syms: set[str], start: date, end: date) -> dict:
    """Fraction of (sampled month, member) pairs for which we actually have price data."""
    union = history.union_in_range(start, end)
    have = union & data_syms
    missing = sorted(union - data_syms)
    # Member-day coverage, sampled monthly.
    sample = pd.date_range(start, end, freq="MS")
    num = den = 0
    for d in sample:
        members = history.members_on(d.date())
        den += len(members)
        num += len(members & data_syms)
    return {
        "union_members_in_window": len(union),
        "with_price_data": len(have),
        "missing_count": len(missing),
        "member_day_coverage_pct": round(100.0 * num / den, 1) if den else 0.0,
        "missing_examples": missing[:40],
    }


def _monthly_analysis(equity_df: pd.DataFrame, spy_curve: pd.DataFrame | None) -> list[dict]:
    """Month-end equity + monthly return for strategy (and SPY if available)."""
    if equity_df.empty:
        return []
    eq = equity_df.copy()
    eq["date"] = pd.DatetimeIndex(eq["date"])
    me = eq.set_index("date")["equity"].resample("ME").last()
    rows = []
    spy_me = None
    if spy_curve is not None and not spy_curve.empty:
        s = spy_curve.copy()
        s["date"] = pd.DatetimeIndex(s["date"])
        spy_me = s.set_index("date")["equity"].resample("ME").last()
    for i, (dt, val) in enumerate(me.items()):
        ret = (val / me.iloc[i - 1] - 1.0) if i > 0 and me.iloc[i - 1] else None
        row = {"month": dt.strftime("%Y-%m"), "equity": round(float(val), 2),
               "ret_pct": round(ret * 100, 2) if ret is not None else None}
        if spy_me is not None and dt in spy_me.index:
            row["spy_equity"] = round(float(spy_me.loc[dt]), 2)
        rows.append(row)
    return rows


def run(years: int = 5, contribution: float = 250.0, lookback_days: int = 460) -> dict:
    today = date.today()
    start = date(today.year - years, today.month, today.day)
    fetch_start = (start - timedelta(days=lookback_days))

    history = load_history()
    union = sorted(history.union_in_range(start, today))
    print(f"Point-in-time S&P 500 union over {start}..{today}: {len(union)} names")
    print(f"Fetching prices {fetch_start}..{today} (delisted names will be empty) ...\n")

    data = fetch_data_batch(union, start=fetch_start.isoformat(), end=today.isoformat())
    data_syms = {k for k in data if k != config.BENCHMARK}
    cov = _coverage(history, data_syms, start, today)

    panels = build_panels(data)  # benchmarked to SPY (relative strength vs market)
    spy_close = data[config.BENCHMARK]["close"] if config.BENCHMARK in data else None

    cfg = MomentumConfig.improved()
    exec_cfg = MomentumExecConfig(contribution_per_window=contribution, week_starts=(8, 22),
                                  max_new_per_window=2, average_into_existing=True)
    members_provider = history.members_on

    print(f"Running DCA backtest over {len(panels)} priced names ...")
    trades, equity_df, diag = run_momentum_dca_backtest(
        panels, cfg, exec_cfg, members_provider=members_provider,
        start_date=pd.Timestamp(start))

    summary = summarize_dca(trades, equity_df, diag, spy_close=spy_close)

    # SPY equity curve for monthly comparison.
    spy_curve = None
    if spy_close is not None and diag.get("contributions"):
        from alphadip_quant.backtest_metrics import spy_buy_and_hold
        b = spy_buy_and_hold(diag["contributions"], spy_close, pd.DatetimeIndex(equity_df["date"]))
        spy_curve = b.get("equity")

    monthly = _monthly_analysis(equity_df, spy_curve)

    return {"window": {"start": start.isoformat(), "end": today.isoformat()},
            "coverage": cov, "summary": summary, "diagnostics_exit_reasons": diag.get("exit_reasons"),
            "monthly": monthly}


def _print_report(res: dict) -> None:
    s = res["summary"]["strategy"]
    spy = res["summary"].get("spy_dca", {})
    cov = res["coverage"]
    print("\n" + "=" * 78)
    print(f"SURVIVORSHIP-AWARE MOMENTUM DCA  ({res['window']['start']} -> {res['window']['end']})")
    print("=" * 78)
    print("\n-- Data coverage (survivorship gap) --")
    print(f"  Members ever in window : {cov['union_members_in_window']}")
    print(f"  With price data        : {cov['with_price_data']}  "
          f"(missing {cov['missing_count']} delisted/acquired)")
    print(f"  Member-day coverage    : {cov['member_day_coverage_pct']}%")
    print(f"  Missing examples       : {', '.join(cov['missing_examples'][:15])}")
    print("\n-- Strategy vs DCA-into-SPY (same dollars, same dates) --")
    fmt = lambda v: "N/A" if v is None else (f"{v:,.2f}" if abs(v) >= 1 else f"{v}")
    print(f"  {'metric':<26}{'STRATEGY':>16}{'SPY DCA':>16}")
    print(f"  {'-'*26}{'-'*16}{'-'*16}")
    print(f"  {'contributed':<26}{fmt(s['contributed']):>16}{fmt(spy.get('contributed')):>16}")
    print(f"  {'final equity':<26}{fmt(s['final_equity']):>16}{fmt(spy.get('final_equity')):>16}")
    print(f"  {'total return on contrib':<26}{s['total_return_on_contrib']*100:>15.1f}%"
          f"{(spy.get('total_return_on_contrib') or 0)*100:>15.1f}%")
    print(f"  {'CAGR (TWR)':<26}{s['cagr_twr']*100:>15.1f}%{(spy.get('cagr_twr') or 0)*100:>15.1f}%")
    xs = s['xirr']; xb = spy.get('xirr')
    print(f"  {'XIRR (money-weighted)':<26}{(xs*100 if xs is not None else 0):>15.1f}%"
          f"{(xb*100 if xb is not None else 0):>15.1f}%")
    print(f"  {'max drawdown':<26}{s['max_drawdown']*100:>15.1f}%{(spy.get('max_drawdown') or 0)*100:>15.1f}%")
    print(f"  {'Sharpe (net, TWR)':<26}{fmt(s['sharpe_net']):>16}{'—':>16}")
    print(f"\n  trades={s['n_trades']}  win_rate={s['win_rate']}  avg_hold_days={s['avg_holding_days']}"
          f"  turnover={s['turnover_ratio']}")
    print(f"  exit_reasons={res['diagnostics_exit_reasons']}")
    print("\n  NOTE: missing delisted names bias the STRATEGY optimistically; SPY is unbiased.")
    print("        Read 'strategy < SPY' as a robust conclusion.\n")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--years", type=int, default=5)
    ap.add_argument("--contrib", type=float, default=250.0)
    ap.add_argument("--json", type=str, default=None)
    args = ap.parse_args()

    res = run(years=args.years, contribution=args.contrib)
    _print_report(res)
    if args.json:
        with open(args.json, "w") as f:
            json.dump(res, f, indent=2, default=str)
        print(f"Wrote {args.json}")
