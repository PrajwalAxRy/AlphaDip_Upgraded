# Deep Review of the yfinance Momentum-Screener Modification Plan

## Executive summary

The assistant’s plan is **directionally strong but not fully correct or complete**. Its best ideas are the shift toward **risk-adjusted momentum**, the addition of a separate **overextension layer**, the move to **sector-specific valuation**, and the use of **earnings/revision information** rather than relying on raw P/E plus price strength alone. Those upgrades are broadly consistent with how major momentum index providers describe their methodologies: S&P’s momentum indices use **12-month price change excluding the most recent month** and then adjust that momentum value by volatility, while MSCI describes its momentum indexes as selecting securities with the highest momentum scores based on **risk-adjusted performance** and explicitly frames crash mitigation and turnover reduction as design goals. citeturn12view0turn12view1turn43view0

The largest weakness in the prior plan is that it implicitly treated **historical valuation percentiles from yfinance** as if they were straightforward, point-in-time-clean features. They are **not**. yfinance documents methods for current `info`, current TTM and quarterly statements, analyst estimates/revisions, events, screen queries, and share-count history, but it does **not** document a historical archive of Yahoo quote-summary fields or a point-in-time fundamentals database. That means own-history valuation percentiles are feasible only as **reconstructed approximations**, not as a high-confidence institutional-grade feature. yfinance also states that it is an open-source wrapper over Yahoo’s public APIs, intended for research/educational use, and reminds users that Yahoo Finance data is intended for personal use only. citeturn41view0turn4view0

Relative to your **current** system, the most urgent change is to stop treating “near the 52-week high” as automatically late. Your current methodology explicitly subtracts **25 points** for being within 2% of the 52-week high and can label such names **Stretched/Late** even when they are otherwise strong; it also still uses only `trailingPE` and `revenueGrowth` from `Ticker.info` for the top 50 names, and it hard-exits on a 20% trailing stop or death cross. Those simplifications were acceptable for a first version, but they are exactly where false positives and missed winners can come from. fileciteturn0file0

The first implementation passes I would prioritize are: **statement-based quality**, **analyst revisions**, **sector-relative valuation**, **overextension as an entry throttle rather than a veto**, and a **bias-aware backtest harness**. The pieces I would explicitly **defer** are daily historical valuation percentiles, buyback-yield estimation as a core signal, and any heavy reliance on analyst price targets. yfinance can support most of the proposed plan, but not all parts at the same confidence level. citeturn41view0turn39view0turn9view0turn33view0

| Recommendation | Verdict | yfinance-only feasibility | Expected impact | Implementation effort | Priority |
|---|---|---:|---:|---:|---|
| Momentum score changes | Correct, but simplify and rank cross-sectionally | High | 4/5 | 2/5 | High |
| Overextension score | Correct, but use as entry timing/sizing gate | High | 4/5 | 2/5 | High |
| Valuation room current cross-section | Correct | Medium | 4/5 | 3/5 | High |
| Historical valuation percentiles | Only partially correct; approximate only | Low-Medium | 2/5 | 5/5 | Later |
| Sector-specific valuation | Mandatory | Medium | 5/5 | 3/5 | High |
| Revision and earnings score | Best incremental addition | Medium | 5/5 | 3/5 | High |
| Quality score | Correct, but compute from statements, not mostly from `info` | Medium | 4/5 | 3/5 | High |
| Entry and exit rules | Correct, but add rank-decay exits and event handling | High | 4/5 | 2/5 | High |
| Position sizing | Correct, but simplify to vol-based sizing with caps | High | 3/5 | 2/5 | Medium |
| Backtesting plan | Necessary but incomplete; biggest gap | Low-Medium | 5/5 | 5/5 | Highest |
| yfinance confidence scoring | Correct and valuable | High | 4/5 | 2/5 | High |
| Implementation roadmap | Right ingredients, wrong order | High | 4/5 | 1/5 | Highest |

The feasibility assessments below are grounded in the current AlphaDip momentum reference, the yfinance API documentation and advanced docs, S&P/MSCI momentum methodology notes, NBER evidence on momentum crash risk, and Damodaran’s treatment of financial-firm valuation. fileciteturn0file0 citeturn41view0turn21view1turn12view0turn43view0turn9view0turn33view0

