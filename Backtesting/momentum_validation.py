"""Momentum ablation / cost-stress / regime validation runner.

Layers the momentum modules one at a time and reports whether each is additive — the
discipline the improved-thesis review demands (no single hero backtest number). Reuses the
cached OHLCV in .cache via data_loader, and the shared alphadip_quant momentum engine so
the validated score is the same one the dashboard serves.

Usage:
    python momentum_validation.py                 # full grid on the cached universe
    python momentum_validation.py --max-pos 5     # override concurrent slots
    python momentum_validation.py --json out.json # also dump machine-readable results

Survivorship: the cached universe is present-day names, so absolute returns are
survivor-biased. The grid is for RELATIVE comparison (does module X beat module X-1),
which the bias affects far less than the headline CAGR.
"""
from __future__ import annotations

import argparse
import json

import pandas as pd

from alphadip_quant import (
    MomentumConfig,
    MomentumExecConfig,
    compute_metrics,
    run_momentum_backtest,
)

import config
from data_loader import build_panels, fetch_data


# ── Ablation steps: each layers one more module onto the prior config ──────────────
def _ablation_configs() -> dict[str, MomentumConfig]:
    p1 = MomentumConfig.improved()                                   # price-only core rank
    p3 = MomentumConfig.improved(); p3.w_revision = 0.20             # + analyst revisions
    p4 = MomentumConfig.improved(); p4.w_revision = 0.20; p4.w_quality = 0.15; p4.w_valuation = 0.15
    return {
        "P0_legacy": MomentumConfig.legacy(),
        "P1_improved_price": p1,
        "P3_plus_revision": p3,
        "P4_plus_quality_valuation": p4,
    }


def _summarize(trades, equity_df, diag) -> dict:
    m = compute_metrics(trades, equity_df)
    return {
        "n_trades": diag["n_trades"],
        "cagr": m["cagr"],
        "sharpe_net": m["sharpe_net"],
        "max_drawdown": m["max_drawdown"],
        "win_rate": m["win_rate"],
        "expectancy": m["expectancy_per_trade"],
        "avg_holding_days": diag.get("avg_holding_days"),
        "turnover_ratio": diag.get("turnover_ratio"),
        "final_equity": m["final_equity"],
    }


def _slice_panels(panels: dict, start: str | None, end: str | None) -> dict:
    if not start and not end:
        return panels
    out = {}
    for tk, p in panels.items():
        df = p.df
        if start:
            df = df.loc[df.index >= pd.Timestamp(start)]
        if end:
            df = df.loc[df.index <= pd.Timestamp(end)]
        if len(df) < 300:
            continue
        spy = p.spy_close
        if spy is not None:
            if start:
                spy = spy.loc[spy.index >= pd.Timestamp(start)]
            if end:
                spy = spy.loc[spy.index <= pd.Timestamp(end)]
        out[tk] = type(p)(symbol=tk, df=df, spy_close=spy,
                          earnings_dates=p.earnings_dates, shares_out=p.shares_out)
    return out


def run(max_positions: int = 5) -> dict:
    data = fetch_data(config.UNIVERSE)
    panels = build_panels(data)
    print(f"\nUniverse: {len(panels)} names "
          f"(survivor-biased — relative comparison only)\n")

    base_exec = MomentumExecConfig(max_positions=max_positions)
    configs = _ablation_configs()

    # 1. Ablation grid (full sample).
    ablation = {}
    for name, cfg in configs.items():
        trades, eq, diag = run_momentum_backtest(panels, cfg, base_exec)
        ablation[name] = _summarize(trades, eq, diag)

    # 2. Cost stress on the best price-only config (P1).
    cost_stress = {}
    for bps in (0.0, 10.0, 25.0, 50.0):
        ex = MomentumExecConfig(max_positions=max_positions,
                                commission_bps=bps / 2, slippage_bps=bps / 2)
        trades, eq, diag = run_momentum_backtest(panels, configs["P1_improved_price"], ex)
        cost_stress[f"{int(bps)}bps_per_side_total"] = _summarize(trades, eq, diag)

    # 3. Regime splits (only windows the cached data actually covers).
    regimes = {
        "2022_drawdown": ("2022-01-01", "2022-12-31"),
        "2023_2024_recovery": ("2023-01-01", "2024-12-31"),
        "full_sample": (None, None),
    }
    regime_results = {}
    for label, (s, e) in regimes.items():
        sub = _slice_panels(panels, s, e)
        if not sub:
            regime_results[label] = {"note": "no data in window"}
            continue
        trades, eq, diag = run_momentum_backtest(sub, configs["P1_improved_price"], base_exec)
        regime_results[label] = _summarize(trades, eq, diag)

    return {"ablation": ablation, "cost_stress": cost_stress, "regimes": regime_results}


def _print_table(title: str, rows: dict) -> None:
    print(f"=== {title} ===")
    cols = ["cagr", "sharpe_net", "max_drawdown", "win_rate", "n_trades",
            "avg_holding_days", "turnover_ratio", "final_equity"]
    header = f"{'config':<28}" + "".join(f"{c:>16}" for c in cols)
    print(header)
    print("-" * len(header))
    for name, r in rows.items():
        if "note" in r:
            print(f"{name:<28}{r['note']}")
            continue
        line = f"{name:<28}" + "".join(f"{str(r.get(c)):>16}" for c in cols)
        print(line)
    print()


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--max-pos", type=int, default=5)
    ap.add_argument("--json", type=str, default=None)
    args = ap.parse_args()

    results = run(max_positions=args.max_pos)
    _print_table("Ablation grid (full sample)", results["ablation"])
    _print_table("Cost stress (P1 improved)", results["cost_stress"])
    _print_table("Regime splits (P1 improved)", results["regimes"])

    if args.json:
        with open(args.json, "w") as f:
            json.dump(results, f, indent=2, default=str)
        print(f"Wrote {args.json}")
