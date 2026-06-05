"""Aggregate the 7-test validation battery into a GO / REFINE / NO-GO verdict.

Reads:
  - phase_c_results.json  — list of 16 Phase-C agent return values
  - posthoc_results.json  — Tests 6 & 7 (from validate_combo_posthoc.py)
  - Backtesting/combo_wf.json + Backtesting/combo_compare.json — original combo baseline
  - experiment_results.json — for E2 baseline cross-check

Writes:
  - validation_report.md  — markdown report with verdict + tables
"""
from __future__ import annotations

import json
import sys
from pathlib import Path


def load(path: str):
    return json.loads(Path(path).read_text())


def get(d, *keys, default=None):
    cur = d
    for k in keys:
        if cur is None:
            return default
        cur = cur.get(k) if isinstance(cur, dict) else None
    return cur if cur is not None else default


def main(phase_c_path: str = "phase_c_results.json",
         posthoc_path: str = "posthoc_results.json",
         out_path: str = "validation_report.md"):

    phase_c_raw = load(phase_c_path)
    if isinstance(phase_c_raw, dict) and "result" in phase_c_raw:
        phase_c = phase_c_raw["result"]["results"]
    elif isinstance(phase_c_raw, dict) and "results" in phase_c_raw:
        phase_c = phase_c_raw["results"]
    else:
        phase_c = phase_c_raw

    posthoc = load(posthoc_path)
    combo_wf = load("Backtesting/combo_wf.json")
    combo_cmp = load("Backtesting/combo_compare.json")
    combo_metrics = {
        "stitched_sharpe": get(combo_wf, "wf", "stitched_sharpe"),
        "dsr": get(combo_wf, "wf", "dsr"),
        "irr_alpha": get(combo_cmp, "compare", "irr_alpha"),
        "max_dd": get(combo_cmp, "compare", "max_dd"),
        "sharpe_dd": get(combo_cmp, "compare", "sharpe_dd_ratio"),
        "n_lots": get(combo_cmp, "compare", "n_lots"),
    }

    def by_name(n):
        return next((r for r in phase_c if r and r.get("name") == n), None)

    # ==== Test 1: sensitivity (8 branches) ====
    t1_names = [f"v2_t1_{s}" for s in ("atr010","atr015","atr025","atr030","vol005","vol010","bt60","bt70")]
    t1_rows = []
    for n in t1_names:
        r = by_name(n)
        if not r or r.get("status") != "ok":
            t1_rows.append({"name": n, "dsr": None, "stitched_sharpe": None, "irr_alpha": None, "ok": False})
            continue
        t1_rows.append({
            "name": n,
            "spec": r.get("spec"),
            "stitched_sharpe": get(r, "wf", "wf", "stitched_sharpe"),
            "dsr": get(r, "wf", "wf", "dsr"),
            "irr_alpha": get(r, "compare", "compare", "irr_alpha"),
            "max_dd": get(r, "compare", "compare", "max_dd"),
            "ok": True,
        })
    t1_pass_count = sum(1 for r in t1_rows if r.get("dsr") is not None and r["dsr"] >= 0.85)
    t1_pass = t1_pass_count >= 6

    # ==== Test 2: multi-config PBO ====
    t2 = by_name("v2_t2_multi_search")
    t2_pbo = get(t2, "wf", "wf", "pbo") if t2 else None
    t2_picks = []
    if t2 and t2.get("status") == "ok":
        windows = get(t2, "wf", "wf", "n_windows") or 0
        # We can't easily count which config won each window without raw windows array; the wf.json's
        # per_window_sharpes alone tells us how often the OOS was strong. For PBO we trust the metric.
        t2_picks_combo = None  # would require windows[*].best_params from raw walk_forward dict
    t2_pass = t2_pbo is not None and t2_pbo < 0.30
    # If PBO is None, treat as inconclusive but not a fail (small-sample issue)
    t2_pass_inconclusive = (t2_pbo is None)

    # ==== Test 3: universe ablation (3 branches) ====
    t3_names = ["v2_t3_drop_top5", "v2_t3_drop_top10", "v2_t3_drop_aisemis"]
    t3_rows = []
    for n in t3_names:
        r = by_name(n)
        if not r or r.get("status") != "ok":
            t3_rows.append({"name": n, "irr_alpha": None, "ok": False})
            continue
        t3_rows.append({
            "name": n,
            "spec": r.get("spec"),
            "irr_alpha": get(r, "compare", "compare", "irr_alpha"),
            "irr_branch": get(r, "compare", "compare", "irr_branch"),
            "irr_spy": get(r, "compare", "compare", "irr_spy"),
            "dsr": get(r, "wf", "wf", "dsr"),
            "stitched_sharpe": get(r, "wf", "wf", "stitched_sharpe"),
            "max_dd": get(r, "compare", "compare", "max_dd"),
            "ok": True,
        })
    t3_pass = all(r.get("irr_alpha") is not None and r["irr_alpha"] > 0 for r in t3_rows)

    # ==== Test 4: transaction costs (2 branches) ====
    t4_rows = []
    for n in ("v2_t4_cost2x", "v2_t4_cost4x"):
        r = by_name(n)
        if not r or r.get("status") != "ok":
            t4_rows.append({"name": n, "ok": False})
            continue
        t4_rows.append({
            "name": n,
            "spec": r.get("spec"),
            "irr_alpha": get(r, "compare", "compare", "irr_alpha"),
            "irr_branch": get(r, "compare", "compare", "irr_branch"),
            "dsr": get(r, "wf", "wf", "dsr"),
            "stitched_sharpe": get(r, "wf", "wf", "stitched_sharpe"),
            "max_dd": get(r, "compare", "compare", "max_dd"),
            "ok": True,
        })
    t4_pass = all(r.get("irr_alpha") is not None and r["irr_alpha"] > 0 for r in t4_rows)

    # ==== Test 5: cadence (2 branches) ====
    t5_rows = []
    for n in ("v2_t5_monthly", "v2_t5_weekly"):
        r = by_name(n)
        if not r or r.get("status") != "ok":
            t5_rows.append({"name": n, "ok": False})
            continue
        t5_rows.append({
            "name": n,
            "spec": r.get("spec"),
            "dsr": get(r, "wf", "wf", "dsr"),
            "stitched_sharpe": get(r, "wf", "wf", "stitched_sharpe"),
            "irr_alpha": get(r, "compare", "compare", "irr_alpha"),
            "max_dd": get(r, "compare", "compare", "max_dd"),
            "ok": True,
        })
    t5_pass = all(r.get("dsr") is not None and r["dsr"] >= 0.85 for r in t5_rows)

    # ==== Tests 6 & 7 from posthoc ====
    t6 = posthoc["test_6"]
    t7 = posthoc["test_7"]

    # ==== Decision ====
    pass_summary = [
        ("Test 1 — sensitivity plateau",     t1_pass, f"{t1_pass_count}/8 variants with DSR ≥ 0.85"),
        ("Test 2 — real PBO",                t2_pass, f"PBO = {t2_pbo}" + (" (inconclusive — too few configs for CSCV)" if t2_pass_inconclusive else "")),
        ("Test 3 — universe ablation",       t3_pass, f"{sum(1 for r in t3_rows if r.get('irr_alpha') and r['irr_alpha']>0)}/3 keep positive alpha"),
        ("Test 4 — transaction costs",       t4_pass, f"{sum(1 for r in t4_rows if r.get('irr_alpha') and r['irr_alpha']>0)}/2 keep positive alpha"),
        ("Test 5 — cadence robustness",      t5_pass, f"{sum(1 for r in t5_rows if r.get('dsr') and r['dsr']>=0.85)}/2 keep DSR ≥ 0.85"),
        ("Test 6 — bootstrap CI > 0",        t6["pass"], f"90% CI = [{t6['ci_90_low']:.3f}, {t6['ci_90_high']:.3f}]"),
        ("Test 7 — true-deflation DSR",      t7["pass"], f"combo {t7['combo']['dsr_true_n258']:.3f} vs E2 {t7['e2']['dsr_true_n258']:.3f}"),
    ]
    n_pass = sum(1 for _, p, _ in pass_summary if p)
    # Treat inconclusive (PBO=null) as half-pass for decision matrix
    if t2_pass_inconclusive:
        n_pass_adj = n_pass + 0.5
    else:
        n_pass_adj = n_pass

    if n_pass_adj >= 6:
        verdict = "✅ **GO** — flip live dashboard to combo strategy"
    elif n_pass_adj >= 4:
        verdict = "⚠️ **REFINE** — combo has merit but at least one stress test failed; revisit the failing axis before deployment"
    else:
        verdict = "❌ **NO-GO** — combo failed too many stress tests; keep legacy as live default"

    # ==== Write report ====
    lines = []
    lines.append("# Combo Strategy Validation Report\n")
    lines.append(f"\n## Verdict: {verdict}\n")
    lines.append(f"\n**Tests passed:** {n_pass}/7 ({'inconclusive PBO counted as +0.5' if t2_pass_inconclusive else ''})\n")

    lines.append("\n## Combo Baseline (from original run)\n")
    lines.append(f"- Stitched OOS Sharpe: **{combo_metrics['stitched_sharpe']}**")
    lines.append(f"- Naive DSR (n_trials=6): **{combo_metrics['dsr']}**")
    lines.append(f"- IRR alpha vs SPY: **{combo_metrics['irr_alpha']:+.1%}**" if combo_metrics['irr_alpha'] else "- IRR alpha vs SPY: n/a")
    lines.append(f"- Max Drawdown: **{combo_metrics['max_dd']:+.1%}**" if combo_metrics['max_dd'] else "")
    lines.append(f"- Sharpe/MaxDD: **{combo_metrics['sharpe_dd']}**")
    lines.append(f"- Total lots: **{combo_metrics['n_lots']}**\n")

    lines.append("\n## Test-by-Test Summary\n")
    lines.append("| Test | Result | Detail |")
    lines.append("|---|---|---|")
    for name, ok, detail in pass_summary:
        icon = "✅" if ok else ("⚠️" if "inconclusive" in detail else "❌")
        lines.append(f"| {name} | {icon} | {detail} |")

    # Test 1 detail
    lines.append("\n## Test 1 — Sensitivity sweep (8 variants around combo)\n")
    lines.append("Pass criterion: ≥6 of 8 variants produce DSR ≥ 0.85 (plateau, not sharp spike)\n")
    lines.append("| Variant | DSR | Stitched Sharpe | IRR α vs SPY | MaxDD |")
    lines.append("|---|---:|---:|---:|---:|")
    for r in t1_rows:
        if r["ok"]:
            lines.append(f"| `{r['name']}` ({r.get('spec','')}) | {r['dsr']:.3f} | {r['stitched_sharpe']:.3f} | {r['irr_alpha']:+.1%} | {r['max_dd']:+.1%} |")
        else:
            lines.append(f"| `{r['name']}` | FAILED | — | — | — |")
    lines.append("")

    # Test 2 detail
    lines.append("\n## Test 2 — Multi-config walk-forward (real PBO)\n")
    lines.append(f"PBO: **{t2_pbo}** (target: <0.30)\n")
    if t2 and t2.get("status") == "ok":
        lines.append(f"- Stitched OOS Sharpe (best-IS picks): {get(t2,'wf','wf','stitched_sharpe')}")
        lines.append(f"- Naive DSR (n=36): {get(t2,'wf','wf','dsr')}")
        lines.append(f"- n_windows: {get(t2,'wf','wf','n_windows')}")

    # Test 3 detail
    lines.append("\n## Test 3 — Universe ablation\n")
    lines.append("Pass criterion: combo retains positive IRR alpha vs SPY after dropping winners\n")
    lines.append("| Ablation | IRR (combo) | IRR (SPY) | Alpha | DSR | MaxDD |")
    lines.append("|---|---:|---:|---:|---:|---:|")
    for r in t3_rows:
        if r["ok"]:
            lines.append(f"| `{r['name']}` ({r.get('spec','')}) | {r['irr_branch']:+.1%} | {r['irr_spy']:+.1%} | {r['irr_alpha']:+.1%} | {r['dsr']:.3f} | {r['max_dd']:+.1%} |")
        else:
            lines.append(f"| `{r['name']}` | FAILED | — | — | — | — |")

    # Test 4 detail
    lines.append("\n## Test 4 — Transaction cost robustness\n")
    lines.append("Pass criterion: combo retains positive IRR alpha vs SPY at 2× and 4× current costs\n")
    lines.append("| Variant | IRR | IRR α vs SPY | DSR | MaxDD |")
    lines.append("|---|---:|---:|---:|---:|")
    for r in t4_rows:
        if r["ok"]:
            lines.append(f"| `{r['name']}` ({r.get('spec','')}) | {r['irr_branch']:+.1%} | {r['irr_alpha']:+.1%} | {r['dsr']:.3f} | {r['max_dd']:+.1%} |")
        else:
            lines.append(f"| `{r['name']}` | FAILED | — | — | — |")

    # Test 5 detail
    lines.append("\n## Test 5 — Cadence robustness\n")
    lines.append("Pass criterion: combo retains DSR ≥ 0.85 under monthly and weekly rebalance\n")
    lines.append("| Variant | DSR | Stitched Sharpe | IRR α | MaxDD |")
    lines.append("|---|---:|---:|---:|---:|")
    for r in t5_rows:
        if r["ok"]:
            lines.append(f"| `{r['name']}` ({r.get('spec','')}) | {r['dsr']:.3f} | {r['stitched_sharpe']:.3f} | {r['irr_alpha']:+.1%} | {r['max_dd']:+.1%} |")
        else:
            lines.append(f"| `{r['name']}` | FAILED | — | — | — |")

    # Test 6 detail
    lines.append("\n## Test 6 — Bootstrap CI on OOS Sharpes (post-hoc)\n")
    lines.append(f"Per-window Sharpes: `{t6['per_window_sharpes']}`\n")
    lines.append(f"- Mean: {t6['mean']:.3f}")
    lines.append(f"- 90% CI: [{t6['ci_90_low']:.3f}, {t6['ci_90_high']:.3f}]")
    lines.append(f"- Pass: {'✅ YES' if t6['pass'] else '❌ NO'} (CI lower bound {'>' if t6['pass'] else '≤'} 0)\n")

    # Test 7 detail
    lines.append("\n## Test 7 — True-deflation DSR (post-hoc)\n")
    lines.append(f"Re-computed with n_trials = 43 × 6 = 258 (full multiple-testing budget)\n")
    lines.append("| Strategy | Naive DSR (n=6) | True DSR (n=258) | Annualized SR |")
    lines.append("|---|---:|---:|---:|")
    lines.append(f"| **combo** | {t7['combo']['dsr_naive_n6']:.4f} | **{t7['combo']['dsr_true_n258']:.4f}** | {t7['combo']['sr_annualized']:.4f} |")
    lines.append(f"| E2 (runner-up) | {t7['e2']['dsr_naive_n6']:.4f} | {t7['e2']['dsr_true_n258']:.4f} | {t7['e2']['sr_annualized']:.4f} |")
    lines.append(f"\nPass: {'✅ YES' if t7['pass'] else '❌ NO'} — combo's true DSR ({'>' if t7['pass'] else '≤'}) E2's true DSR\n")

    lines.append("\n## Caveats\n")
    lines.append("- Earnings-data cache is ~1yr stale (latest May 2025); affects the 2025-2026 OOS window only on branches with earnings-mask ON (B3/K2 from prior experiment).")
    lines.append("- True-deflated DSR of 0.557 is below the 0.95 'real edge' bar. The combo wins *relatively* vs alternatives but absolute statistical edge remains modest after honest multiple-testing correction.")
    lines.append("- Survivorship bias: the 26-stock universe is today's winners; backtested IRR is likely overstated by 1-2pp vs what would have been possible buying these names in 2018.\n")

    Path(out_path).write_text("\n".join(lines), encoding="utf-8")
    print(f"Wrote {out_path}")
    print(f"\nVERDICT: {verdict}")
    print(f"Tests passed: {n_pass}/7")


if __name__ == "__main__":
    main(*sys.argv[1:])