## Overall verdict on the proposed plan

Your current system already has a respectable **price-only core**. It uses 12-1 momentum, distance from the 52-week high, distance from the 50-day average, an RSI health band, a golden-cross flag, and exhaustion penalties; it computes factors point-in-time-safe from two years of daily OHLCV, enriches only the top 50 momentum names with `trailingPE` and `revenueGrowth`, and monitors positions with cadence-based soft signals plus hard overrides from a 20% trailing stop and a death cross. That is a defensible prototype and, importantly, it is computationally bounded enough to run in roughly 3–4 minutes. fileciteturn0file0

The prior assistant plan correctly recognized the three largest problems in that design. First, the **quality overlay is too shallow** for financials, cyclicals, and growth names, because P/E plus revenue growth is not a sector-aware framework. Second, the **near-high penalty is too blunt** for a momentum strategy. Third, the system is missing a true **“valuation room”** concept that distinguishes between a rally with further room and a rally that has already mostly been re-rated. Those are all real gaps. fileciteturn0file0

Where the prior plan became overstated was in blurring the line between what is **conceptually desirable** and what is **cleanly implementable with yfinance alone**. yfinance clearly exposes methods for price history, statement tables, analyst tables, events, screen queries, share histories, and sector/industry objects. But its docs are narrower than the plan implied: `get_info()` is documented only as returning a dict, and the docs do not commit to a stable key-by-key schema for quote-summary fields; by contrast, analyst tables have explicit documented columns, and statement/history methods are much more stable at the method level. That difference should shape the order of implementation. citeturn27view0turn27view1turn41view0

A second incompleteness is **backtesting realism**. The current system scans a static S&P 500 universe from `sp500_universe.py`. If you backtest the proposed plan against current constituents only, you are introducing classic benchmark look-ahead and survivorship bias. A published study on benchmark look-ahead bias found that using end-of-period S&P 500-style constituents can materially overstate performance, and S&P’s own methodology disclaimer warns that back-tested results can reflect hindsight and survivor/look-ahead bias if history is not constructed with actual historical constituent data. fileciteturn0file0 citeturn28academia2turn44view0

## Technical signal layer

The prior recommendation to upgrade the price model is **correct**, but it should be made **simpler than originally proposed**, not more complex. S&P’s own methodology already points to the right anchor: use **12-month price change excluding the most recent month**, and volatility-adjust it. MSCI’s public factor page also emphasizes **risk-adjusted performance**, not a kitchen-sink stack of overlapping technical indicators. That means your current 12-1 signal is already aligned with standard momentum design, but the next step should be to **reduce redundancy**, not multiply it. citeturn12view0turn12view1turn43view0

The single highest-value technical correction is to remove the blanket logic that “within 2% of the 52-week high = late.” Your current methodology explicitly applies a -25 penalty there. That makes sense for a chase-risk warning, but it is not a good **core-ranking rule**. Standard momentum implementations generally select the strongest names by past price performance, which often means names close to highs. The better architecture is to let **core momentum rank** identify leaders, then let a separate **overextension module** decide whether the trade is buy-now, half-size, or wait-for-pullback. fileciteturn0file0 citeturn12view0turn43view0

```mermaid
flowchart LR
    A[Repaired daily OHLCV] --> B[Core momentum rank]
    A --> C[Overextension gate]
    D[Analyst revisions] --> E[Fundamental confirmation]
    F[Quarterly and TTM statements] --> E
    F --> G[Sector-aware valuation]
    B --> H[Composite rank]
    E --> H
    G --> H
    C --> I[Entry timing and size]
    H --> I
    I --> J[Portfolio with sector and risk caps]
```

I would therefore replace the technical stack with a smaller structure like this:

```text
Core Momentum Rank
= 0.50 * z(12-1 return / 252d vol)
+ 0.20 * z(6-1 return / 126d vol)
+ 0.15 * z(relative strength vs sector ETF)
+ 0.15 * z(-distance from 52-week high)

Trend Gate
= close > 200DMA
  and 50DMA > 200DMA
```

That is closer in spirit to S&P’s volatility-adjusted momentum construction, preserves your existing 12-1 intuition, and avoids baking too much of the same information into parallel features like `3m`, `6m`, `52w high`, `50DMA`, `golden cross`, and `RSI` all at once. The open-ended parameters worth testing are the 6-month weight, whether `dist_from_52w_high` adds incremental value once 12-1 is present, and whether the gate should require only `close > 200DMA` or also `50DMA > 200DMA`. citeturn12view0turn12view1turn43view0

