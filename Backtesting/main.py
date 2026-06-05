"""AlphaDip Backtesting — CLI entry point (rebuilt).

Runs the signal-based backtest (scoring via the shared alphadip_quant engine) and an
optional walk-forward validation with Deflated Sharpe Ratio + PBO.

    python main.py                 # single-pass backtest, improved profile
    python main.py --profile legacy
    python main.py --walk-forward  # rolling OOS validation (legacy vs improved variants)
    python main.py --offline       # use only cached parquet (no yfinance calls)
"""
from __future__ import annotations

import argparse
import glob
import json
import os
import sys
from pathlib import Path
from statistics import pstdev

# Prefer the worktree-local alphadip_quant package over any pip-installed copy. This
# lets the multi-branch experiment harness fan out parallel agents in separate git
# worktrees, each with its own modified quant/src/, without polluting a global env.
_QUANT_SRC = Path(__file__).resolve().parent.parent / "quant" / "src"
if _QUANT_SRC.exists() and str(_QUANT_SRC) not in sys.path:
    sys.path.insert(0, str(_QUANT_SRC))

# Windows consoles default to cp1252, which can't encode the status glyphs (→ ✓ ⏳) used
# in progress output — force UTF-8 so runs don't crash when stdout is redirected.
if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")
    sys.stderr.reconfigure(encoding="utf-8")

import pandas as pd

import config
from alphadip_quant import ScoreConfig, build_panel
from data_loader import CACHE_DIR, build_panels, fetch_data
from engine import ExecConfig, run_backtest
from metrics import compute_bh_metrics, compute_metrics, spy_buy_and_hold
from validation import walk_forward


def _load_offline() -> dict:
    """Build panels purely from cached parquet (no network)."""
    files = [f for f in glob.glob(os.path.join(CACHE_DIR, "*.parquet")) if ".earnings" not in f]
    data = {os.path.basename(f).replace(".parquet", ""): pd.read_parquet(f) for f in files}
    spy = data.get(config.BENCHMARK)
    panels = {}
    for tk, df in data.items():
        if tk == config.BENCHMARK:
            continue
        panels[tk] = build_panel(tk, df, spy_close=spy["close"] if spy is not None else None)
    return panels


def _print_metrics(title: str, m: dict) -> None:
    print("=" * 64)
    print(f"  {title}")
    print("=" * 64)
    print(f"  Trades            : {m['n_trades']}  (>=30 floor: {'OK' if m['trade_count_ok'] else 'TOO FEW'})")
    print(f"  Win rate          : {m['win_rate']:.1%}")
    print(f"  Expectancy/trade  : {m['expectancy_per_trade']:+.2%}")
    print(f"  Avg win / loss    : {m['avg_winner']:+.2%} / {m['avg_loser']:+.2%}")
    print(f"  Profit factor     : gross {m['profit_factor_gross']}  net {m['profit_factor_net']}")
    print(f"  P&L  gross / net  : ${m['total_pnl_gross']:,.0f} / ${m['total_pnl_net']:,.0f}  (costs ${m['total_costs']:,.0f})")
    print(f"  Sharpe (net, ann) : {m['sharpe_net']}")
    print(f"  Max drawdown      : {m['max_drawdown']:.1%}")
    print(f"  CAGR              : {m['cagr']:.1%}")
    print(f"  Final equity      : ${m['final_equity']:,.0f}")
    print("=" * 64)


def _spy_close(panels: dict):
    """Recover the raw SPY close series from any panel's aligned spy_close sidecar."""
    for p in panels.values():
        if getattr(p, "spy_close", None) is not None and not p.spy_close.empty:
            return p.spy_close.dropna()
    return None


def _fmt_pct(v) -> str:
    return f"{v:+.1%}" if v is not None else "n/a"


def _print_bh_metrics(title: str, m: dict, bench: dict | None = None) -> None:
    print("=" * 64)
    print(f"  {title}  (long-term, no sell logic)")
    print("=" * 64)
    print(f"  Lots bought        : {m['n_lots']}  across {m['n_names']} names")
    print(f"  Contributed        : ${m['contributed']:,.0f}")
    print(f"  Final equity       : ${m['final_equity']:,.0f}")
    print(f"  Total gain         : ${m['total_gain']:,.0f}")
    print(f"  Return on contrib  : {_fmt_pct(m['total_return_on_contrib'])}")
    print(f"  Lots in profit     : {m['pct_lots_up']:.0%}")
    print(f"  Sharpe (net, ann)  : {m['sharpe_net']}")
    print(f"  Max drawdown       : {_fmt_pct(m['max_drawdown'])}")
    print(f"  CAGR (equity)      : {_fmt_pct(m['cagr'])}")
    print(f"  IRR (money-weighted): {_fmt_pct(m.get('irr'))}")
    print(f"  Costs              : ${m['total_costs']:,.0f}")
    if bench:
        print("  " + "-" * 60)
        print("  SPY buy & hold (same $, same dates):")
        print(f"    Final equity     : ${bench['final_equity']:,.0f}")
        print(f"    Return on contrib: {_fmt_pct(bench['total_return_on_contrib'])}")
        print(f"    CAGR             : {_fmt_pct(bench['cagr'])}")
        print(f"    IRR              : {_fmt_pct(bench.get('irr'))}")
        print(f"    Max drawdown     : {_fmt_pct(bench['max_drawdown'])}")
        alpha = m["total_return_on_contrib"] - bench["total_return_on_contrib"]
        print(f"    --> Strategy alpha vs SPY: {_fmt_pct(alpha)}")
    print("=" * 64)


