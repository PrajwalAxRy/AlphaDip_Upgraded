#!/bin/bash
set -e
cd /c/Projects/AlphaDip_v3
ROOT="/c/Projects/AlphaDip_v3_worktrees"
mkdir -p "$ROOT"

BRANCHES=(
  "v2_t1_atr010:v2/t1-atr010"
  "v2_t1_atr015:v2/t1-atr015"
  "v2_t1_atr025:v2/t1-atr025"
  "v2_t1_atr030:v2/t1-atr030"
  "v2_t1_vol005:v2/t1-vol005"
  "v2_t1_vol010:v2/t1-vol010"
  "v2_t1_bt60:v2/t1-bt60"
  "v2_t1_bt70:v2/t1-bt70"
  "v2_t2_multi_search:v2/t2-multi-search"
  "v2_t3_drop_top5:v2/t3-drop-top5"
  "v2_t3_drop_top10:v2/t3-drop-top10"
  "v2_t3_drop_aisemis:v2/t3-drop-aisemis"
  "v2_t4_cost2x:v2/t4-cost2x"
  "v2_t4_cost4x:v2/t4-cost4x"
  "v2_t5_monthly:v2/t5-monthly"
  "v2_t5_weekly:v2/t5-weekly"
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
