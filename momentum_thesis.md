# AlphaDip Momentum System — Full Reference

## Overview

The momentum system is a distinct, parallel track from the mean-reversion (dip-buying) score.
It screens the S&P 500 for stocks in sustained uptrends, surfaces the top names as buy
candidates, and then monitors held positions with structured sell signals until exit.

The two systems share the same quant engine (`alphadip_quant`) but have completely separate
scoring functions, separate factor libraries, and separate UI panels.

---

## 1. Momentum Score (0–100)

**Source:** `quant/src/alphadip_quant/score.py` — `score_momentum()`
**Minimum history required:** 250 trading days (~1 year)

### 1.1 Factor Definitions

All factors are computed point-in-time safe (no look-ahead). Raw factor values are extracted
from the most recent row of a 2-year daily OHLCV panel.

| Factor | Function | Definition |
|---|---|---|
| `mom_12_1` | `F.mom_12_1(close)` | 12-month return excluding the last month: `close[-21] / close[-252] - 1`. Skipping the recent month removes short-term mean-reversion noise. |
| `dist_from_52w_high` | `F.dist_from_52w_high(close)` | `close / rolling_252d_max - 1`. Always in `[-1, 0]`. 0 = at the high. |
| `dist_from_50dma` | `F.dist_from_50dma(close)` | `close / SMA(50) - 1`. Positive = above MA. |
| `rsi_health_band` | `F.rsi_health_band(close)` | Binary: 1.0 if Wilder RSI(14) is in `[50, 75]`, else 0.0. |
| `golden_cross` | `F.golden_cross(close)` | Binary: 1.0 if SMA(50) > SMA(200) AND SMA(50) is rising vs. prior day. |
| `rsi_14` (full) | `F.rsi_wilder(close, 14)` | Used in penalty logic and displayed in the UI. Not a direct weighted input. |
| `days_above_50dma` | `F.days_above_50dma(close)` | Consecutive calendar days price has stayed above SMA(50). Used in penalty. |

### 1.2 Sub-Score Normalization

Each factor is mapped to a `[0, 100]` scale before weighting:

| Factor | Mapping |
|---|---|
| `mom_12_1` | `clip(50 + mom * 83, 0, 100)` → 0% return maps to 50; +60% maps to 100; −20% maps to ~17. Saturates at ±60% to avoid normal uptrends maxing out. |
| `dist_from_52w_high` | `clip(100 + dist * (100/0.30), 0, 100)` → at the high = 100; 30% below = 0. Linear. |
| `dist_from_50dma` | `clip(50 + dist * 300, 0, 100)` → at MA = 50; +10% above = 80; −10% below = 20. |
| `rsi_health_band` | `70 * in_band + 50 * (1 − in_band)` → in band = 70; out of band = 50. Modest +20 boost. |
| `golden_cross` | `65 * active + 40 * (1 − active)` → active = 65; inactive = 40. +25 regime flag. |

### 1.3 Weighted Composite

```
raw_composite = 0.30 * s_mom_12_1
              + 0.25 * s_dist_52w_high
              + 0.20 * s_dist_50dma
              + 0.15 * s_golden_cross
              + 0.10 * s_rsi_health_band
```

Design rationale: 12-1 momentum and proximity-to-highs dominate (55% combined) because they
are the most predictive academic momentum signals. Distance from 50dma captures recent price
structure. Golden cross is a regime qualifier. RSI band is a health check, not a primary driver.

### 1.4 Penalty Adjustments (subtract from raw_composite)

Penalties are cumulative and target stocks that are technically rallying but show exhaustion:

| Condition | Penalty |
|---|---|
| RSI(14) > 80 | −20 pts |
| RSI(14) 75–80 | −10 pts |
| `dist_from_52w_high` > −0.02 (within 2% of ATH) | −25 pts |
| `dist_from_50dma` > 0.25 (>25% above 50dma) | −20 pts |
| `dist_from_50dma` > 0.15 (>15% above 50dma) | −8 pts |
| `days_above_50dma` > 150 | −15 pts |
| `days_above_50dma` 100–150 | −5 pts |

### 1.5 Bonus Adjustments (add to raw_composite)

| Condition | Bonus |
|---|---|
| Price recovered +1% to +5% over the last 10 days AND still above 50dma | +10 pts |

This rewards a recent, constructive pullback-and-recovery pattern.

### 1.6 Final Score

```
score = clip(raw_composite − penalty + bonus, 0, 100)   [rounded to nearest integer]
```

**Calibration target:** Most S&P 500 names should land 30–80. Only true breakouts cross 90.

---

## 2. Stage Labels

Assigned after scoring based on the composite score plus component checks. Precedence is
evaluated top-to-bottom; first matching rule wins.

