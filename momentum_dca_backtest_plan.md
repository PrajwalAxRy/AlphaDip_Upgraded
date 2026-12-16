# Survivorship-Aware Momentum DCA Backtest — Modification Plan

## Goal (from the request)
A 5-year momentum backtest that:
1. Uses the **point-in-time S&P 500 membership** for each date (no static present-day list).
2. **Bi-monthly contributions** on **week-2 and week-4** (day-of-month 8 & 22), buying the
   **top-2 ranked** momentum names each window, **averaging into existing** holdings.
3. **Sells** held names per the existing sell mechanism (ATR-trail, rank-decay, death-cross,
   20% trailing stop) — freed cash is redeployed at the next window.
4. Benchmarks against **DCA into SPY**: the same dollars invested on the same week-2/week-4
   dates, buy-and-hold.
5. **Monthly analysis** of the equity curve and returns.

## Hard data constraint (verified, must be stated up front)
- yfinance returns **no price history for delisted/acquired tickers** (tested: FRC, SIVB,
  ATVI, XLNX, CERN, DISCA, FBHS all empty). Free Stooq is anti-bot blocked.
- **Chosen approach: yfinance-only, membership-correct.** The universe at each date is the
  *real historical* S&P 500 set, but names that delisted have no prices and drop out. This
  is **strictly better than today's static-current list** (it removes look-ahead on the
  universe and includes names that were members then but aren't now, *if still listed*), yet
  it is **not fully survivorship-free** — the failed/acquired names are still missing.
- The backtest must therefore **quantify and report** the residual bias: how many member-days
  had price data, and which member names were dropped for lack of data. Honesty over a
  hidden-bias hero number.

---

## Part A — Historical S&P 500 membership (point-in-time)

### A1. New: `backend/app/services/sp500_history.py`
Reconstruct membership by walking the Wikipedia "changes" table backward from today's list.
- Scrape two tables from `List_of_S%26P_500_companies`:
  - the current **constituents** table (already done in `sp500_universe.py` — reuse the
    bs4 approach), and
  - the **"Selected changes to the list"** table: columns `Date`, `Added (Ticker)`,
    `Removed (Ticker)`.
- Algorithm: `members = set(current_list)`; iterate changes newest→oldest. For a change on
  date `D`: a name **Added** on `D` was *not* a member before `D` → discard it as we go back;
  a name **Removed** on `D` *was* a member before `D` → add it back. Snapshot the set keyed
  by the change boundaries.
- Public API:
  - `members_on(d: date) -> set[str]` — membership as of a date.
  - `union_in_range(start, end) -> set[str]` — every ticker that was ever a member in the
    window (the price-fetch list).
  - `changes() -> list[dict]` — the raw timeline.
- Ticker normalization: Wikipedia dots → yfinance hyphens (`BRK.B`→`BRK-B`); track renames.

### A2. New: committed timeline `backend/data/sp500_membership.json`
- Built once by a CLI so the backtest is **reproducible and offline** (no live scrape each
  run). Schema: `{ "as_of": ISO, "current": [...], "changes": [{date, added, removed}, ...] }`.

### A3. New: `backend/scripts/build_sp500_history.py`
- One-time/refresh builder: scrape → reconstruct → write the JSON. Prints coverage stats
  (n changes, earliest date, n unique tickers ever seen).

### A4. Caveats (documented in module + output)
- Wikipedia "changes" table is good but not perfect (occasional missing/edited rows,
  same-day multi-changes, ticker reuse). Reconstruction error grows the further back you go.
  Over a 5-year window it is acceptable for research; flag it.

---

## Part B — Price data for the union universe + coverage reporting

### B1. Modify `Backtesting/data_loader.py`
- Add `fetch_universe(symbols, start, end, extra_lookback_days=420)` that batches the union
  set (~600–700 names) through the existing cached `fetch_data`, plus SPY and the sector
  ETFs (XLK…XLU) used for relative strength.
- Return both the data dict AND a **coverage report**: which requested symbols returned data,
  which were empty (the delisted gap), row counts, and date spans.

### B2. Coverage metric (new helper)
- `membership_coverage(members_by_date, data)` → fraction of (date, member) pairs for which
  a price exists. This is the headline "how survivorship-biased is this run" number, printed
  with the results.