The proposed **overextension score** is also a good addition, but only if you treat it as an **entry-risk control**, not as a broad alpha factor. Momentum crashes are real and can be severe, particularly around panic-and-rebound regimes, so an overextension layer is justified. But if you over-penalize extension inside the ranking engine, you often end up systematically under-owning your strongest names. A better formula is:

```text
Overextension
= 0.35 * percentile((close - MA20) / ATR20)
+ 0.25 * percentile((close - MA50) / ATR20)
+ 0.20 * percentile(RSI14)
+ 0.20 * percentile(21d return)
```

Then use policy bands such as **0–60 = normal**, **60–80 = reduced size / buyable only with strong revisions**, **80+ = wait**. The parameters to tune are ATR window 14 vs. 20, whether MA20 or MA50 is more useful, and whether the top band should start at 75, 80, or 85. This is also straightforward with yfinance because it requires only daily OHLCV from `history()` or `download()`. citeturn9view0turn41view0turn4view0

On **entry and exit rules**, the prior plan was directionally right but still incomplete. Your current cadence-based sell system is a good operator interface, but for model validation you should add a **rank-decay exit** alongside price-based exits. A practical rule is: hard exit if `close < max(ATR trail, 200DMA)`; soft exit if the composite rank falls below the universe median for two weekly checks. That combines your current price-deterioration intuition with the fact that momentum is fundamentally a **relative ranking strategy**, not merely a stop-loss strategy. Given documented momentum crash risk, that combination is more robust than using only a trailing stop or only a death cross. fileciteturn0file0 citeturn9view0turn43view0

For **position sizing**, the recommendation to add a sizing model is correct, but I would simplify it. Avoid a long chain of “+1% if this, -1% if that.” With a yfinance-only stack, a cleaner rule is:

```text
raw_weight_i ∝ 1 / vol_63d
cap each name at 5%
cap each sector at 20%
normalize across approved names
```

If you prefer ATR-based sizing, use a fixed dollar-risk framework such as `shares = risk_budget / (2.5 * ATR20)`. That is easier to test, easier to explain, and less fragile than a heavily heuristic additive sizing rule. It also uses only price history, which is your highest-confidence yfinance input. citeturn41view0turn21view1

## Fundamental and valuation layer

This is where the prior plan was **most important** and also where it needs the most refinement. The move from `trailingPE + revenueGrowth` to a broader set of quality, valuation, and revision signals is absolutely correct. Your current quality badge is too coarse, especially because it is populated only for the top 50 candidates and only from two `Ticker.info` keys. That is almost guaranteed to misclassify banks, capital markets firms, software companies, semis, and cyclicals. fileciteturn0file0

The best near-term improvement is to make **analyst revisions** your first new non-price feature, not historical valuation percentiles. yfinance explicitly documents the following analysis tables and columns: `get_earnings_estimate()` with `numberOfAnalysts`, `avg`, `low`, `high`, `yearAgoEps`, and `growth`; `get_revenue_estimate()` with `numberOfAnalysts`, `avg`, `low`, `high`, `yearAgoRevenue`, and `growth`; `get_eps_revisions()` with `upLast7days`, `upLast30days`, `downLast7days`, and `downLast30days`; `get_eps_trend()` with `current`, `7daysAgo`, `30daysAgo`, `60daysAgo`, and `90daysAgo`; and `get_earnings_history()` with `epsEstimate`, `epsActual`, `epsDifference`, and `surprisePercent`. That is exactly the kind of structured revision data a free momentum model can use. citeturn41view0

A good revision score would look like this:

```text
Revision Score
= 0.35 * z((current EPS trend - 30daysAgo) / max(|yearAgoEps|, small_number))
+ 0.25 * z((upLast30days - downLast30days) / (upLast30days + downLast30days + 1))
+ 0.20 * z(revenue_estimate_growth)
+ 0.10 * z(avg surprisePercent over last 2 reports)
+ 0.10 * z(log1p(numberOfAnalysts))
```

