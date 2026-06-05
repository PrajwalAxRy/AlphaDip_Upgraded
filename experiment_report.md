# Multi-Branch Backtest Experiment — Final Report


**Branches evaluated:** 42  |  **WF-validated:** 20  |  **Pareto-optimal:** 3

*22 branches had failed walk-forward (DSR=0 or <5 OOS trades/window). They are penalized -2.0 on composite and excluded from the Pareto frontier — see the full table for diagnostics.*

**Baseline (A0 legacy):** stitched-Sharpe=1.017, DSR=0.862, IRR=+17.3%, MaxDD=-50.4%


## Winner: `exp_E2_legacy_plus_atr`

**Spec:** Legacy + ATR-distance factor

**Composite score:** +1.276

**Group:** E

Key metrics:
- Stitched OOS Sharpe: **1.167**
- DSR: 0.925
- PBO: 0.500
- Sharpe/MaxDD: 2.935
- IRR alpha vs SPY: +8.3%
- Max drawdown: -36.7%
- Per-window Sharpe std (lower=more stable): 1.195
- Pareto frontier: YES


## Top 10 by Composite Score

| Rank | Branch | Group | Composite | Stitched Sharpe | DSR | PBO | IRR α | MaxDD | Sharpe/DD | Pareto |
|---|---|---|---:|---:|---:|---:|---:|---:|---:|---|
| 1 | `exp_E2_legacy_plus_atr` | E | +1.276 | 1.167 | 0.925 | 0.500 | +8.3% | -36.7% | 2.94 | ★ |
| 2 | `exp_D2_legacy_no_volume` | D | +0.795 | 1.213 | 0.942 | 0.500 | +6.5% | -43.6% | 2.15 | ★ |
| 3 | `exp_B4_improved_no_trend` | B | +0.693 | 0.716 | 0.665 | 0.500 | +10.3% | -42.1% | 2.25 |  |
| 4 | `exp_A3_legacy_bt60` | A | +0.692 | 1.028 | 0.870 | 0.500 | +7.0% | -45.2% | 2.07 |  |
| 5 | `exp_I1_momentum_confirm` | I | +0.648 | 0.736 | 0.662 | 0.500 | +11.2% | -44.2% | 2.12 |  |
| 6 | `exp_A2_legacy_bt55` | A | +0.646 | 1.252 | 0.952 | 0.500 | +5.1% | -45.5% | 1.95 | ★ |
| 7 | `exp_A1_legacy_bt50` | A | +0.620 | 1.185 | 0.933 | 0.500 | +4.9% | -45.0% | 1.96 |  |
| 8 | `exp_F2_aggressive_combo` | F | +0.600 | 1.037 | 0.876 | 0.500 | +6.3% | -47.4% | 1.94 |  |
| 9 | `exp_A5_legacy_bt75` | A | +0.534 | 1.132 | 0.908 | 0.500 | +6.0% | -47.6% | 1.77 |  |
| 10 | `exp_D1_legacy_trend_heavy` | D | +0.448 | 0.950 | 0.827 | 0.500 | +4.7% | -47.1% | 1.87 |  |


## Pareto Frontier (DSR vs Sharpe/MaxDD)

Non-dominated set — no other branch beats these on BOTH axes simultaneously.

| Branch | Group | DSR | Sharpe/MaxDD | IRR | MaxDD |
|---|---|---:|---:|---:|---:|
| `exp_E2_legacy_plus_atr` | E | 0.925 | 2.94 | +22.3% | -36.7% |
| `exp_D2_legacy_no_volume` | D | 0.942 | 2.15 | +20.4% | -43.6% |
| `exp_A2_legacy_bt55` | A | 0.952 | 1.95 | +19.1% | -45.5% |


## Bootstrap 90% CIs for Top 5 (per-window Sharpe resample, n=1000)

If CI of #1 overlaps #2-5, prefer the simpler config (Occam).

| Branch | Mean per-window Sharpe | 90% CI |
|---|---:|---|
| `exp_E2_legacy_plus_atr` | 1.476 | [0.641, 2.221] |
| `exp_D2_legacy_no_volume` | 1.394 | [0.771, 2.030] |
| `exp_B4_improved_no_trend` | 0.970 | [0.403, 1.508] |
| `exp_A3_legacy_bt60` | 1.273 | [0.677, 1.807] |
| `exp_I1_momentum_confirm` | 0.693 | [0.105, 1.254] |


## Feature Attribution (Group K + Group E)

For each feature, marginal value at low complexity (added to legacy baseline) vs high complexity (removed from kitchen-sink K0). Agreement on sign = robust verdict.