---

## Part C — Momentum DCA backtest engine

### C1. Modify `quant/src/alphadip_quant/momentum_backtest.py`
Add a **contribution/DCA mode** alongside the existing rotation mode (default stays
`rotation`, so current tests/behavior are untouched). New `MomentumExecConfig` fields:
- `mode: str = "rotation"` → add `"dca"`.
- `rebalance: str` → support `"custom_weeks"` with `week_starts: tuple = (8, 22)` (week-2 &
  week-4). Port `_month_window_days` + `week_starts_from_weeks` from `backtest.py`
  (or import them — they already implement exactly the 8/22 windows).
- `contribution_per_window: float = 250.0`.
- `max_new_per_window: int = 2` (top-2).
- `average_into_existing: bool = True` (per decision — deploy into current top-2 even if
  already held).
- `fractional_shares: bool = True`.
- `members_provider: Callable[[pd.Timestamp], set[str]] | None = None` — point-in-time
  membership filter applied to the candidate set on every buy/check date.

### C2. DCA loop (new branch in `run_momentum_backtest`)
Per master calendar date:
1. **Membership-exit first:** any held name that is *no longer a member* on this date →
   force-sell at next open (`exit_reason="left_index"`). Also force-sell if its price series
   has ended (delisted/data gap) → mark at last available close (`exit_reason="delisted"`).
2. **Exit checks** (weekly, reuse existing logic): ATR-trail, rank-decay (below universe
   median for N consecutive checks), death-cross (50<200), 20% trailing stop. Proceeds → cash.
3. **Entry windows** (week-2/week-4): `cash += contribution`; record the contribution
   `{date, amount}`; rank **eligible point-in-time members** via `score_universe` (the same
   cross-sectional Pass B the live scanner uses); take the top-2 (eligible, `band != "wait"`,
   in membership); split the **entire cash pool** across them (averaging into existing
   allowed), fractional shares, costs applied at next open.
4. Mark-to-market daily; cash carried.
- Final: mark/close remaining positions at the last available close.
- Reuse: `Trade`, `_cost`, `score_universe`, `F.atr`, the rank-decay counter logic.

### C3. Diagnostics additions
`contributions` list (for XIRR/SPY), `total_contributed`, exit-reason histogram (incl.
`left_index`/`delisted`), turnover, avg holding period, and the survivorship `coverage`.

---

## Part D — SPY DCA benchmark + metrics

### D1. Benchmark
Reuse `backtest_metrics.spy_buy_and_hold(contributions, spy_close, equity_dates,
commission_bps, slippage_bps)` — it already invests the same $ on the same dates into SPY,
buy-and-hold, and returns SPY equity + CAGR/IRR/total-return/maxDD. Exactly the apples-to-
apples the request asks for.

### D2. New: `quant/src/alphadip_quant/momentum_metrics.py` (or extend `backtest_metrics`)
A DCA metrics function combining:
- **TWR** (Modified-Dietz, contributions removed) → Sharpe, CAGR, maxDD via existing
  `_twr_returns` / `_cagr` / `_max_drawdown`.
- **Money-weighted** XIRR over the contribution stream via existing `xirr`.
- **Trade stats** (win rate, avg winner/loser, profit factor, expectancy) via existing
  `compute_metrics`.
- Side-by-side **vs SPY DCA**.

---

## Part E — Runner + reporting

### E1. New: `Backtesting/momentum_dca_backtest.py`
- Load membership JSON → `members_on` / `union_in_range`.
- Fetch 5y + lookback prices for the union universe + SPY + sector ETFs (cached).
- Build panels with each name benchmarked to its **sector ETF** (relative strength), SPY
  fallback.
- Run the DCA backtest (week-2/week-4, top-2, contributions, sells, membership filter).
- Run SPY DCA benchmark on the same contribution stream.
- **Report:**
  - Strategy vs SPY: total return on contributions, CAGR (TWR), **XIRR (money-weighted)**,
    Sharpe, maxDD, #trades, win rate, turnover, avg holding days.
  - **Monthly analysis:** month-end equity curve + monthly return table (strategy vs SPY).
  - **Coverage report:** members in window, names with price data, member-days covered %,
    list of dropped (delisted) names — the survivorship caveat, quantified.
  - JSON dump for the record.
