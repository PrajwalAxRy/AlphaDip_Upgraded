# Momentum System Upgrade — Implementation Plan

Derived from `momentum_thesis.md` (current state) and `improved_momentum_thesis.md`
(deep review / prioritized recommendations). Scope confirmed with user:

- **Full phased roadmap** (signal → fundamentals → valuation → entry/exit/sizing → backtest).
- **Cross-sectional ranking** mapped back to a **0–100 percentile** so the existing UI,
  the Top Picks `≥85` filter, and stage labels keep working unchanged.
- **Slower scan acceptable** in exchange for richer fundamentals, backed by
  **per-data-family caching** (prices daily, statements weekly, revisions daily).

The legacy `score_momentum()` is **preserved as a selectable profile** and becomes the
golden-test baseline + ablation Phase-0 — mirroring how the dip score keeps `legacy`
alongside `improved`.

---

## 0. Guiding architecture decisions

### 0.1 Promote momentum into the `ScoreConfig`/profile pattern
Today `score_momentum(panel)` is a standalone function with hardcoded weights/penalties,
scoring **one panel in isolation**. The dip score, by contrast, already uses a clean
`ScoreConfig(profile=…)` dispatcher (`legacy` / `improved` / `legacy_ext`) consumed by
both the dashboard and the backtester. We extend that same pattern to momentum so the
live score and the validated score can never diverge.

New file: `quant/src/alphadip_quant/momentum.py` housing:
- `MomentumConfig` (dataclass, analogous to `ScoreConfig`) with `profile` ∈
  `{"legacy", "improved"}`, factor weights, gate params, and feature toggles.
- `score_momentum_legacy(panel)` — the **exact** current logic, moved verbatim, kept as a
  golden test target.
- `compute_momentum_frame(panel, cfg)` — full-history factor frame (per-name part of the
  improved score), so the backtester can slice per date with no look-ahead.

`score_momentum()` in `score.py` stays as a thin wrapper dispatching on profile, so all
existing imports (`from alphadip_quant import score_momentum`) keep working.

### 0.2 Cross-sectional scoring = two-pass scan
The improved core rank needs **universe-wide z-scores**, which one-panel-at-a-time scoring
can't produce. The scanner becomes two-pass:

1. **Pass A (per-name):** compute each name's *raw* factor vector (12-1/vol, 6-1/vol,
   −dist-from-high, sector-relative strength, plus overextension inputs and the fundamental
   sub-scores). Point-in-time safe, one panel at a time.
2. **Pass B (cross-sectional):** z-score each raw factor **across the surviving universe on
   the as-of date**, combine with weights, then map the composite to a **0–100 percentile**
   for display. Stage labels and Top Picks filter run off this 0–100 number unchanged.

This keeps the frontend contract intact (Score stays 0–100, integer) while changing its
internal meaning from "absolute" to "universe-relative percentile".

---

## Phase 1 — Core signal refactor + overextension gate
*Thesis priority: High, low effort. No new data sources — pure price math.*

### 1.1 New / changed factors (`factors.py`)
Add point-in-time-safe helpers (full-history Series, value at t uses ≤ t):
- `vol_adjusted_return(close, lookback, skip, vol_window)` → `(close.shift(skip)/close.shift(lookback) - 1) / realized_vol`. Drives 12-1 and 6-1 risk-adjusted momentum.
- `relative_strength(close, bench_close, window)` → stock return − benchmark return over window. Used vs SPY now; vs **sector ETF** once sector mapping exists (Phase 4).
- Reuse existing `atr`, `rsi_wilder`, `sma`, `dist_from_52w_high`.

### 1.2 Improved core momentum rank (`momentum.py`)
Per-name raw vector (computed in Pass A), combined cross-sectionally in Pass B:
```
core_z = 0.50 * z(12-1 return / 252d vol)
       + 0.20 * z(6-1 return / 126d vol)
       + 0.15 * z(relative strength vs sector ETF)   # vs SPY until Phase 4
       + 0.15 * z(-distance from 52-week high)
```
**Trend gate** (hard, sets ineligible → not "Stretched/Late"):
`close > SMA(200) AND SMA(50) > SMA(200)`. Failing the gate drops the name from the
ranked candidate set (configurable: gate-out vs heavy down-weight, for ablation).

**Removed from the core rank:** the blanket "within 2% of 52-week high = −25" penalty and
the other exhaustion penalties — these move wholesale into the overextension module (1.3).
This is the single highest-value correction in the thesis: stop treating leadership as
lateness inside the ranking engine.

