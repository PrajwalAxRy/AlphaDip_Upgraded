"""Aggregate the 42-branch experiment results into a defensible ranking.

Reads `experiment_results.json` (a list of agent return values written by
the workflow), computes Pareto frontier + composite score + bootstrap CIs
and Group-K feature attribution, then writes a markdown report.

Run AFTER the workflow completes; pass the results JSON path on stdin or
as argv[1].
"""
from __future__ import annotations

import json
import math
import random
import statistics
import sys
from pathlib import Path
from typing import Any


def load_results(path: str) -> list[dict]:
    with open(path, "r", encoding="utf-8") as fh:
        data = json.load(fh)
    if isinstance(data, dict) and "results" in data:
        return data["results"]
    return data


def extract_metrics(results: list[dict]) -> list[dict]:
    rows = []
    for r in results:
        if not r or r.get("status") != "ok":
            continue
        wf = (r.get("wf") or {}).get("wf") or {}
        cmp_ = (r.get("compare") or {}).get("compare") or {}
        sharpe_dd = cmp_.get("sharpe_dd_ratio")
        stitched = wf.get("stitched_sharpe") or 0.0
        rows.append({
            "name": r.get("name"),
            "branch": r.get("branch"),
            "group": r.get("group"),
            "spec": r.get("spec"),
            "stitched_sharpe": float(stitched or 0.0),
            "dsr": float(wf.get("dsr") or 0.0),
            "pbo": float(wf.get("pbo") or 0.5),
            "ann_sr": float(wf.get("ann_sr") or 0.0),
            "per_window_sharpe_std": float(wf.get("per_window_sharpe_std") or 0.0),
            "per_window_sharpes": wf.get("per_window_sharpes") or [],
            "n_windows": wf.get("n_windows") or 0,
            "trade_count_avg": (
                sum(wf.get("per_window_trade_counts") or [0]) / max(1, wf.get("n_windows") or 1)
            ),
            "irr_branch": float(cmp_.get("irr_branch") or 0.0),
            "irr_spy": float(cmp_.get("irr_spy") or 0.0),
            "irr_alpha": float(cmp_.get("irr_alpha") or 0.0),
            "max_dd": float(cmp_.get("max_dd") or 0.0),
            "sharpe": float(cmp_.get("sharpe") or 0.0),
            "sharpe_dd_ratio": float(sharpe_dd or 0.0),
            "n_lots": cmp_.get("n_lots") or 0,
            "pct_lots_up": float(cmp_.get("pct_lots_up") or 0.0),
            "notes": r.get("notes") or "",
        })
    return rows


def zscore(values: list[float]) -> list[float]:
    if not values:
        return []
    mu = statistics.fmean(values)
    sd = statistics.pstdev(values) or 1.0
    return [(v - mu) / sd for v in values]


def composite_score(rows: list[dict]) -> None:
    """Compute composite robustness score in place. Higher = more robust.
    Branches with effectively-failed walk-forward (DSR exactly 0 or
    trade_count_avg < 5) get a hard penalty so they cannot win on
    single-pass metrics alone."""
    dsr_z = zscore([r["dsr"] for r in rows])
    sdd_z = zscore([r["sharpe_dd_ratio"] for r in rows])
    irr_alpha_z = zscore([r["irr_alpha"] for r in rows])
    inv_std = [1.0 / max(0.05, r["per_window_sharpe_std"]) for r in rows]
    inv_std_z = zscore(inv_std)
    for r, a, b, c, d in zip(rows, dsr_z, sdd_z, irr_alpha_z, inv_std_z):
        r["composite"] = 0.4 * a + 0.3 * b + 0.2 * c + 0.1 * d
        # Hard penalty: walk-forward must have actually validated the strategy.
        # DSR=0 or thin OOS trade count means the WF run failed to discriminate.
        if r["dsr"] <= 0.01 or r["trade_count_avg"] < 5.0:
            r["composite"] -= 2.0
            r["wf_failed"] = True
        else:
            r["wf_failed"] = False


