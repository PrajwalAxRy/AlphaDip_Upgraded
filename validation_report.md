# Combo Strategy Validation Report


## Verdict: ⚠️ **REFINE** — combo has merit but at least one stress test failed; revisit the failing axis before deployment


**Tests passed:** 4/7 ()


## Combo Baseline (from original run)

- Stitched OOS Sharpe: **1.359**
- Naive DSR (n_trials=6): **0.9734**
- IRR alpha vs SPY: **+6.2%**
- Max Drawdown: **-49.2%**
- Sharpe/MaxDD: **1.825**
- Total lots: **275**


## Test-by-Test Summary

| Test | Result | Detail |
|---|---|---|
| Test 1 — sensitivity plateau | ✅ | 8/8 variants with DSR ≥ 0.85 |
| Test 2 — real PBO | ❌ | PBO = 0.5079 |
| Test 3 — universe ablation | ❌ | 2/3 keep positive alpha |
| Test 4 — transaction costs | ✅ | 2/2 keep positive alpha |
| Test 5 — cadence robustness | ❌ | 0/2 keep DSR ≥ 0.85 |
| Test 6 — bootstrap CI > 0 | ✅ | 90% CI = [0.907, 2.267] |
| Test 7 — true-deflation DSR | ✅ | combo 0.556 vs E2 0.154 |

## Test 1 — Sensitivity sweep (8 variants around combo)

Pass criterion: ≥6 of 8 variants produce DSR ≥ 0.85 (plateau, not sharp spike)

| Variant | DSR | Stitched Sharpe | IRR α vs SPY | MaxDD |
|---|---:|---:|---:|---:|
| `v2_t1_atr010` (ATR weight 0.10) | 0.878 | 1.052 | +5.3% | -50.0% |
| `v2_t1_atr015` (ATR weight 0.15) | 0.882 | 1.058 | +5.3% | -52.5% |
| `v2_t1_atr025` (ATR weight 0.25) | 0.928 | 1.175 | +5.4% | -47.4% |
| `v2_t1_atr030` (ATR weight 0.30) | 0.979 | 1.361 | +7.3% | -38.2% |
| `v2_t1_vol005` (Reintroduce 0.05 volume weight) | 0.972 | 1.374 | +7.8% | -46.7% |
| `v2_t1_vol010` (Reintroduce 0.10 volume weight) | 0.975 | 1.371 | +6.2% | -45.5% |
| `v2_t1_bt60` (Buy threshold 60) | 0.879 | 1.051 | +5.5% | -48.6% |
| `v2_t1_bt70` (Buy threshold 70) | 0.957 | 1.270 | +13.9% | -36.8% |


## Test 2 — Multi-config walk-forward (real PBO)

PBO: **0.5079** (target: <0.30)

- Stitched OOS Sharpe (best-IS picks): 1.343
- Naive DSR (n=36): 0.8377
- n_windows: 6

## Test 3 — Universe ablation

Pass criterion: combo retains positive IRR alpha vs SPY after dropping winners

| Ablation | IRR (combo) | IRR (SPY) | Alpha | DSR | MaxDD |
|---|---:|---:|---:|---:|---:|
| `v2_t3_drop_top5` (Drop: NVDA,KLAC,AVGO,LLY,TSM) | +20.1% | +13.9% | +6.2% | 0.973 | -49.2% |
| `v2_t3_drop_top10` (Drop: NVDA,KLAC,AVGO,LLY,TSM,ANET,CDNS,PANW,ASML,ARM) | +5.7% | +13.9% | -8.2% | 0.585 | -41.8% |
| `v2_t3_drop_aisemis` (Drop: NVDA,TSM,ASML,AVGO,ANET,ARM,KLAC) | +16.3% | +13.9% | +2.4% | 0.922 | -29.1% |

## Test 4 — Transaction cost robustness

Pass criterion: combo retains positive IRR alpha vs SPY at 2× and 4× current costs

| Variant | IRR | IRR α vs SPY | DSR | MaxDD |
|---|---:|---:|---:|---:|
| `v2_t4_cost2x` (2x transaction costs (12bp/side)) | +20.1% | +6.2% | 0.972 | -49.2% |
| `v2_t4_cost4x` (4x transaction costs (24bp/side)) | +20.1% | +6.2% | 0.970 | -49.2% |

## Test 5 — Cadence robustness

Pass criterion: combo retains DSR ≥ 0.85 under monthly and weekly rebalance

| Variant | DSR | Stitched Sharpe | IRR α | MaxDD |
|---|---:|---:|---:|---:|
| `v2_t5_monthly` (monthly cadence (mid-month, $500/window)) | 0.628 | 0.689 | +8.6% | -43.4% |
| `v2_t5_weekly` (weekly cadence ($115/window)) | 0.834 | 0.959 | +8.3% | -39.6% |

## Test 6 — Bootstrap CI on OOS Sharpes (post-hoc)

Per-window Sharpes: `[2.225, 0.297, 2.478, 1.316, 0.356, 2.881]`

- Mean: 1.592
- 90% CI: [0.907, 2.267]
- Pass: ✅ YES (CI lower bound > 0)


## Test 7 — True-deflation DSR (post-hoc)

Re-computed with n_trials = 43 × 6 = 258 (full multiple-testing budget)

| Strategy | Naive DSR (n=6) | True DSR (n=258) | Annualized SR |
|---|---:|---:|---:|
| **combo** | 0.9545 | **0.5565** | 22.8303 |
| E2 (runner-up) | 0.7020 | 0.1544 | 17.9006 |

Pass: ✅ YES — combo's true DSR (>) E2's true DSR


## Caveats

- Earnings-data cache is ~1yr stale (latest May 2025); affects the 2025-2026 OOS window only on branches with earnings-mask ON (B3/K2 from prior experiment).
- True-deflated DSR of 0.557 is below the 0.95 'real edge' bar. The combo wins *relatively* vs alternatives but absolute statistical edge remains modest after honest multiple-testing correction.
- Survivorship bias: the 26-stock universe is today's winners; backtested IRR is likely overstated by 1-2pp vs what would have been possible buying these names in 2018.
