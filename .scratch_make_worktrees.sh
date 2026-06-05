#!/bin/bash
# Create 42 git worktrees for the multi-branch experiment.
# Each worktree is checked out at the 'experiment-base' tag with a unique branch name.

set -e
cd /c/Projects/AlphaDip_v3

ROOT="/c/Projects/AlphaDip_v3_worktrees"
mkdir -p "$ROOT"

BRANCHES=(
  "exp_A0_legacy_baseline:exp/A0-legacy-baseline"
  "exp_A1_legacy_bt50:exp/A1-legacy-bt50"
  "exp_A2_legacy_bt55:exp/A2-legacy-bt55"
  "exp_A3_legacy_bt60:exp/A3-legacy-bt60"
  "exp_A4_legacy_bt70:exp/A4-legacy-bt70"
  "exp_A5_legacy_bt75:exp/A5-legacy-bt75"
  "exp_B1_improved_baseline:exp/B1-improved-baseline"
  "exp_B2_improved_no_pth:exp/B2-improved-no-pth"
  "exp_B3_improved_no_earnings:exp/B3-improved-no-earnings"
  "exp_B4_improved_no_trend:exp/B4-improved-no-trend"
  "exp_B5_improved_no_volregime:exp/B5-improved-no-volregime"
  "exp_B6_improved_no_volgate:exp/B6-improved-no-volgate"
  "exp_B7_improved_no_spyres:exp/B7-improved-no-spyres"
  "exp_C1_improved_rsi2_only:exp/C1-improved-rsi2-only"
  "exp_C2_improved_ibs_only:exp/C2-improved-ibs-only"
  "exp_C3_improved_atr_only:exp/C3-improved-atr-only"
  "exp_C4_improved_equal_weight:exp/C4-improved-equal-weight"
  "exp_D1_legacy_trend_heavy:exp/D1-legacy-trend-heavy"
  "exp_D2_legacy_no_volume:exp/D2-legacy-no-volume"
  "exp_D3_legacy_rsi_heavy:exp/D3-legacy-rsi-heavy"
  "exp_E1_legacy_plus_spyres:exp/E1-legacy-plus-spyresidual"
  "exp_E2_legacy_plus_atr:exp/E2-legacy-plus-atr"
  "exp_E3_legacy_required_pullback:exp/E3-legacy-required-pullback"
  "exp_E4_legacy_200ma_gate:exp/E4-legacy-200ma-gate"
  "exp_F1_conservative_combo:exp/F1-conservative-combo"
  "exp_F2_aggressive_combo:exp/F2-aggressive-combo"
  "exp_F3_defensive_improved:exp/F3-defensive-improved"
  "exp_F4_minimal_legacy_bt60:exp/F4-minimal-legacy-bt60"
  "exp_G1_improved_bollinger:exp/G1-improved-bollinger"
  "exp_G2_improved_stoch:exp/G2-improved-stoch"
  "exp_G3_legacy_cci_gate:exp/G3-legacy-cci-gate"
  "exp_H2_spy_dd_gate:exp/H2-spy-drawdown-gate"
  "exp_I1_momentum_confirm:exp/I1-momentum-confirm"
  "exp_K0_kitchen_sink:exp/K0-kitchen-sink"
  "exp_K1_K0_minus_pth:exp/K1-K0-minus-pth"
  "exp_K2_K0_minus_earnings:exp/K2-K0-minus-earnings"
  "exp_K3_K0_minus_trend:exp/K3-K0-minus-trend"
  "exp_K4_K0_minus_volregime:exp/K4-K0-minus-volregime"
  "exp_K5_K0_minus_volgate:exp/K5-K0-minus-volgate"
  "exp_K6_K0_minus_spyres:exp/K6-K0-minus-spyres"
  "exp_K7_K0_minus_ibs:exp/K7-K0-minus-ibs"
  "exp_K8_K0_minus_rsi2:exp/K8-K0-minus-rsi2"
)

ok=0
fail=0
for entry in "${BRANCHES[@]}"; do
  name="${entry%%:*}"
  branch="${entry##*:}"
  path="$ROOT/$name"
  if [ -d "$path" ]; then
    echo "  exists: $name"
    ok=$((ok+1))
    continue
  fi
  if git worktree add -b "$branch" "$path" experiment-base >/dev/null 2>&1; then
    echo "  created: $name -> $path"
    ok=$((ok+1))
  else
    echo "  FAILED: $name"
    fail=$((fail+1))
  fi
done

echo ""
echo "Total: $ok created/exist, $fail failed"
git worktree list | wc -l
