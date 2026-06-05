#!/bin/bash
set -e
cd /c/Projects/AlphaDip_v3
ROOT="/c/Projects/AlphaDip_v3_worktrees"

BRANCHES=(
  "v3_t2_multi:v3/t2-multi-atr030"
  "v3_t3_top5:v3/t3-drop-top5-atr030"
  "v3_t3_top10:v3/t3-drop-top10-atr030"
  "v3_t3_aisemis:v3/t3-drop-aisemis-atr030"
  "v3_t5_monthly:v3/t5-monthly-atr030"
  "v3_t5_weekly:v3/t5-weekly-atr030"
)

ok=0
fail=0
for entry in "${BRANCHES[@]}"; do
  name="${entry%%:*}"
  branch="${entry##*:}"
  path="$ROOT/$name"
  if [ -d "$path" ]; then echo "  exists: $name"; ok=$((ok+1)); continue; fi
  if git worktree add -b "$branch" "$path" experiment-base >/dev/null 2>&1; then
    echo "  created: $name -> $path"; ok=$((ok+1))
  else
    echo "  FAILED: $name"; fail=$((fail+1))
  fi
done
echo ""
echo "Total: $ok / $fail"
