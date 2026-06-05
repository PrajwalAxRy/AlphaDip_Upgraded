"""Post-hoc analyses for the combo strategy (Tests 6 & 7).

No new backtests — uses existing combo_wf.json + experiment_results.json.

Test 6: Bootstrap CI on the combo's 6 OOS per-window Sharpes.
        Pass: 90% CI lower bound > 0.

Test 7: True-deflation DSR using n_trials = 43 × 6 = 258 (the actual
        multiple-testing budget across the 42-branch experiment + combo).
        Pass: combo's true-deflated DSR > E2's true-deflated DSR.
"""
from __future__ import annotations

import json
import math
import random
import statistics
import sys
from pathlib import Path

# Reuse the DSR implementation from validation.py
sys.path.insert(0, str(Path(__file__).resolve().parent / "Backtesting"))
sys.path.insert(0, str(Path(__file__).resolve().parent / "quant" / "src"))
from validation import deflated_sharpe_ratio, sharpe_ratio  # noqa: E402


def bootstrap_ci_mean(values: list[float], n_boot: int = 10_000,
                      alpha: float = 0.1, seed: int = 42) -> tuple[float, float, float]:
    """Returns (lower, upper, mean) of percentile bootstrap CI."""
    rng = random.Random(seed)
    means = []
    n = len(values)
    if n == 0:
        return (0.0, 0.0, 0.0)
    for _ in range(n_boot):
        sample = [values[rng.randint(0, n - 1)] for _ in range(n)]
        means.append(statistics.fmean(sample))
    means.sort()
    lo = means[int(n_boot * alpha / 2)]
    hi = means[int(n_boot * (1 - alpha / 2)) - 1]
    return (lo, hi, statistics.fmean(values))


def test_6_bootstrap_combo():
    """Read combo's per-window OOS Sharpes and bootstrap the mean's CI."""
    combo = json.loads(Path("Backtesting/combo_wf.json").read_text())
    pw = combo["wf"]["per_window_sharpes"]
    lo, hi, mean = bootstrap_ci_mean(pw)
    return {
        "test": "T6-bootstrap-ci",
        "per_window_sharpes": pw,
        "mean": round(mean, 4),
        "ci_90_low": round(lo, 4),
        "ci_90_high": round(hi, 4),
        "pass": lo > 0,
        "criterion": "90% CI lower bound > 0",
    }


def test_7_true_deflation():
    """Re-deflate combo and E2 with n_trials = 258 (43 strategies × 6 windows)."""
    combo = json.loads(Path("Backtesting/combo_wf.json").read_text())
    exp_results = json.loads(Path("experiment_results.json").read_text())
    e2 = next((r for r in exp_results if r["name"] == "exp_E2_legacy_plus_atr"), None)
    if e2 is None:
        raise SystemExit("Could not find exp_E2_legacy_plus_atr in experiment_results.json")

    # Synthesize "stitched OOS returns" — we don't have the raw daily returns saved,
    # but DSR needs the per-period Sharpe distribution. Approximate by treating each
    # per-window Sharpe as a single observation. This is the same approximation
    # validation.deflated_sharpe_ratio expects when handed a returns series.
    #
    # Better: use the per-window Sharpes directly as the input to DSR (treats each
    # window as an independent trial period — conservative).
    combo_pw = combo["wf"]["per_window_sharpes"]
    e2_pw = e2["wf"]["wf"]["per_window_sharpes"]

    N_TRIALS = 43 * 6  # 43 candidate strategies × 6 OOS windows = 258
    combo_deflated = deflated_sharpe_ratio(combo_pw, N_TRIALS)
    e2_deflated = deflated_sharpe_ratio(e2_pw, N_TRIALS)

    # Also compute with the original n=6 for comparison
    combo_naive = deflated_sharpe_ratio(combo_pw, 6)
    e2_naive = deflated_sharpe_ratio(e2_pw, 6)

    return {
        "test": "T7-true-deflation",
        "n_trials_naive": 6,
        "n_trials_true": N_TRIALS,
        "combo": {
            "per_window_sharpes": combo_pw,
            "dsr_naive_n6": combo_naive.get("dsr"),
            "dsr_true_n258": combo_deflated.get("dsr"),
            "sr_annualized": combo_deflated.get("sr"),
        },
        "e2": {
            "per_window_sharpes": e2_pw,
            "dsr_naive_n6": e2_naive.get("dsr"),
            "dsr_true_n258": e2_deflated.get("dsr"),
            "sr_annualized": e2_deflated.get("sr"),
        },
        "pass": (combo_deflated.get("dsr") or 0) > (e2_deflated.get("dsr") or 0),
        "criterion": "Combo's true-deflated DSR > E2's true-deflated DSR",
    }


def main():
    print("=" * 60)
    print("POST-HOC ANALYSIS — Tests 6 & 7")
    print("=" * 60)

    t6 = test_6_bootstrap_combo()
    print("\n[Test 6] Bootstrap CI on combo OOS Sharpes")
    print(f"  per-window sharpes: {t6['per_window_sharpes']}")
    print(f"  mean = {t6['mean']:.3f}")
    print(f"  90% CI: [{t6['ci_90_low']:.3f}, {t6['ci_90_high']:.3f}]")
    print(f"  Pass criterion: {t6['criterion']}")
    print(f"  Result: {'PASS' if t6['pass'] else 'FAIL'}")

    t7 = test_7_true_deflation()
    print("\n[Test 7] True-deflation DSR (n_trials = 43 × 6 = 258)")
    print(f"  combo: naive DSR={t7['combo']['dsr_naive_n6']:.4f} -> true DSR={t7['combo']['dsr_true_n258']:.4f}")
    print(f"  E2:    naive DSR={t7['e2']['dsr_naive_n6']:.4f} -> true DSR={t7['e2']['dsr_true_n258']:.4f}")
    print(f"  Pass criterion: {t7['criterion']}")
    print(f"  Result: {'PASS' if t7['pass'] else 'FAIL'}")

    out = {"test_6": t6, "test_7": t7}
    Path("posthoc_results.json").write_text(json.dumps(out, indent=2))
    print(f"\nWrote posthoc_results.json")


if __name__ == "__main__":
    main()