This is better than a target-price signal because yfinance’s documented `analyst_price_targets` output is only a compact dict with `current`, `low`, `high`, `mean`, and `median`, which is too shallow to deserve much score weight. Use target prices, if at all, as a UI diagnostic rather than a core factor. citeturn41view0

The next improvement should be a **statement-based quality score**. yfinance documents yearly, quarterly, and TTM income statement, balance sheet, and cash-flow methods, which means you can compute live metrics from statements rather than depending mainly on `info`. The key caveat is that the **method** is documented, but the row-level schema is not fully standardized in the docs, so parsing line items will require a mapping layer and issuer-level fallbacks. That still makes statements much better for a robust model than a thin `info`-only approach. citeturn41view0turn27view0

For non-financials, I would start with a compact quality score such as:

```text
Quality Score
= 0.25 * z(revenue growth)
+ 0.20 * z(operating margin or margin trend)
+ 0.20 * z(ROE or ROIC proxy if available)
+ 0.15 * z(free-cash-flow margin)
+ 0.20 * z(balance-sheet safety)
```

For **financials**, the prior plan was correct to route them differently, and this is not optional. Damodaran’s treatment of banks, insurers, and investment banks emphasizes that cash flows, debt, and enterprise value are not comparable to non-financial firms in the usual way; he argues that financial firms are better approached with **equity valuation models**, with **ROE**, regulatory capital constraints, and relative multiples adapted to financials. That is exactly why a Goldman Sachs-type case can look acceptable on a headline P/E and still be poor on true valuation room. citeturn33view0

So I would operationalize sector-specific valuation like this:

```text
Financials Valuation
= 0.45 * z(-sector-relative P/B)
+ 0.30 * z(ROE or ROTCE)
+ 0.15 * z(-own-history quarterly P/B percentile)
+ 0.10 * z(dividend yield)

Non-Financials Valuation Room
= 0.35 * z(-sector-relative forward P/E)
+ 0.25 * z(FCF yield)
+ 0.20 * z(-own-history quarterly P/E percentile)
+ 0.20 * z(-sector-relative P/S or P/B, as applicable)
```

That is the right high-level design. The important correction is that **own-history percentiles should be quarterly and approximate**, not daily and presumed point-in-time clean. yfinance gives you quarterly statements, TTM snapshots, and share histories, but not a documented historical archive of `info` fields or historical valuation snapshots. So if you want own-history percentiles from yfinance alone, reconstruct them from **quarter-end prices aligned to quarterly statements**, use only positive denominators, require at least 12–20 quarterly observations, and mark the result **low confidence** when data are sparse. citeturn41view0turn26view0

That distinction matters. A reconstructed quarterly series like `quarter-end price / trailing four-quarter EPS` is feasible. A clean daily point-in-time P/E series is not something yfinance documents. The original plan was therefore right in concept but too casual about implementation risk. In practice I would phase this work as **sector-relative valuation first**, **historical percentile second**. citeturn41view0turn39view0

A related point: the earlier plan proposed **buyback yield** estimated from share-count change. This is feasible as a **proxy** because yfinance documents `get_shares_full(start=None, end=None)` and also exposes split history. But share-count change is not the same as pure buyback activity; it also reflects dilution, stock compensation, issuance, and M&A. So “buyback yield” from yfinance should be logged as a **share-count yield proxy** with lower confidence, not as a pristine capital-return measure. citeturn26view0turn41view0

## Data feasibility and engineering design

yfinance can support most of the proposed signal families, but not all with the same reliability. The best-supported parts are **price history**, **statement tables**, **documented analyst tables**, **event endpoints**, **share-count history**, and **screening queries**. The weakest parts are the undocumented schema inside `info`, the absence of documented field-level update SLAs, and the lack of a historical point-in-time fundamentals archive. yfinance’s own docs are clear that it is a public-API wrapper for research/educational use, not an enterprise market-data contract. citeturn4view0turn41view0