def pareto_frontier(rows: list[dict], x_key="dsr", y_key="sharpe_dd_ratio") -> list[dict]:
    """Return rows on the Pareto frontier (maximize both x and y)."""
    frontier = []
    for r in rows:
        dominated = False
        for s in rows:
            if r is s:
                continue
            if s[x_key] >= r[x_key] and s[y_key] >= r[y_key] and \
               (s[x_key] > r[x_key] or s[y_key] > r[y_key]):
                dominated = True
                break
        if not dominated:
            frontier.append(r)
    return frontier


def bootstrap_ci(per_window: list[float], n_boot: int = 1000, alpha: float = 0.1) -> tuple[float, float]:
    """Compute (lo, hi) percentile CI for stitched Sharpe by resampling per-window
    Sharpes. Uses naive percentile bootstrap on the mean."""
    if not per_window or len(per_window) < 2:
        return (0.0, 0.0)
    rng = random.Random(42)
    means = []
    for _ in range(n_boot):
        sample = [per_window[rng.randint(0, len(per_window) - 1)] for _ in per_window]
        means.append(statistics.fmean(sample))
    means.sort()
    lo_i = int(len(means) * alpha / 2)
    hi_i = int(len(means) * (1 - alpha / 2)) - 1
    return (means[lo_i], means[hi_i])


def group_k_attribution(rows: list[dict]) -> list[dict]:
    """For each feature ablated in Group K (K1-K8), compute:
       - marginal_at_high_complexity = K0.sharpe - K{i}.sharpe
    And for Group E (E1-E4) and B (B2-B7), compute marginal at low complexity.

    Returns list of feature dicts with both marginals.
    """
    by_name = {r["name"]: r for r in rows}
    K0 = by_name.get("exp_K0_kitchen_sink")
    A0 = by_name.get("exp_A0_legacy_baseline")
    B1 = by_name.get("exp_B1_improved_baseline")  # improved baseline (no stoch)

    features = [
        # (feature_name, E-style branch (add to legacy), K-style branch (remove from K0))
        ("PTH taper",          None,                            "exp_K1_K0_minus_pth"),
        ("Earnings mask",      None,                            "exp_K2_K0_minus_earnings"),
        ("Trend filter (200)", "exp_E4_legacy_200ma_gate",      "exp_K3_K0_minus_trend"),
        ("Vol regime",         None,                            "exp_K4_K0_minus_volregime"),
        ("Volume gate",        None,                            "exp_K5_K0_minus_volgate"),
        ("SPY residual",       "exp_E1_legacy_plus_spyres",     "exp_K6_K0_minus_spyres"),
        ("ATR distance",       "exp_E2_legacy_plus_atr",        None),
        ("Required pullback",  "exp_E3_legacy_required_pullback", None),
        ("IBS factor",         None,                            "exp_K7_K0_minus_ibs"),
        ("RSI2 factor",        None,                            "exp_K8_K0_minus_rsi2"),
    ]
    out = []
    for feat, e_name, k_name in features:
        e_marginal = None
        if e_name and A0 and (er := by_name.get(e_name)):
            e_marginal = er["stitched_sharpe"] - A0["stitched_sharpe"]
        k_marginal = None
        if k_name and K0 and (kr := by_name.get(k_name)):
            k_marginal = K0["stitched_sharpe"] - kr["stitched_sharpe"]
        verdict = "—"
        if e_marginal is not None and k_marginal is not None:
            if e_marginal > 0 and k_marginal > 0:
                verdict = "✓ REAL VALUE — recommend keeping"
            elif e_marginal < 0 and k_marginal < 0:
                verdict = "✗ DEAD WEIGHT — recommend removing"
            else:
                verdict = "⚠ INTERACTS — context-dependent"
        elif e_marginal is not None:
            verdict = "✓ ADDS VALUE" if e_marginal > 0 else "✗ HURTS" if e_marginal < 0 else "neutral"
        elif k_marginal is not None:
            verdict = "✓ ADDS VALUE" if k_marginal > 0 else "✗ HURTS" if k_marginal < 0 else "neutral"
        out.append({
            "feature": feat,
            "e_marginal": e_marginal,
            "k_marginal": k_marginal,
            "verdict": verdict,
        })
    return out