| Feature | Add-to-Legacy Δ | Remove-from-K0 Δ | Verdict |
|---|---:|---:|---|
| PTH taper | — | -0.900 | ✗ HURTS |
| Earnings mask | — | +0.000 | neutral |
| Trend filter (200) | -0.866 | -0.958 | ✗ DEAD WEIGHT — recommend removing |
| Vol regime | — | -0.296 | ✗ HURTS |
| Volume gate | — | -0.295 | ✗ HURTS |
| SPY residual | -0.269 | +0.000 | ⚠ INTERACTS — context-dependent |
| ATR distance | +0.150 | — | ✓ ADDS VALUE |
| Required pullback | -0.007 | — | ✗ HURTS |
| IBS factor | — | +0.000 | neutral |
| RSI2 factor | — | +0.000 | neutral |


## Full Results (all branches, sorted by composite)

| Branch | Group | Composite | Sharpe | DSR | IRR α | MaxDD | Trades/win | Notes |
|---|---|---:|---:|---:|---:|---:|---|---|
| `exp_E2_legacy_plus_atr` | E | +1.276 | 1.167 | 0.925 | +8.3% | -36.7% | 29/44% | Walk-forward OOS Sharpe 1.167, DSR 0.9251 (just below 0.95 edge threshold). 255 lots, alpha +65.9% vs SPY, CAGR 28.4%. One losing window (2021-2022 -78bps Sharpe). |
| `exp_D2_legacy_no_volume` | D | +0.795 | 1.213 | 0.942 | +6.5% | -43.6% | 40/41% | ok |
| `exp_B4_improved_no_trend` | B | +0.693 | 0.716 | 0.665 | +10.3% | -42.1% | 8/39% | PYTHONPATH set to worktree's quant/src to override globally-installed alphadip_quant package. 120 lots across 26 names, stitched OOS Sharpe 0.716, alpha vs SPY +10.35pp IRR. |
| `exp_A3_legacy_bt60` | A | +0.692 | 1.028 | 0.870 | +7.0% | -45.2% | 44/40% | Legacy profile with buy_threshold=60 ran cleanly. WF stitched Sharpe 1.028, DSR 0.87, 6/6 windows with trades (31-60 trades each). Compare: 373 lots, IRR 21.0% vs SPY 13.9% (+7.0% alpha), CAGR 25.4%, max DD -45.2%. Note: required PYTHONPATH override to load worktree's alphadip_quant package instead of main repo's. |
| `exp_I1_momentum_confirm` | I | +0.648 | 0.736 | 0.662 | +11.2% | -44.2% | 7/42% | Completed successfully; 69 lots traded, OOS stitched Sharpe 0.736, alpha vs SPY +11.2pp IRR. |
| `exp_A2_legacy_bt55` | A | +0.646 | 1.252 | 0.952 | +5.1% | -45.5% | 49/39% | Walk-forward stitched Sharpe 1.252, DSR 0.9518, 6 windows all with trades. Single-pass 422 lots across 26 names, +37.8% alpha vs SPY. |
| `exp_A1_legacy_bt50` | A | +0.620 | 1.185 | 0.933 | +4.9% | -45.0% | 54/39% | 464 lots across 26 names; stitched OOS Sharpe 1.185, DSR 0.9335; one negative window (2021-10 to 2022-10, sharpe -0.643) |
| `exp_F2_aggressive_combo` | F | +0.600 | 1.037 | 0.876 | +6.3% | -47.4% | 45/40% | walk-forward stitched Sharpe 1.037, DSR 0.876, 381 lots; needed pip install -e to repoint alphadip_quant to this worktree before sanity check passed |
| `exp_A5_legacy_bt75` | A | +0.534 | 1.132 | 0.908 | +6.0% | -47.6% | 21/45% | Legacy profile with buy_threshold raised from 65 to 75. WF stitched Sharpe 1.132, DSR 0.908 (just below 0.95 edge bar). Single-pass: IRR 19.95% vs SPY 13.93% (alpha +6.02pp), CAGR 23.72%, 174 lots / 26 names, max DD -47.6%. Tighter BUY threshold reduced trade counts vs legacy default while preserving alpha. |
| `exp_D1_legacy_trend_heavy` | D | +0.448 | 0.950 | 0.827 | +4.7% | -47.1% | 34/40% | ok |
| `exp_E3_legacy_required_pullback` | E | +0.351 | 1.010 | 0.860 | +4.8% | -51.8% | 36/42% | ok |
| `exp_D3_legacy_rsi_heavy` | D | +0.327 | 1.133 | 0.915 | +3.1% | -52.7% | 37/40% | Used PYTHONPATH override because pip install -e was racing with other worktrees. Walk-forward stitched Sharpe 1.133, DSR 0.9146. Single-profile 303 lots, IRR 17.1% vs SPY 13.9%. |
| `exp_A4_legacy_bt70` | A | +0.317 | 0.953 | 0.831 | +5.0% | -51.7% | 30/39% | Legacy profile with buy_threshold=70: 246 lots over 26 names, stitched OOS Sharpe 0.953, DSR 0.8307, IRR 18.9% vs SPY 13.9% (alpha +4.95%). Note that main repo's score.py was modified to add classmethod since alphadip_quant is installed editable from main repo path. |
| `exp_A0_legacy_baseline` | A | +0.310 | 1.017 | 0.862 | +3.4% | -50.4% | 37/41% | Control baseline complete; 311 lots over 26 names; stitched OOS Sharpe 1.017, DSR 0.8617; CAGR 22.3% vs SPY 14.4% (alpha +24.4% on contribution). Used PYTHONPATH override to source from worktree (editable install pointed to main repo). |
| `exp_G3_legacy_cci_gate` | G | +0.227 | 1.011 | 0.861 | +3.2% | -54.1% | 32/43% | completed successfully; 260 lots across 26 names |
| `exp_H2_spy_dd_gate` | H | +0.184 | 0.714 | 0.659 | +1.1% | -40.3% | 9/44% | Completed successfully; 78 lots, alpha vs SPY +1.06% IRR, stitched OOS Sharpe 0.714. |
| `exp_E1_legacy_plus_spyres` | E | +0.131 | 0.748 | 0.671 | +4.3% | -51.6% | 27/41% | Ran with PYTHONPATH override since shared editable install was racing across parallel worktrees. 217 lots across 26 names; stitched OOS Sharpe 0.748, DSR 0.6713, alpha vs SPY +4.31% IRR. |
| `exp_E4_legacy_200ma_gate` | E | +0.007 | 0.151 | 0.174 | +5.1% | -35.2% | 5/41% | completed successfully |
| `exp_K3_K0_minus_trend` | K | -0.015 | 0.663 | 0.616 | +3.0% | -47.8% | 8/39% | Walk-forward and single-pass both completed successfully; 123 lots across 26 names, +21.4% alpha vs SPY. |
| `exp_F4_minimal_legacy_bt60` | F | -0.329 | 0.024 | 0.107 | +3.6% | -39.9% | 6/40% | ok |
| `exp_K5_K0_minus_volgate` | K | -0.665 | 0.000 | 0.000 | +24.8% | -31.1% | 0/35% | walk-forward produced 0 windows (stitched_sharpe null); compare ran with 26 lots/14 names, sharpe 0.949, alpha +24.76% IRR vs SPY |
| `exp_B6_improved_no_volgate` | B | -0.816 | 0.000 | 0.000 | +23.4% | -32.5% | 0/35% | Walk-forward produced 0 windows (all metrics null). Used PYTHONPATH override to ensure worktree's quant package was loaded since alphadip_quant is editable-installed from main repo path. |
| `exp_F1_conservative_combo` | F | -1.032 | -0.009 | 0.093 | +20.5% | -30.1% | 4/39% | In-sample compare strong (Sharpe 0.955, CAGR 30.3%, alpha +207.8% vs SPY) but walk-forward OOS is weak: stitched Sharpe -0.009, DSR 0.093, high per-window dispersion (std 0.66); final OOS window has 0 trades. Suggests overfitting / regime dependence. |
| `exp_F3_defensive_improved` | F | -1.731 | 0.567 | 0.513 | +5.1% | -37.2% | 4/42% | All 8 steps completed successfully. WF stitched Sharpe 0.567, DSR 0.5129, 6 windows with mixed OOS (2 zero-trade windows). Compare run: 214 lots, IRR 19.0% vs SPY 13.9% (alpha +5.1pp), Sharpe 0.78, max DD -37.2%. |
| `exp_C2_improved_ibs_only` | C | -2.168 | 0.834 | 0.542 | +1.2% | -43.4% | 0/34% | Completed successfully. Sanity check required PYTHONPATH override because system-installed alphadip_quant was from a different worktree; same override applied to backtest runs. WF: stitched Sharpe 0.834, DSR 0.5421, only 1 trade in first window and 0 in next two. Compare: 56 lots, IRR 15.1% vs SPY 13.9% (alpha +1.17%), Sharpe 0.652, max DD -43.4%. |
| `exp_B2_improved_no_pth` | B | -2.387 | 0.586 | 0.481 | -1.2% | -44.5% | 1/35% | Completed successfully. 103 lots across 25 names, stitched OOS Sharpe 0.586, DSR 0.4806, IRR alpha vs SPY -1.2%. |
| `exp_K1_K0_minus_pth` | K | -2.420 | 0.605 | 0.496 | -1.7% | -44.3% | 0/39% | ok |
| `exp_C1_improved_rsi2_only` | C | -2.493 | 0.000 | 0.000 | +0.7% | -49.8% | 0/39% | WF shows 0 trades across all 5 OOS windows (per_window_trade_counts all 0) â€” RSI2-only signal likely never crosses threshold in OOS. Single-pass compare ran with 61 lots (buy & hold mode); divergence between modes suggests the WF threshold filter eliminates all trades. |
| `exp_B5_improved_no_volregime` | B | -2.605 | -0.048 | 0.079 | +5.3% | -65.9% | 2/40% | Backtesting imports alphadip_quant from main project sys.path; used PYTHONPATH override to point at the worktree's quant/src so the new classmethod was visible. 106 lots placed across 26 names; WF stitched Sharpe slightly negative with 2 of 6 windows having zero trades. |
| `exp_K4_K0_minus_volregime` | K | -2.612 | 0.001 | 0.097 | +4.2% | -66.8% | 2/39% | ok |
| `exp_C3_improved_atr_only` | C | -2.633 | -0.393 | 0.013 | +2.4% | -43.7% | 0/35% | Walk-forward shows negative stitched sharpe (-0.393) with very few trades per OOS window (3/0/0/1/0), but single-pass compare delivers +88.5% return, sharpe 0.665, alpha +2.4% IRR vs SPY. |
| `exp_K8_K0_minus_rsi2` | K | -2.716 | -0.295 | 0.029 | +1.9% | -47.6% | 0/38% | Compare ran 52 lots with Sharpe 0.644 and +1.86% IRR alpha vs SPY, but walk-forward OOS is poor: only 1 of 4 windows produced any trades (2 trades, stitched Sharpe -0.295). Removing RSI2 leaves too few buy signals OOS. |
| `exp_G2_improved_stoch` | G | -2.775 | -0.295 | 0.029 | +1.4% | -50.3% | 0/40% | Compare run had 48 lots / 23 names. WF very thin: only 2 trades total across 4 windows (window 1 had 2, others 0), stitched OOS Sharpe -0.295. Single-pass shows +9.4% alpha vs SPY but WF suggests overfit / too-restrictive gating. |
| `exp_K0_kitchen_sink` | K | -2.775 | -0.295 | 0.029 | +1.4% | -50.3% | 0/40% | ok |
| `exp_K6_K0_minus_spyres` | K | -2.775 | -0.295 | 0.029 | +1.4% | -50.3% | 0/40% | Compare run produced 48 lots / 23 names with +9.4% alpha vs SPY; walk-forward stitched Sharpe negative (-0.295) with only 2 OOS trades total across 4 windows. |
| `exp_K2_K0_minus_earnings` | K | -2.785 | -0.295 | 0.029 | +1.2% | -50.8% | 0/45% | Compare: 51 lots, IRR +15.2% vs SPY +13.9% (+1.25% alpha), Sharpe 0.643, max DD -50.8%. WF stitched Sharpe -0.295 with sparse trades (2,0,0,0) across 4 OOS windows; DSR 0.0287 indicates no proven OOS edge. |
| `exp_C4_improved_equal_weight` | C | -2.787 | -0.295 | 0.029 | +1.2% | -50.6% | 0/40% | Compare run shows healthy 47 lots / 23 names with +8.3% alpha vs SPY; WF stitched sharpe is negative (-0.295) with only 2 OOS trades total across 4 windows, suggesting threshold may be too strict in OOS regimes. |
| `exp_G1_improved_bollinger` | G | -2.848 | -0.295 | 0.029 | +0.3% | -51.4% | 0/37% | Single-pass compare shows 46 lots / 23 names with +2.1% alpha vs SPY (IRR 14.25% vs 13.93%, Sharpe 0.622). Walk-forward is weak: only 2 OOS trades across 4 windows, stitched OOS Sharpe -0.295, DSR 0.0287. Factor produces signals on full history but very few survive the rolling OOS regime. |
| `exp_B1_improved_baseline` | B | -2.857 | -0.295 | 0.029 | +0.3% | -52.3% | 0/37% | Control baseline; 49 lots/23 names; IRR alpha vs SPY +0.31%; WF stitched Sharpe -0.295 with sparse OOS trades (only 1 of 4 windows had any trades). |
| `exp_B7_improved_no_spyres` | B | -2.857 | -0.295 | 0.029 | +0.3% | -52.3% | 0/37% | ok |
| `exp_B3_improved_no_earnings` | B | -2.857 | -0.295 | 0.029 | +0.3% | -52.5% | 0/42% | Compare run shows 52 lots / 23 names with +0.32% IRR alpha vs SPY. Walk-forward only generated trades in window 1 (n=2), zero trades in windows 2-4, yielding stitched OOS sharpe -0.295. |
| `exp_K7_K0_minus_ibs` | K | -2.870 | -0.295 | 0.029 | +0.7% | -55.3% | 0/32% | walk-forward yielded only 2 trades across 4 windows; single-pass produced 60 lots with +4.9% SPY alpha |