| Module | Recommended live metrics | Best yfinance path | Confidence | Complexity |
|---|---|---|---:|---:|
| Price momentum | 12-1, 6-1, vol, MA trend, ATR, ADTV | `history()` / `download()` with repaired daily bars | High | Low |
| Relative strength | vs. SPY and sector ETFs | `download()` / `history()` on stock + ETF set | High | Low |
| Overextension | ATR extension, RSI, 21d return percentile, streaks | `history()` | High | Low |
| Revisions | EPS trend delta, net revisions, revenue estimate growth, surprise quality | `get_eps_trend()`, `get_eps_revisions()`, `get_earnings_estimate()`, `get_revenue_estimate()`, `get_earnings_history()` | Medium | Medium |
| Quality | growth, margins, ROE, leverage, FCF proxy | `quarterly_income_stmt`, `ttm_income_stmt`, `balance_sheet`, `quarterly_cashflow`, `ttm_cashflow` | Medium | Medium-High |
| Current valuation room | sector-relative multiple ranks, FCF yield, P/B | `get_info()` plus statements and prices | Medium | Medium |
| Historical valuation percentile | quarterly P/E, P/S, P/B snapshots | statements + prices + `get_shares_full()` | Low-Medium | High |
| Event risk | earnings blackout, filing-aware safety window | `get_earnings_dates()`, `.calendar`, `.sec_filings` | Low-Medium | Low-Medium |
| Live prefiltering | market cap, liquidity, growth, PE/GARP style fields | `yfinance.screen()` | Medium | Low |
| Confidence scoring | completeness, freshness, analyst coverage, repaired-price fraction | all of the above | High | Low-Medium |

The documented method inventory behind this table comes directly from the yfinance Ticker, advanced, sector/industry, and screen references. Those docs explicitly list statement methods, estimate/revision/history columns, event methods, `get_shares_full`, the `Sector` class, and the `screen()` query interface and its limits. citeturn41view0turn21view1turn23view0turn24view1turn25view0turn26view0turn22view0turn39view0

The most useful engineering improvement that was **missing** from the prior plan is to exploit **`yfinance.screen()` for live prefilters**. The docs show that `screen()` supports predefined and custom queries, with documented screener fields such as `intradaymarketcap`, `dayvolume`, `avgdailyvol3m`, `peratio.lasttwelvemonths`, `pegratio_5y`, `quarterlyrevenuegrowth.quarterly`, and `epsgrowth.lasttwelvemonths`. That suggests a better live architecture: use `screen()` to get a bulk prefiltered candidate set, use `download()` for batch prices, and reserve per-ticker statement/analyst calls for the finalists. The important caveat is that the screen API is capped at **250 results per call**, so it is more useful as a prefilter or paginated live scanner than as a historical research database. citeturn39view0

A second improvement is to formalize **caching and refresh cadence**. Your current system already takes roughly 3–4 minutes with only top-50 fundamentals enrichment. Expanding directly to all-500 statement and analyst calls will almost certainly hurt usability. I would therefore cache by data family: prices daily; `screen()` results daily or intraday if you want; `info` once daily; financial statements weekly; analyst revisions and estimates daily; and event endpoints daily. That recommendation is partly operational inference, but it follows directly from the current scan design and from the fact that yfinance only documents local caching for time zones and cookies, not a full application cache for your enrichment pipeline. fileciteturn0file0 citeturn21view0turn4view0turn39view0

A third improvement is to make **price repair** an explicit option in the price pipeline. yfinance’s advanced docs say `repair=True` in `history()` and `download()` attempts to fix a range of Yahoo price errors; they also note that U.S. market data appears cleaner than many non-U.S. feeds, that repaired tables add a `Repaired?` column, and that daily repair is the intended use case. For an S&P 500-only model, repair is not the first thing I would build, but it is a valuable toggle and a natural input to data-confidence scoring. citeturn21view1

The right **confidence-scoring** design is also more granular than the earlier plan suggested. I would maintain separate scores for **price confidence**, **fundamental confidence**, and **analyst confidence**, then define decision confidence as the minimum or weighted blend of the pieces actually used. Price confidence can use missing bars, percentage of repaired rows, and stale quotes. Fundamental confidence can use denominator availability, whether the metric came from a statement method or a fragile `info` key, and whether a sector-specific formula had to fall back. Analyst confidence can explicitly use `numberOfAnalysts`, which yfinance documents in estimate tables. That is much better than a single overall “fields available / total fields” ratio. citeturn41view0turn21view1