### 1.3 Overextension module (separate score, 0–100; entry/size gate, NOT a veto)
New function `overextension_score(panel, cfg)` returning a 0–100 (higher = more stretched),
combined cross-sectionally:
```
overext = 0.35 * pct((close - MA20) / ATR20)
        + 0.25 * pct((close - MA50) / ATR20)
        + 0.20 * pct(RSI14)
        + 0.20 * pct(21d return)
```
Policy bands (config-driven, surfaced to UI + used by entry/sizing in Phase 5):
- **0–60 normal** → buy-now eligible.
- **60–80 reduced** → half-size / require strong revisions (Phase 3).
- **80+ wait** → entry throttled.

Overextension does **not** lower the core momentum rank; it annotates the candidate. The
stage label gains a band-aware "Extended (wait)" / "Extended (size-down)" variant in place
of the current blunt "Stretched/Late".

### 1.4 Wiring
- `MomentumConfig` defaults: `profile="improved"`, weights above, ATR window (14 vs 20)
  and band cutoffs (75/80/85) exposed as tunables for ablation.
- `MomentumScore` (datatypes) gains `core_rank`, `overextension`, `overext_band`,
  `eligible` (trend-gate result), keeping existing fields. New fields are optional so
  legacy profile / older caches still deserialize.

### 1.5 Tests
- Golden test: `profile="legacy"` reproduces current scores **exactly** (snapshot a handful
  of cached symbols pre-refactor, assert equality).
- Unit tests for each new factor (monotonicity, NaN handling, point-in-time: value at t
  unaffected by appending future rows).
- Cross-sectional test: composite percentile is invariant to constant shifts, responds to
  rank changes as expected.

---

## Phase 2 — Momentum backtest harness *(thesis: highest priority overall)*
*Built early because every later module must prove it is additive, not re-labeling.*

The existing `run_backtest` only scores the **dip** strategy via `compute_factor_frame`.
Momentum needs its own loop because it is a **relative-ranking, monthly-rebalanced,
weekly-monitored** strategy.

### 2.1 Engine: `quant/src/alphadip_quant/momentum_backtest.py`
- Inputs: `dict[str, Panel]` + `MomentumConfig` + a `MomentumExecConfig`
  (monthly rebalance, weekly exit checks, next-open execution, cost stress 10/25/50 bps/side).
- Per rebalance date: build the **cross-sectional rank** across all eligible panels sliced
  to ≤ t (reuse Pass-B logic so live and backtest share one code path), select top-N,
  apply overextension entry throttle, size positions (Phase 5; flat-weight until then).
- Exits (weekly checks): hard exit if `close < max(ATR-trail, 200DMA)`; soft exit if the
  name's composite rank falls **below the universe median for 2 consecutive weekly checks**
  (rank-decay exit). This is the thesis's key exit upgrade over today's pure trailing-stop.
- Reuse `backtest_metrics.compute_metrics` and add momentum-relevant outputs: turnover,
  average holding period, max drawdown, hit rate, top-decile-minus-universe forward return
  at 1/3/6 months.

### 2.2 Survivorship / point-in-time discipline
- **Label any static-current-S&P backtest as survivor-biased** in output (the universe in
  `sp500_universe.py` is present-day constituents). Add a prominent diagnostic flag.
- Optional (documented, deferred) hook to plug in historical membership later.
- Fundamental/analyst features (Phases 3–4) are lagged: signal at close t, execute next
  open; statement features aligned to `earnings_dates` when available, else a conservative
  reporting lag after quarter-end.

### 2.3 Validation battery (extend `Backtesting/`)
Reuse the existing walk-forward + Deflated Sharpe + PBO machinery (`validation.py`) — it is
already model-agnostic at the `run_backtest` boundary. Add a momentum entry point + an
**ablation grid** runner that layers modules one at a time:

| Step | Config | What must improve vs prior step |
|---|---|---|
| P0 | legacy momentum | baseline |
| P1 | improved core rank + overext gate | top-minus-bottom decile spread, post-entry drawdown |
| P3 | + revision score | forward returns in top quintile, fewer false breakouts |
| P4a | + statement quality | lower drawdown, better hit rate |
| P4b | + sector valuation room | better risk-adjusted return, smaller re-rating losses |
| P5 | + rank-decay exit + vol sizing | downside control at acceptable turnover |

Report CAGR, vol, Sharpe, Sortino, Calmar, maxDD, turnover, avg holding period, % winners,
avg winner/loser, sector concentration. Cost-stress every config at 10/25/50 bps. Regime
splits: 2008–09, 2020, 2022. Any "winner" must clear DSR > 0.95 and acceptable PBO before
it gets authority.

---