| Stage | Rule |
|---|---|
| **No Trend** | SMA(50) is NOT above SMA(200) — no trend regime. Overrides all score levels. |
| **Stretched/Late** | Any of: RSI(14) > 80, within 2% of 52w high, >25% above 50dma, >150 days above 50dma. High score but chase risk. |
| **Strong Rally** | Score ≥ 80, no exhaustion signs. |
| **Pullback in Uptrend** | Score ≥ 65 AND `dist_from_52w_high` between −7% and −3% (buyable dip in an uptrend). |
| **Trending** | Score ≥ 65 (but not in pullback zone). |
| **Neutral** | Score ≥ 50. |
| **No Trend** | Score < 50. |

---

## 3. Quality Overlay (Fundamentals)

**Source:** `backend/app/services/fundamentals.py`

Fundamentals are fetched from yfinance (`Ticker.info`) for the **top 50 candidates by momentum
score only**. Stocks ranked 51+ receive `UNKNOWN`. This keeps scan time to ~3–4 minutes total.

### 3.1 Inputs

- `trailingPE` — trailing 12-month price-to-earnings ratio
- `revenueGrowth` — YoY revenue growth (decimal, e.g. 0.15 = +15%)

### 3.2 Quality Rubric (first match wins)

| Grade | Condition |
|---|---|
| **STRONG** | PE ≤ 30 AND revenue growth ≥ 15% |
| **GOOD** | PE ≤ 40 AND revenue growth ≥ 5% |
| **FAIR** | PE ≤ 60 AND revenue growth > 0% |
| **POOR** | PE > 60, or shrinking revenue, or loss-making with no growth signal |
| **UNKNOWN** | Both fields unavailable (outside top 50 or data missing) |

**No-PE fallback:** When PE is unavailable (often a loss-making company), quality is derived
from revenue growth alone: ≥20% growth → GOOD; ≥5% → FAIR; negative → POOR.

**No-growth fallback:** When only PE is available: PE ≤ 25 → GOOD; PE ≤ 40 → FAIR; else POOR.

The hover tooltip on each quality badge in the table shows the specific PE and revenue growth
values and the reason string.

---

## 4. Candidates Table — Columns Displayed

The scan returns up to the full S&P 500 universe; the UI fetches the top 20 by default.

| Column | Source | Notes |
|---|---|---|
| **#** | Rank by score | Descending |
| **Ticker** | Symbol | |
| **Score** | `score_momentum()` | 0–100 integer |
| **Stage** | `_stage_label()` | Color-coded badge |
| **Quality** | `fetch_fundamentals()` | Color-coded badge; hover for detail |
| **P/E** | `trailing_pe` | Trailing 12-month; N/A if unavailable |
| **Rev Growth** | `revenue_growth_yoy` | YoY, color-coded green/red |
| **Last Close** | `ms.last_close` | USD, formatted |
| **Below 52W High** | `dist_from_52w_high` | e.g. −8.3% = 8.3% below the 52w high |
| **vs 50dma** | `dist_from_50dma` | e.g. +5.1% = 5.1% above the 50dma |
| **12-1 Momentum** | `mom_12_1` | 12-month return exc. last month |
| **RSI(14)** | `rsi_14` | Wilder RSI |
| **Action** | — | "Mark Bought" button |

### 4.1 Top Picks Filter

A toggle above the table narrows the list to stocks that pass **both**:
- Momentum score ≥ 85
- Quality is GOOD or STRONG

This is the "actionable buy list" — names with strong price action AND defensible fundamentals.

### 4.2 Sortable Columns

Score, Quality, P/E, Rev Growth, Last Close, Below 52W High, vs 50dma, 12-1 Momentum,
RSI(14). Clicking a column header toggles ascending/descending.

---

## 5. Entering a Position (Mark Bought)

Clicking **Mark Bought** on a candidate opens a modal with three fields:

| Field | Default | Notes |
|---|---|---|
| Entry price (USD) | Candidate's last close | Editable; must be > 0 |
| Entry date | Today's date | Editable |
| Notes | Empty | Optional free text |

The position is stored in the position store and immediately appears in **My Momentum Positions**.
The trailing stop price is set at entry and tracks upward as the high-since-entry rises.

---

## 6. Position Tracking — Columns Displayed

Once a position is added it appears in the open positions table with live fields pulled on
every scan:

| Column | Source | Notes |
|---|---|---|
| **Symbol** | — | |
| **Entry** | Entry price from modal | USD |
| **Current** | Latest close from last scan | USD |
| **Return** | `(current − entry) / entry` | %, color-coded green/red |
| **High** | `high_since_entry` | Highest price observed since entry; used for trailing stop |
| **Trail Stop** | `high_since_entry × 0.80` | 20% off high — SELL_HARD if current ≤ this |
| **Score** | `current_score` | Latest momentum score from last scan |
| **Stage** | `current_stage` | Latest stage label from last scan |
| **Biweekly** | `biweekly` signal | HOLD / WATCH / SELL_SOFT / SELL_HARD + reason |
| **Monthly** | `monthly` signal | Same scale |
| **Biweekly (today)** | On-demand | Appears after clicking "Check Today" |
| **Monthly (today)** | On-demand | Hypothetical verdict using today's score |