On **earnings and calendar reliability**, the plan needs stronger caveats. yfinance documents `.calendar` as a dict of events, earnings, and dividends; `get_earnings_dates(limit=12, offset=0)` as returning a DataFrame or `None`; and `.sec_filings` as a dict. Those are useful endpoints, but the docs do not publish latency guarantees or schema guarantees comparable to an institutional event feed. So use event information as a **soft trading gate**: if a date is known and the announcement is close, reduce or block entry; if the date is unknown, show low confidence rather than inventing false precision. citeturn23view0turn24view1turn25view0

## Validation and backtesting standards

The previous plan was right to call for backtesting, but it was **not complete enough**. The current system is scanned against a present-day S&P 500 universe. If you replay that universe backwards, your backtest inherits both **survivorship bias** and **benchmark look-ahead bias**. A study of benchmark look-ahead bias found that using end-of-period S&P 500-style constituents can materially overstate performance and Sharpe ratios, and S&P’s own methodology disclaimer warns that back-tested performance can reflect hindsight and survivor/look-ahead bias. So with yfinance alone, historical results should be labeled **research-grade and survivor-biased unless you independently reconstruct historical membership and delistings**. fileciteturn0file0 citeturn28academia2turn44view0

There is also a point-in-time problem on the **fundamental side**. Your price factors are already point-in-time-safe. The moment you add statement or analyst data, you need as-of-date discipline. Because yfinance documents statement and estimate methods but does not document a point-in-time archived fundamentals store, the safest backtest convention is: compute signals on day *t* using only data known by close of day *t*, execute at **next open**, and lag statement-derived features conservatively when exact release timestamps are unavailable. A practical fallback is to align statement-based features to `earnings_dates` when available and otherwise apply a conservative reporting lag after quarter-end. citeturn41view0turn24view1turn25view0

I would validate the proposed model with an **ablation grid**, not a single final-backtest number. Start with your current price model; then add revisions; then add statement-based quality; then add sector-relative valuation; then add overextension-based entry throttling; then add sizing. That is the only way to know whether a new module is truly additive or merely re-labeling existing information. Since MSCI and S&P both emphasize investability, turnover, and crash awareness in momentum construction, you should treat **turnover, average holding period, and drawdown behavior** as first-class metrics, not just CAGR and Sharpe. citeturn43view0turn44view1turn9view0

A good validation matrix looks like this:

| Test | Purpose | Baseline comparison | What should improve |
|---|---|---|---|
| Decile monotonicity | Does the score rank future returns sensibly? | Current momentum-only score | Higher top-minus-bottom spread |
| Revision ablation | Does revision data add alpha inside high-momentum names? | Momentum-only top quintile | Better forward returns, lower false breakouts |
| Quality ablation | Does statement-based quality reduce junk rallies? | Momentum + revisions | Lower drawdowns, better hit rate |
| Valuation-room ablation | Does sector-aware valuation avoid overpaid leaders? | Momentum + revisions + quality | Better risk-adjusted returns, smaller re-rating losses |
| Overextension entry test | Does waiting reduce chase risk without giving up too much alpha? | Buy immediately vs. wait bands | Better entry efficiency, lower post-entry drawdown |
| Exit test | Rank-decay vs. death-cross vs. ATR trail | Current sell logic | Better downside control with acceptable turnover |
| Cost stress | Can the strategy survive realistic implementation? | 0 bps vs. stressed runs | Robustness under 10/25/50 bps one-way |
| Missing-data slice | Are results driven by high-coverage stocks only? | Full universe vs. high-confidence subset | Stable performance, understandable degradation |
| Regime split | Does the model fail in rebounds and crash regimes? | Full sample | Transparent behavior in 2008–09, 2020, 2022 |

For implementation assumptions, I would use **monthly rebalancing** for entries, **weekly monitoring** for exits, next-open execution after close-based signals, and cost stresses at **10, 25, and 50 bps per side**. S&P’s live momentum indices rebalance semi-annually because they are investable benchmarks optimized for broad implementation and turnover control, not because semi-annual is necessarily optimal for a concentrated stock-picking model. So monthly/weekly testing is the more relevant range for your use case, with turnover and net-of-cost performance reported side by side. citeturn44view1turn43view0

I would also require explicit reporting of: CAGR, annualized volatility, Sharpe, Sortino, Calmar, max drawdown, turnover, average holding period, percent winners, average winner, average loser, sector concentration, and top-decile minus universe forward-return spread at 1, 3, and 6 months. Given the risk of overfitting from many parameter options, any “best” setting should then be checked in at least one **walk-forward** or **paper-trading shadow period** before capital is committed. citeturn9view0turn44view0