## Phase 3 — Revision score *(thesis: highest-value new non-price feature)*
*yfinance analyst tables have documented columns — most reliable non-price data.*

### 3.1 New service: `backend/app/services/revisions.py`
Fetch per ticker (best-effort, never raises — mirror `fetch_fundamentals` contract):
- `get_eps_trend()` → current / 7daysAgo / 30daysAgo / 60daysAgo / 90daysAgo
- `get_eps_revisions()` → upLast7days / upLast30days / downLast7days / downLast30days
- `get_earnings_estimate()` / `get_revenue_estimate()` → avg, growth, numberOfAnalysts
- `get_earnings_history()` → surprisePercent (last ~2 reports)

```
revision_raw =
   0.35 * (eps_trend.current - eps_trend.30daysAgo) / max(|yearAgoEps|, eps)
 + 0.25 * (upLast30 - downLast30) / (upLast30 + downLast30 + 1)
 + 0.20 * revenue_estimate_growth
 + 0.10 * avg_surprise_pct(last 2)
 + 0.10 * log1p(numberOfAnalysts)
```
z-scored cross-sectionally in Pass B, then folded into the composite at a configurable
weight (start ~0.20 of the fundamental block; tuned via the P3 ablation).

### 3.2 Notes
- Analyst price targets (`analyst_price_targets`) are shallow (current/low/high/mean/median)
  → **UI diagnostic only**, never a core weight, per thesis.
- `numberOfAnalysts` feeds the **analyst-confidence** sub-score (Phase 6).

---

## Phase 4 — Statement-based quality + sector-relative valuation
*Replaces the thin `trailingPE + revenueGrowth` overlay. Mandatory sector routing.*

### 4.1 Statement quality (`backend/app/services/fundamentals.py` rewrite)
Pull from `quarterly_income_stmt`, `ttm_income_stmt`, `balance_sheet`, `quarterly_cashflow`,
`ttm_cashflow`. Because row-level schema is not guaranteed, add a **line-item mapping layer**
with synonyms + issuer-level fallbacks; mark metrics low-confidence when a denominator is
missing.

Non-financials:
```
quality = 0.25*z(rev growth) + 0.20*z(operating margin/trend) + 0.20*z(ROE/ROIC proxy)
        + 0.15*z(FCF margin) + 0.20*z(balance-sheet safety)
```

### 4.2 Sector mapping
Add `backend/app/services/sectors.py`: map each symbol → GICS-ish sector + a sector ETF
(XLK, XLF, XLE, …) from `yf.Ticker(sym).info["sector"]` (cached daily; static fallback
table committed for reliability). The sector ETF feeds `relative_strength` in Phase 1 and
the cross-sectional valuation peer set here.

### 4.3 Valuation room (sector-relative, financials routed separately)
```
Non-financials valuation room =
   0.35*z(-sector-relative forward P/E) + 0.25*z(FCF yield)
 + 0.20*z(-own-history quarterly P/E pct)   # Phase 7, low-confidence until then
 + 0.20*z(-sector-relative P/S or P/B)

Financials =
   0.45*z(-sector-relative P/B) + 0.30*z(ROE/ROTCE)
 + 0.15*z(-own-history quarterly P/B pct)   # Phase 7
 + 0.10*z(dividend yield)
```
"Own-history percentile" terms default to neutral (weight folded into the others) until
Phase 7 ships them, so this phase is shippable without the deferred work.

### 4.4 Quality grade
Replace the 5-bucket rubric with a continuous sector-relative **quality + valuation-room**
pair; keep a derived STRONG/GOOD/FAIR/POOR badge for the existing UI (computed from the
continuous scores) so the table and Top Picks filter keep rendering.

---

## Phase 5 — Entry/exit rules + position sizing
*Thesis: rank-decay exits + event handling; simple vol-based sizing.*

### 5.1 Exits (live `sell_signals.py` + backtest, shared rule definitions)
- Keep death-cross and trailing-stop SELL_HARD.
- Add **ATR-trail** hard exit: `close < max(high_since_entry − k·ATR, 200DMA)`.
- Add **rank-decay soft exit**: composite rank below universe median for 2 consecutive
  cadence readings → SELL_SOFT (generalizes today's "score < 40 twice" rule to a relative
  one).
- **Event gate:** soft-block / size-down entries inside an earnings blackout using
  `get_earnings_dates()` / `.calendar`; unknown date → low confidence, not false precision.

### 5.2 Sizing
```
raw_weight_i ∝ 1 / vol_63d ; cap 5%/name, 20%/sector ; normalize across approved names
```
(or fixed dollar-risk `shares = risk_budget / (2.5·ATR20)`). Surface suggested size +
overextension band in the candidates table and Mark-Bought modal default.