def _print_compare(legacy: dict, improved: dict, bench: dict) -> None:
    def row(label, lv, iv, bv):
        print(f"  {label:<22}{lv:>14}{iv:>14}{bv:>14}")

    def pct(v):
        return f"{v:+.1%}" if v is not None else "n/a"

    def dollar(v):
        return f"${v:,.0f}" if v is not None else "n/a"

    print("=" * 68)
    print("  STRATEGY COMPARISON  (buy & hold, $/window, same dates)")
    print("=" * 68)
    print(f"  {'':<22}{'LEGACY':>14}{'IMPROVED':>14}{'SPY':>14}")
    print("  " + "-" * 64)
    row("Contributed", dollar(legacy["contributed"]), dollar(improved["contributed"]),
        dollar(bench.get("contributed")))
    row("Final equity", dollar(legacy["final_equity"]), dollar(improved["final_equity"]),
        dollar(bench.get("final_equity")))
    row("Return on contrib", pct(legacy["total_return_on_contrib"]),
        pct(improved["total_return_on_contrib"]), pct(bench.get("total_return_on_contrib")))
    row("IRR (money-weighted)", pct(legacy.get("irr")), pct(improved.get("irr")),
        pct(bench.get("irr")))
    row("CAGR (equity)", pct(legacy["cagr"]), pct(improved["cagr"]), pct(bench.get("cagr")))
    row("Max drawdown", pct(legacy["max_drawdown"]), pct(improved["max_drawdown"]),
        pct(bench.get("max_drawdown")))
    row("Sharpe (net, ann)", f"{legacy['sharpe_net']}", f"{improved['sharpe_net']}", "—")
    row("Lots / names", f"{legacy['n_lots']}/{legacy['n_names']}",
        f"{improved['n_lots']}/{improved['n_names']}", "—")
    row("Lots in profit", f"{legacy['pct_lots_up']:.0%}", f"{improved['pct_lots_up']:.0%}", "—")
    print("  " + "-" * 64)
    if bench.get("irr") is not None:
        l_a = (legacy.get("irr") or 0) - bench["irr"]
        i_a = (improved.get("irr") or 0) - bench["irr"]
        row("IRR alpha vs SPY", pct(l_a), pct(i_a), "—")
    print("=" * 68)


def _search_space() -> list[ScoreConfig]:
    space = [ScoreConfig.legacy()]
    for bt in (55, 60, 65):
        for w in [(0.30, 0.30, 0.25, 0.15), (0.25, 0.35, 0.25, 0.15), (0.35, 0.25, 0.25, 0.15)]:
            c = ScoreConfig.improved()
            c.buy_threshold = bt
            c.w_ibs, c.w_rsi2, c.w_atr_dist, c.w_range = w
            space.append(c)
    return space


def _resolve_config(name: str) -> ScoreConfig:
    """Resolve a profile name to a ScoreConfig instance. Supports the two built-ins
    (legacy/improved) plus any classmethod registered on ScoreConfig (e.g. exp_A1)."""
    fn = getattr(ScoreConfig, name, None)
    if fn is None or not callable(fn):
        raise SystemExit(
            f"Unknown profile/config name: {name!r}. "
            f"Add a classmethod ScoreConfig.{name}() in score.py."
        )
    cfg = fn()
    if not isinstance(cfg, ScoreConfig):
        raise SystemExit(f"ScoreConfig.{name}() did not return a ScoreConfig.")
    return cfg