## Priority roadmap and checklist

The right roadmap is **not** to build every proposed feature at once. The correct sequence is to harden the data pipeline, add the **highest-signal, medium-confidence** modules first, and defer the **high-effort, low-confidence** modules until the backtester can prove they matter. In practice, that means: keep the core momentum refactor simple, add revisions next, move quality to statements, then build sector-relative valuation, then harden entries/exits and the backtester, and only then prototype historical valuation percentiles. That order preserves statistical discipline and keeps yfinance’s strongest endpoints doing the most work. fileciteturn0file0 citeturn41view0turn39view0

```mermaid
gantt
    title yfinance-first implementation roadmap
    dateFormat  YYYY-MM-DD
    axisFormat  %b %d

    section Foundation
    Batch prices with download and raw snapshot store     :a1, 2026-06-10, 7d
    Cache layer and confidence scaffolding               :a2, after a1, 4d
    Live prefilter via yfinance.screen                   :a3, after a1, 4d

    section Signal upgrades
    Momentum simplification and overextension gate       :b1, after a2, 6d
    Revision score from analyst tables                   :b2, after a2, 7d
    Quality score from statements                        :b3, after b2, 10d

    section Valuation routing
    Sector-aware cross-sectional valuation room          :c1, after b3, 8d
    Financials-specific model                            :c2, after c1, 5d
    Historical valuation percentile prototype            :c3, after c2, 10d

    section Validation
    Backtest harness with next-open execution            :d1, after a2, 14d
    Ablation, turnover and cost-stress tests            :d2, after d1, 7d
    Shadow paper-trading period                          :d3, after d2, 30d
```

The following priority order is the one I would actually execute:

| Phase | Deliverable | Why it comes now | Impact | Effort |
|---|---|---|---:|---:|
| First | Batch price pipeline, cache, data-confidence scaffolding | Everything else depends on it | 5/5 | 2/5 |
| First | Core momentum simplification + overextension gate | Fast improvement to current score | 4/5 | 2/5 |
| First | Revision score | Highest-value new non-price feature with documented yfinance columns | 5/5 | 3/5 |
| Second | Statement-based quality | Fixes the current weakest overlay | 4/5 | 3/5 |
| Second | Sector-relative valuation room | Captures the Goldman-style re-rating problem | 5/5 | 3/5 |
| Second | Financials-specific routing | Mandatory if banks/brokers are in the universe | 5/5 | 2/5 |
| Third | Backtest harness, ablations, costs, regime splits | Converts ideas into evidence | 5/5 | 5/5 |
| Later | Historical valuation percentiles | Useful, but approximate and expensive with yfinance only | 2/5 | 5/5 |

### Actionable checklist

- [ ] **Keep 12-1 momentum as the anchor**, but convert the technical score to a simpler cross-sectional rank with volatility adjustment and a trend gate.
- [ ] **Remove the blanket “near 52-week high = late” penalty** from the core rank; move that logic into an overextension/entry module instead.
- [ ] **Implement a revision score before anything else on fundamentals**, using `eps_trend`, `eps_revisions`, `earnings_estimate`, `revenue_estimate`, and `earnings_history`.
- [ ] **Replace the current quality badge with a statement-based quality score**, using quarterly and TTM statement methods rather than mainly `Ticker.info`.
- [ ] **Build valuation room as sector-relative first**; for financials, route to P/B plus ROE-style logic, not generic EV-based logic.
- [ ] **Treat historical valuation percentiles as optional phase-two approximations**, computed quarterly and labeled lower confidence.
- [ ] **Refactor the backtester** to next-open execution, monthly rebalancing, weekly exits, and explicit cost stress; label any static-current-S&P version as survivor-biased.
- [ ] **Add subscore-specific confidence metrics** based on data completeness, freshness, `numberOfAnalysts`, and repaired-price flags.
- [ ] **Use `yfinance.screen()` and batch price downloads** to preserve runtime; do not expand directly from top-50 enrichment to all-500 deep calls without caching.
- [ ] **Run a shadow paper-trading period** before giving the new composite score authority over capital allocation.