- UTF-8 stdout (the existing data_loader prints a `→` that crashes cp1252; set
  `PYTHONUTF8=1` or fix the print).

### E2. Parameters (defaults, all overridable via CLI flags)
- Window: last 5 years (`start = today − 5y`, with ~420 extra lookback days so the 252-day
  momentum is defined from day 1).
- `contribution_per_window = 250`, `week_starts = (8, 22)`, `max_new_per_window = 2`.
- Costs: 10 bps/side default; also report 0 and 25 bps.

---

## Part F — Tests
- `sp500_history`: offline reconstruction from a synthetic changes table (add/remove walk-back
  correctness, normalization, `members_on` boundaries).
- DCA engine: synthetic panels + contributions → verifies contributions recorded, top-2
  cap, averaging into existing, **forced membership-exit**, **delisting force-close**, and
  SPY-DCA benchmark wiring.
- Coverage metric: synthetic membership + partial data → correct covered %.

---

## File-by-file summary
| File | Change |
|---|---|
| `backend/app/services/sp500_history.py` | **New.** Wikipedia changes → point-in-time membership (`members_on`, `union_in_range`). |
| `backend/scripts/build_sp500_history.py` | **New.** One-time builder → committed JSON. |
| `backend/data/sp500_membership.json` | **New.** Reconstructed, committed timeline (reproducible/offline). |
| `Backtesting/data_loader.py` | Union-universe fetch + coverage report. |
| `quant/src/alphadip_quant/momentum_backtest.py` | Add DCA mode: custom_weeks (8/22), contributions, top-2, average-into-existing, membership filter, membership/delisting exits. |
| `quant/src/alphadip_quant/momentum_metrics.py` | **New.** DCA metrics: TWR + XIRR + trade stats vs SPY DCA. |
| `quant/src/alphadip_quant/__init__.py` | Export new symbols. |
| `Backtesting/momentum_dca_backtest.py` | **New.** Runner: membership-aware DCA backtest + SPY DCA benchmark + monthly analysis + coverage report + JSON. |
| `quant/tests/` + `backend/tests/` | Membership reconstruction, DCA engine, coverage tests. |

## Sequencing
1. **A** membership reconstruction + committed JSON + tests.
2. **C + D** DCA engine + metrics + tests (synthetic, offline).
3. **B + E** union fetch + runner + SPY benchmark + coverage report.
4. **Run it** (network: ~600 tickers over 5y, cached) and report strategy-vs-SPY + monthly
   analysis + the survivorship coverage caveat.

## Sanity-check corrections folded in (post-review)
1. **Bias direction is OPTIMISTIC** — names with no price data are never bought, so the
   strategy dodges the failures (SVB/FRC→0) for free; returns are overstated vs an unbiased
   SPY. Report headline: *strategy < SPY = robust; strategy > SPY = suspect.*
2. **Cash deployment = Option C (literal):** each window deploys the ENTIRE cash pool
   (contribution + any sale proceeds) split across the top-2, **no per-name cap**. Most
   concentrated / highest-variance; matches the request verbatim. Flag the concentration.
3. **Parser robustness (verified against live table#changes, 401 rows):** skip the 2-row
   header; rows are `[Effective Date, Added Ticker, Added Security, Removed Ticker,
   Removed Security, Reason]`; handle ragged rows (add-only / remove-only → blank ticker
   cells), rowspan-collapsed dates (reuse last date), same-day multi-changes, dots→hyphens.
4. **Future-dated changes:** the table contains changes effective AFTER today. `members_on(d)`
   = scraped-current with every change whose `effective_date > d` reversed (remove the added,
   re-add the removed), processed newest→oldest. This uniformly handles future changes and
   pins an explicit `as_of`.

## Honest expectation
This delivers a **membership-correct, price-incomplete** 5-year backtest with proper DCA,
active sells, and a SPY-DCA benchmark — a real improvement over the current static-universe
run. It will **not** be fully survivorship-free (the failed/acquired names have no yfinance
prices); the coverage report makes the residual bias explicit. A genuinely bias-free result
would require a paid delisted-data source (Sharadar/Polygon/Tiingo/Norgate), which can be
slotted in later behind the same `data_loader` adapter without touching the engine.