---

## Phase 6 — Confidence scoring + runtime/caching
*Make the slower, richer scan usable.*

### 6.1 Granular confidence (`backend/app/services/confidence.py`)
Separate **price**, **fundamental**, **analyst** confidence; decision confidence = weighted
min of the pieces actually used.
- Price: missing bars, % repaired rows (enable `history(repair=True)` as a toggle), stale quotes.
- Fundamental: denominator availability, statement-vs-`info` provenance, sector-formula fallback.
- Analyst: `numberOfAnalysts`.

### 6.2 Caching + runtime (`momentum_scanner.py`)
- Cache by data family with TTLs: **prices daily**, `info` daily, **statements weekly**,
  **revisions daily**, events daily. Cache dir under `backend/data/` (parquet/JSON).
- Use `yfinance.screen()` (≤250/call, paginate) as a **prefilter**, then batch
  `yf.download()` for prices, reserving per-ticker statement/analyst calls for finalists.
- Two-pass scan (Pass A per-name raw → Pass B cross-sectional) replaces the current single
  loop; fundamentals enrichment widened beyond top-50 but bounded by cache + finalist set.

---

## Phase 7 — Deferred (approximate, low-confidence)
- **Historical valuation percentiles**: reconstruct **quarterly** `quarter-end price ÷
  trailing-4Q EPS` (and P/B), positive denominators only, ≥12–20 quarters required, marked
  low confidence. Never presented as point-in-time clean.
- **Buyback yield**: `get_shares_full()` share-count change as a **proxy only** (also
  reflects dilution/SBC/M&A), low confidence.

---

## File-by-file change summary

| File | Change |
|---|---|
| `quant/src/alphadip_quant/momentum.py` | **New.** `MomentumConfig`, legacy + improved scorers, cross-sectional combiner, overextension. |
| `quant/src/alphadip_quant/factors.py` | Add `vol_adjusted_return`, `relative_strength`, overextension primitives. |
| `quant/src/alphadip_quant/score.py` | `score_momentum()` becomes a profile-dispatching wrapper; legacy logic moves to `momentum.py`. |
| `quant/src/alphadip_quant/datatypes.py` | `MomentumScore` gains `core_rank`, `overextension`, `overext_band`, `eligible` (optional). |
| `quant/src/alphadip_quant/momentum_backtest.py` | **New.** Monthly-rebalance / weekly-exit / next-open momentum engine + rank-decay exits. |
| `quant/src/alphadip_quant/__init__.py` | Export new symbols. |
| `backend/app/services/revisions.py` | **New.** Analyst revision score. |
| `backend/app/services/fundamentals.py` | Rewrite to statement-based quality + sector-relative valuation + financials routing. |
| `backend/app/services/sectors.py` | **New.** Symbol→sector + sector-ETF map (cached, static fallback). |
| `backend/app/services/confidence.py` | **New.** Price/fundamental/analyst confidence. |
| `backend/app/services/sell_signals.py` | Add ATR-trail + rank-decay soft exit + earnings event gate. |
| `backend/app/services/momentum_scanner.py` | Two-pass cross-sectional scan, `screen()` prefilter, per-family caching, wider enrichment. |
| `backend/app/models/schemas.py` | New fields: core_rank, overextension, band, revision/quality/valuation sub-scores, confidences, suggested size. |
| `backend/app/main.py` | Surface new fields on candidates/positions endpoints. |
| `frontend/src/components/Momentum*.jsx` | New columns/badges: overextension band, revision, valuation room, confidence, suggested size; stage-label update. |
| `Backtesting/` | Momentum entry point + ablation-grid runner + regime/cost-stress reporting. |
| `quant/tests/` | Golden legacy test, factor unit tests, cross-sectional + backtest tests. |

## Sequencing & checkpoints
1. **Phase 1 + 2 together** (signal refactor is meaningless without the harness to prove it).
   Checkpoint: P0 vs P1 ablation shows improved decile spread / lower post-entry drawdown.
2. **Phase 3**, re-run ablation (P3 must beat P1).
3. **Phase 4** (quality → sector valuation → financials), re-run ablation.
4. **Phase 5** exits/sizing, re-run.
5. **Phase 6** caching/confidence (perf + trust), then UI wiring throughout.
6. **Phase 7** only if the harness shows the deferred features add measurable value.

Each phase keeps `profile="legacy"` working as the fallback, and nothing gets authority over
real allocation until it clears the validation battery (DSR > 0.95, acceptable PBO) and a
shadow paper-trading period.