def write_report(rows: list[dict], out_path: str) -> None:
    if not rows:
        Path(out_path).write_text("# Experiment Report\n\nNo OK results to aggregate.", encoding="utf-8")
        return
    composite_score(rows)
    rows.sort(key=lambda r: r["composite"], reverse=True)
    # Pareto frontier: restrict to branches with valid WF (DSR > 0.01 and enough trades).
    valid = [r for r in rows if not r.get("wf_failed", False)]
    pareto = pareto_frontier(valid)
    pareto_names = {p["name"] for p in pareto}
    n_failed = sum(1 for r in rows if r.get("wf_failed"))
    k_attr = group_k_attribution(rows)
    A0 = next((r for r in rows if r["name"] == "exp_A0_legacy_baseline"), None)

    lines = []
    lines.append("# Multi-Branch Backtest Experiment — Final Report\n")
    lines.append(f"\n**Branches evaluated:** {len(rows)}  |  **WF-validated:** {len(rows) - n_failed}  |  **Pareto-optimal:** {len(pareto)}")
    if n_failed:
        lines.append(f"\n*{n_failed} branches had failed walk-forward (DSR=0 or <5 OOS trades/window). They are penalized -2.0 on composite and excluded from the Pareto frontier — see the full table for diagnostics.*")
    if A0:
        lines.append(f"\n**Baseline (A0 legacy):** stitched-Sharpe={A0['stitched_sharpe']:.3f}, "
                     f"DSR={A0['dsr']:.3f}, IRR={A0['irr_branch']:+.1%}, "
                     f"MaxDD={A0['max_dd']:+.1%}\n")

    # Winner
    winner = rows[0]
    lines.append(f"\n## Winner: `{winner['name']}`\n")
    lines.append(f"**Spec:** {winner['spec']}")
    lines.append(f"\n**Composite score:** {winner['composite']:+.3f}")
    lines.append(f"\n**Group:** {winner['group']}")
    lines.append(f"\nKey metrics:")
    lines.append(f"- Stitched OOS Sharpe: **{winner['stitched_sharpe']:.3f}**")
    lines.append(f"- DSR: {winner['dsr']:.3f}")
    lines.append(f"- PBO: {winner['pbo']:.3f}")
    lines.append(f"- Sharpe/MaxDD: {winner['sharpe_dd_ratio']:.3f}")
    lines.append(f"- IRR alpha vs SPY: {winner['irr_alpha']:+.1%}")
    lines.append(f"- Max drawdown: {winner['max_dd']:+.1%}")
    lines.append(f"- Per-window Sharpe std (lower=more stable): {winner['per_window_sharpe_std']:.3f}")
    lines.append(f"- Pareto frontier: {'YES' if winner['name'] in pareto_names else 'NO'}\n")

    # Top 10 table
    lines.append("\n## Top 10 by Composite Score\n")
    lines.append("| Rank | Branch | Group | Composite | Stitched Sharpe | DSR | PBO | IRR α | MaxDD | Sharpe/DD | Pareto |")
    lines.append("|---|---|---|---:|---:|---:|---:|---:|---:|---:|---|")
    for i, r in enumerate(rows[:10], 1):
        pareto_flag = "★" if r["name"] in pareto_names else ""
        lines.append(
            f"| {i} | `{r['name']}` | {r['group']} | {r['composite']:+.3f} | "
            f"{r['stitched_sharpe']:.3f} | {r['dsr']:.3f} | {r['pbo']:.3f} | "
            f"{r['irr_alpha']:+.1%} | {r['max_dd']:+.1%} | {r['sharpe_dd_ratio']:.2f} | {pareto_flag} |"
        )
    lines.append("")

    # Pareto frontier
    lines.append("\n## Pareto Frontier (DSR vs Sharpe/MaxDD)\n")
    lines.append("Non-dominated set — no other branch beats these on BOTH axes simultaneously.\n")
    lines.append("| Branch | Group | DSR | Sharpe/MaxDD | IRR | MaxDD |")
    lines.append("|---|---|---:|---:|---:|---:|")
    for r in sorted(pareto, key=lambda x: -x["composite"]):
        lines.append(
            f"| `{r['name']}` | {r['group']} | {r['dsr']:.3f} | {r['sharpe_dd_ratio']:.2f} | "
            f"{r['irr_branch']:+.1%} | {r['max_dd']:+.1%} |"
        )
    lines.append("")

    # Bootstrap CI for top 5
    lines.append("\n## Bootstrap 90% CIs for Top 5 (per-window Sharpe resample, n=1000)\n")
    lines.append("If CI of #1 overlaps #2-5, prefer the simpler config (Occam).\n")
    lines.append("| Branch | Mean per-window Sharpe | 90% CI |")
    lines.append("|---|---:|---|")
    for r in rows[:5]:
        pw = r["per_window_sharpes"]
        if len(pw) >= 2:
            lo, hi = bootstrap_ci(pw)
            mean = statistics.fmean(pw)
            lines.append(f"| `{r['name']}` | {mean:.3f} | [{lo:.3f}, {hi:.3f}] |")
        else:
            lines.append(f"| `{r['name']}` | insufficient windows | — |")
    lines.append("")

    # Feature attribution
    lines.append("\n## Feature Attribution (Group K + Group E)\n")
    lines.append("For each feature, marginal value at low complexity (added to legacy baseline) vs "
                 "high complexity (removed from kitchen-sink K0). Agreement on sign = robust verdict.\n")
    lines.append("| Feature | Add-to-Legacy Δ | Remove-from-K0 Δ | Verdict |")
    lines.append("|---|---:|---:|---|")
    for f in k_attr:
        e = f"{f['e_marginal']:+.3f}" if f['e_marginal'] is not None else "—"
        k = f"{f['k_marginal']:+.3f}" if f['k_marginal'] is not None else "—"
        lines.append(f"| {f['feature']} | {e} | {k} | {f['verdict']} |")
    lines.append("")

    # Full results table
    lines.append("\n## Full Results (all branches, sorted by composite)\n")
    lines.append("| Branch | Group | Composite | Sharpe | DSR | IRR α | MaxDD | Trades/win | Notes |")
    lines.append("|---|---|---:|---:|---:|---:|---:|---|---|")
    for r in rows:
        trades = f"{int(r['trade_count_avg'])}/{r['pct_lots_up']:.0%}"
        lines.append(
            f"| `{r['name']}` | {r['group']} | {r['composite']:+.3f} | "
            f"{r['stitched_sharpe']:.3f} | {r['dsr']:.3f} | {r['irr_alpha']:+.1%} | "
            f"{r['max_dd']:+.1%} | {trades} | {r['notes']} |"
        )
    lines.append("")

    Path(out_path).write_text("\n".join(lines), encoding="utf-8")
    print(f"Wrote {out_path}")


def main():
    src = sys.argv[1] if len(sys.argv) > 1 else "experiment_results.json"
    out = sys.argv[2] if len(sys.argv) > 2 else "experiment_report.md"
    results = load_results(src)
    rows = extract_metrics(results)
    print(f"Loaded {len(results)} results, {len(rows)} succeeded.")
    write_report(rows, out)


if __name__ == "__main__":
    main()