def _wf_json_payload(branch: str, res: dict) -> dict:
    """Pack walk_forward() output into the machine-readable schema. Adds per-window
    aggregates (Sharpe series, trade-count series, Sharpe std) needed for ranking."""
    per_sharpes = [w["oos_metrics"]["sharpe_net"] for w in res.get("windows", [])]
    per_trades = [w["oos_metrics"]["n_trades"] for w in res.get("windows", [])]
    per_cagrs = [w["oos_metrics"]["cagr"] for w in res.get("windows", [])]
    sharpe_std = round(pstdev(per_sharpes), 4) if len(per_sharpes) >= 2 else 0.0
    dsr = res.get("deflated_sharpe", {}) or {}
    pbo = res.get("pbo", {}) or {}
    return {
        "mode": "walk_forward",
        "branch": branch,
        "wf": {
            "stitched_sharpe": res.get("oos_sharpe"),
            "dsr": dsr.get("dsr"),
            "ann_sr": dsr.get("sr"),
            "pbo": pbo.get("pbo"),
            "n_windows": res.get("n_windows"),
            "n_trials": res.get("n_trials"),
            "per_window_sharpes": per_sharpes,
            "per_window_sharpe_std": sharpe_std,
            "per_window_trade_counts": per_trades,
            "per_window_cagrs": per_cagrs,
        },
    }


def _compare_json_payload(branch: str, metrics: dict, bench: dict) -> dict:
    """Pack a single-config compare-mode run into JSON. The "branch" metrics are the
    config under test; SPY is the benchmark."""
    irr_branch = metrics.get("irr")
    irr_spy = bench.get("irr") if bench else None
    max_dd = metrics.get("max_drawdown") or 0.0
    sharpe = metrics.get("sharpe_net") or 0.0
    sharpe_dd = (sharpe / abs(max_dd)) if max_dd else None
    return {
        "mode": "compare",
        "branch": branch,
        "compare": {
            "irr_branch": irr_branch,
            "irr_spy": irr_spy,
            "irr_alpha": (irr_branch - irr_spy) if (irr_branch is not None and irr_spy is not None) else None,
            "cagr_branch": metrics.get("cagr"),
            "cagr_spy": bench.get("cagr") if bench else None,
            "sharpe": sharpe,
            "max_dd": max_dd,
            "sharpe_dd_ratio": round(sharpe_dd, 3) if sharpe_dd is not None else None,
            "final_equity": metrics.get("final_equity"),
            "contributed": metrics.get("contributed"),
            "total_return_on_contrib": metrics.get("total_return_on_contrib"),
            "n_lots": metrics.get("n_lots"),
            "n_names": metrics.get("n_names"),
            "pct_lots_up": metrics.get("pct_lots_up"),
            "total_costs": metrics.get("total_costs"),
        },
    }