### 6.1 Closed Positions History

Toggled with a "Show History" button. Columns: Symbol, Entry Date, Exit Date, Entry Price,
Exit Price, Return %, Exit Reason.

---

## 7. Sell Signal Rules

**Source:** `backend/app/services/sell_signals.py`

Two parallel cadences (biweekly and monthly) run independently. Live daily checks can
override both and take immediate precedence.

### 7.1 Cadence Definitions

| Cadence | Trigger Date |
|---|---|
| **Biweekly** | Every other Friday (even ISO week number) |
| **Monthly** | Last trading day of each calendar month |

On each scan that falls on an anchor date, the current momentum score is appended to that
position's score history buffer. Buffers are capped at 130 biweekly readings (~5 years) and
60 monthly readings (~5 years).

### 7.2 Cadence Signal Logic (per buffer)

| Condition | Signal |
|---|---|
| 0 readings in buffer | HOLD (warming_up=true) — "No reading yet" |
| 1 reading, score < 40 | WATCH (warming_up=true) — "1 of 2 readings" |
| 1 reading, score ≥ 40 | HOLD (warming_up=true) — "1 reading so far" |
| Last 2 readings both < 40 | **SELL_SOFT** — score is deteriorating |
| Only last reading < 40 | **WATCH** — first weak reading, watching for confirmation |
| Last reading ≥ 40 | **HOLD** |

The threshold is 40 (not the buy threshold of 85). Selling is triggered by momentum
deterioration, not by the absence of buy-strength.

### 7.3 Live Daily Overrides (SELL_HARD)

These are checked on every page load and override both cadence signals when triggered:

| Event | Condition | Override |
|---|---|---|
| **Trailing stop hit** | `current_price ≤ high_since_entry × 0.80` | Both biweekly and monthly → SELL_HARD |
| **Death cross** | SMA(50) < SMA(200) | Both biweekly and monthly → SELL_HARD |

The SELL_HARD reason string shows the exact prices involved (e.g. "Trailing stop hit:
$142.30 ≤ $148.00 (20% off high $185.00)").

### 7.4 Signal Badges in UI

| Badge | Color | Meaning |
|---|---|---|
| HOLD | Green | Score healthy — keep holding |
| WATCH | Amber | Score < 40 on last reading; 1 of 2 needed for soft sell |
| SELL_SOFT | Orange | Score < 40 for 2 consecutive cadenced readings |
| SELL_HARD | Red | Trailing stop hit OR death cross — exit now |
| HOLD ⓘ (warming) | Muted | Buffer has < 2 readings; verdicts are provisional |

### 7.5 Check Today (On-Demand)

The "Check Today" button runs a hypothetical: today's current score is temporarily appended
to each cadence buffer (in memory, not persisted) and the cadence rules re-run. The result
appears as two extra columns ("Biweekly (today)" and "Monthly (today)"). The snapshot
clears when the positions table is reloaded.

---

## 8. Scan Mechanics

**Source:** `backend/app/services/momentum_scanner.py`

| Property | Value |
|---|---|
| Universe | S&P 500 (loaded from `sp500_universe.py`) |
| Price history | 2 years daily OHLCV via yfinance |
| Scan trigger | On-demand only — "Refresh Scan" button |
| Scan time | ~3–4 minutes (price phase + top-50 fundamentals phase) |
| Inter-batch pause | 1 second every 25 symbols (yfinance rate-limit courtesy) |
| Cache | `backend/data/momentum_scores_cache.parquet` |
| Cache write | Atomic temp-file replace; always fully regenerated |
| Min history to score | 250 trading days; symbols with less are skipped |

### 8.1 Scan Progress Bar

The UI polls the backend every 1 second during a scan and displays:
- Phase label (price scan vs. fundamentals enrichment)
- Processed / total count and percentage
- Elapsed time

### 8.2 Two-Phase Scan

1. **Price phase** — iterate all ~500 symbols: fetch history → build panel → `score_momentum()`
   → write row to results. Progress fires every symbol.
2. **Fundamentals phase** — re-sort results by score; call `fetch_fundamentals()` for the top
   50 rows only. Adds trailing PE and revenue growth to those rows. Separate progress callback.

Results are written as a single sorted parquet file after both phases complete.

---

## 9. Data Flow Summary

```
yfinance (2y daily)
        |
   build_panel()               <- quant package
        |
  score_momentum()             <- 5 factors → weighted composite → penalty/bonus → score + stage
        |
  [top 50 only]
  fetch_fundamentals()         <- trailing PE + revenue growth → quality grade
        |
  momentum_scores_cache.parquet
        |
  GET /api/momentum/candidates <- served to frontend
        |
  MomentumCandidates table     <- candidates display + "Mark Bought"
        |
  PositionStore (JSON)         <- stores entry price, date, notes, high_since_entry, score_history
        |
  compute_signal()             <- biweekly + monthly cadence signals + live SELL_HARD checks
        |
  MomentumPositions table      <- position tracking display
```