def _write_json(path: str, payload: dict) -> None:
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(payload, fh, indent=2, default=str)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--profile", default="improved",
                    help="ScoreConfig classmethod name. Built-ins: legacy, improved. "
                         "Experiment branches register their own (e.g. exp_A1).")
    ap.add_argument("--compare", action="store_true",
                    help="Run legacy + improved side by side vs SPY benchmark.")
    ap.add_argument("--walk-forward", action="store_true")
    ap.add_argument("--offline", action="store_true")
    ap.add_argument("--max-positions", type=int, default=5)
    ap.add_argument("--holding-days", type=int, default=10)
    ap.add_argument("--json-out", default=None,
                    help="Emit machine-readable JSON results to PATH. Schema depends "
                         "on mode (walk_forward or compare).")
    ap.add_argument("--branch", default=os.environ.get("EXP_BRANCH", "unnamed"),
                    help="Branch identifier embedded in the JSON output.")
    # Validation-battery overrides (for friction/cadence robustness tests).
    ap.add_argument("--commission-bps", type=float, default=None,
                    help="Override ExecConfig.commission_bps (default 1.0).")
    ap.add_argument("--slippage-bps", type=float, default=None,
                    help="Override ExecConfig.slippage_bps (default 5.0).")
    ap.add_argument("--rebalance", default=None,
                    help="Override ExecConfig.rebalance: weekly | biweekly | custom_weeks.")
    ap.add_argument("--contribution-per-window", type=float, default=None,
                    help="Override ExecConfig.contribution_per_window (default 250.0).")
    ap.add_argument("--week-starts", default=None,
                    help="Comma-separated day-of-month thresholds for --rebalance=custom_weeks.")
    args = ap.parse_args()

    print("Loading data ...")
    if args.offline:
        panels = _load_offline()
    else:
        # In compare mode the improved profile needs earnings/shares, so always fetch them.
        need_extras = args.compare or args.profile != "legacy"
        data = fetch_data(config.UNIVERSE)
        panels = build_panels(data, config.BENCHMARK,
                              with_earnings=need_extras,
                              with_shares=need_extras)
    print(f"  {len(panels)} panels: {', '.join(list(panels)[:8])}{' ...' if len(panels) > 8 else ''}")

    exec_cfg = ExecConfig(max_positions=args.max_positions, holding_days=args.holding_days)
    # Validation-battery overrides — applied only if flag was supplied.
    if args.commission_bps is not None:
        exec_cfg.commission_bps = args.commission_bps
    if args.slippage_bps is not None:
        exec_cfg.slippage_bps = args.slippage_bps
    if args.rebalance is not None:
        exec_cfg.rebalance = args.rebalance
    if args.contribution_per_window is not None:
        exec_cfg.contribution_per_window = args.contribution_per_window
    if args.week_starts is not None:
        try:
            starts = tuple(int(x.strip()) for x in args.week_starts.split(",") if x.strip())
            exec_cfg.week_starts = starts
        except ValueError as e:
            raise SystemExit(f"Bad --week-starts (expected comma-separated ints): {e}")

    if args.walk_forward:
        print("\nRunning walk-forward validation (this runs the full search per window) ...")
        res = walk_forward(panels, _search_space(), exec_cfg,
                           is_years=2, oos_years=1, step_years=1)
        print("\n" + "=" * 64)
        print("  WALK-FORWARD (OUT-OF-SAMPLE) VALIDATION")
        print("=" * 64)
        print(f"  Windows           : {res['n_windows']}")
        print(f"  Trials (deflate by): {res['n_trials']}")
        print(f"  Stitched OOS Sharpe: {res['oos_sharpe']}")
        dsr = res.get("deflated_sharpe", {})
        print(f"  Deflated Sharpe    : {dsr.get('dsr')}  (>0.95 = real edge; ann SR {dsr.get('sr')})")
        print(f"  PBO                : {res['pbo'].get('pbo')}  (<0.5 good; lower = less overfit)")
        print("  ── per OOS window ──")
        for w in res["windows"]:
            bp = w["best_params"]
            om = w["oos_metrics"]
            print(f"   {w['oos_start'].date()}→{w['oos_end'].date()}  "
                  f"pick={bp['profile']}/bt{bp['buy_threshold']}  "
                  f"IS={w['is_metric']}  OOS: trades={om['n_trades']} sharpe={om['sharpe_net']} cagr={om['cagr']:.1%}")
        print("=" * 64)
        if args.json_out:
            _write_json(args.json_out, _wf_json_payload(args.branch, res))
            print(f"  [json] wrote {args.json_out}")
        return

    if args.compare:
        spy_close = _spy_close(panels)

        def _run(cfg):
            tr, eq, dg = run_backtest(panels, cfg, exec_cfg)
            contribs = dg.get("contributions") or []
            m = compute_bh_metrics(tr, eq, dg.get("contributed") or 0.0, contribs)
            return m, eq, contribs

        print("\nRunning legacy ...")
        legacy_m, legacy_eq, contribs = _run(ScoreConfig.legacy())
        print("Running improved ...")
        improved_m, _, _ = _run(ScoreConfig.improved())

        bench = {}
        if spy_close is not None and not legacy_eq.empty:
            bench = spy_buy_and_hold(contribs, spy_close,
                                     pd.DatetimeIndex(legacy_eq["date"]),
                                     exec_cfg.commission_bps, exec_cfg.slippage_bps)
        _print_compare(legacy_m, improved_m, bench)
        print("  NOTE: yfinance fundamentals (earnings/shares) are not point-in-time; "
              "backtest may carry survivorship/restatement bias.")
        if args.json_out:
            # In compare mode, emit Legacy metrics as the primary "branch" payload.
            # Use _compare_json_payload schema; downstream tooling reads from here.
            _write_json(args.json_out, _compare_json_payload(args.branch, legacy_m, bench))
            print(f"  [json] wrote {args.json_out}")
        return

    cfg = _resolve_config(args.profile)
    print(f"\nRunning single-pass backtest (profile={cfg.profile}) ...")
    trades, equity_df, diag = run_backtest(panels, cfg, exec_cfg)
    print()
    if exec_cfg.buy_and_hold:
        contribs = diag.get("contributions") or []
        m = compute_bh_metrics(trades, equity_df, diag.get("contributed") or 0.0, contribs)
        # SPY buy-and-hold benchmark: same dollars, same dates, into SPY.
        spy_close = _spy_close(panels)
        bench = {}
        if spy_close is not None and not equity_df.empty:
            bench = spy_buy_and_hold(contribs, spy_close,
                                     pd.DatetimeIndex(equity_df["date"]),
                                     exec_cfg.commission_bps, exec_cfg.slippage_bps)
        _print_bh_metrics(f"BUY & HOLD — {cfg.profile.upper()}", m, bench)
        if args.json_out:
            _write_json(args.json_out, _compare_json_payload(args.branch, m, bench))
            print(f"  [json] wrote {args.json_out}")
    else:
        m = compute_metrics(trades, equity_df)
        _print_metrics(f"BACKTEST — {cfg.profile.upper()}", m)
        if not m["trade_count_ok"]:
            print("  NOTE: trade count below ~30 — metrics are statistically unreliable.")
    print("  NOTE: yfinance fundamentals (earnings/shares) are not point-in-time; "
          "backtest may carry survivorship/restatement bias.")


if __name__ == "__main__":
    main()
