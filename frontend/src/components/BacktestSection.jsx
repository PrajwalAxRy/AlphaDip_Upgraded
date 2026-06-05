import { useMemo, useState } from "react";
import {
  CartesianGrid,
  Legend,
  Line,
  LineChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import { runBacktest } from "../api/client";

const WEEK_OPTIONS = [1, 2, 3, 4];
const SERIES = [
  { key: "current_equity", name: "Current (Improved)", color: "var(--accent)", stroke: "#0c5db8" },
  { key: "legacy_equity", name: "Legacy", color: "var(--warn)", stroke: "#a9751c" },
  { key: "spy_equity", name: "SPY", color: "var(--ink-soft)", stroke: "#4d6279" },
];

function todayISO() {
  return new Date().toISOString().slice(0, 10);
}

function formatUsd(value) {
  if (value === null || value === undefined) return "N/A";
  return new Intl.NumberFormat("en-US", {
    style: "currency",
    currency: "USD",
    maximumFractionDigits: 0,
  }).format(value);
}

function formatPct(value) {
  if (value === null || value === undefined) return "N/A";
  return `${(value * 100).toFixed(1)}%`;
}

function formatDateLabel(raw) {
  return new Date(raw).toLocaleDateString("en-US", { month: "short", year: "2-digit" });
}

export default function BacktestSection() {
  const [startDate, setStartDate] = useState("2021-01-01");
  const [endDate, setEndDate] = useState("");
  const [monthlyAmount, setMonthlyAmount] = useState(500);
  const [weeks, setWeeks] = useState([2, 4]);
  const [topN, setTopN] = useState(3);
  const [isRunning, setIsRunning] = useState(false);
  const [error, setError] = useState("");
  const [result, setResult] = useState(null);

  const perWindow = useMemo(() => {
    if (!weeks.length || !monthlyAmount) return 0;
    return monthlyAmount / weeks.length;
  }, [weeks, monthlyAmount]);

  const toggleWeek = (week) => {
    setWeeks((current) =>
      current.includes(week)
        ? current.filter((w) => w !== week)
        : [...current, week].sort((a, b) => a - b)
    );
  };

  const canRun = weeks.length > 0 && monthlyAmount > 0 && startDate && !isRunning;

  const handleRun = async () => {
    setError("");
    if (endDate && endDate <= startDate) {
      setError("End date must be after the start date.");
      return;
    }
    setIsRunning(true);
    try {
      const payload = await runBacktest({
        start_date: startDate,
        end_date: endDate || null,
        monthly_amount: Number(monthlyAmount),
        weeks,
        top_n: Number(topN),
      });
      setResult(payload);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Backtest failed.");
    } finally {
      setIsRunning(false);
    }
  };

  return (
    <section className="panel reveal-up delay-1 backtest-panel">
      <div className="panel-head">
        <h2>Strategy Backtest</h2>
        <p>
          Simulate dollar-cost-averaging into the watchlist over a chosen period, comparing the
          Current strategy, the Legacy strategy, and simply buying SPY.
        </p>
      </div>

      <div className="backtest-form">
        <label className="backtest-field">
          <span>Start date</span>
          <input type="date" value={startDate} max={todayISO()} onChange={(e) => setStartDate(e.target.value)} />
        </label>
        <label className="backtest-field">
          <span>End date (optional)</span>
          <input type="date" value={endDate} max={todayISO()} onChange={(e) => setEndDate(e.target.value)} />
        </label>
        <label className="backtest-field">
          <span>Invest per month ($)</span>
          <input
            type="number"
            min="1"
            step="50"
            value={monthlyAmount}
            onChange={(e) => setMonthlyAmount(e.target.value)}
          />
        </label>
        <label className="backtest-field">
          <span>Buy top-N stocks</span>
          <input
            type="number"
            min="1"
            max="20"
            value={topN}
            onChange={(e) => setTopN(e.target.value)}
          />
        </label>

        <div className="backtest-field backtest-weeks">
          <span>Buy on weeks</span>
          <div className="week-chips">
            {WEEK_OPTIONS.map((week) => (
              <button
                key={week}
                type="button"
                className={`week-chip ${weeks.includes(week) ? "is-active" : ""}`}
                onClick={() => toggleWeek(week)}
              >
                W{week}
              </button>
            ))}
          </div>
        </div>
      </div>

      <div className="backtest-actions">
        <p className="backtest-hint">
          {weeks.length
            ? `${formatUsd(monthlyAmount)} ÷ ${weeks.length} week${weeks.length > 1 ? "s" : ""} = ${formatUsd(perWindow)} invested per buy`
            : "Select at least one week to buy."}
        </p>
        <button className="refresh-button" onClick={handleRun} disabled={!canRun}>
          {isRunning ? "Running backtest..." : "Run backtest"}
        </button>
      </div>

      {error ? <div className="error-banner">{error}</div> : null}

      {result ? <BacktestResults result={result} /> : null}

      <BacktestExplainer />
    </section>
  );
}

function BacktestResults({ result }) {
  const strategies = [result.current, result.legacy, result.spy];

  return (
    <div className="backtest-results reveal-up">
      <div className="backtest-summary">
        <span>
          <strong>{formatUsd(result.contributed)}</strong> invested ·{" "}
          {formatUsd(result.per_window_amount)} per buy · weeks {result.weeks.join(", ")} · top-{result.top_n}
        </span>
        <span className="backtest-window">
          {result.start_date} → {result.end_date}
        </span>
      </div>

      <div className="backtest-chart-wrap">
        <ResponsiveContainer width="100%" height={360}>
          <LineChart data={result.points} margin={{ top: 8, right: 16, bottom: 0, left: 8 }}>
            <CartesianGrid strokeDasharray="3 5" stroke="rgba(84, 106, 130, 0.24)" />
            <XAxis
              dataKey="date"
              tickFormatter={formatDateLabel}
              minTickGap={48}
              tick={{ fill: "#4f6176", fontSize: 12 }}
              axisLine={{ stroke: "rgba(84, 106, 130, 0.42)" }}
              tickLine={false}
            />
            <YAxis
              tickFormatter={(v) => `$${(Number(v) / 1000).toFixed(0)}k`}
              tick={{ fill: "#4f6176", fontSize: 12 }}
              axisLine={{ stroke: "rgba(84, 106, 130, 0.42)" }}
              tickLine={false}
              width={56}
            />
            <Tooltip
              contentStyle={{
                background: "rgba(255, 255, 255, 0.95)",
                border: "1px solid rgba(64, 92, 123, 0.22)",
                borderRadius: "10px",
                color: "#1f3146",
                boxShadow: "0 16px 34px rgba(21, 37, 58, 0.18)",
              }}
              formatter={(value, name) => [formatUsd(Number(value)), name]}
              labelFormatter={(d) =>
                new Date(d).toLocaleDateString("en-US", { year: "numeric", month: "short", day: "numeric" })
              }
            />
            <Legend />
            {SERIES.map((s) => (
              <Line
                key={s.key}
                type="monotone"
                dataKey={s.key}
                name={s.name}
                stroke={s.stroke}
                strokeWidth={2.2}
                dot={false}
                connectNulls
              />
            ))}
          </LineChart>
        </ResponsiveContainer>
      </div>

      <div className="table-shell">
        <table className="stock-table backtest-stats-table">
          <thead>
            <tr>
              <th>Metric</th>
              {strategies.map((s) => (
                <th key={s.name}>{s.name}</th>
              ))}
            </tr>
          </thead>
          <tbody>
            <StatRow label="Final value" strategies={strategies} render={(s) => formatUsd(s.final_equity)} />
            <StatRow label="Contributed" strategies={strategies} render={(s) => formatUsd(s.contributed)} />
            <StatRow
              label="Total return"
              strategies={strategies}
              render={(s) => formatPct(s.total_return_on_contrib)}
            />
            <StatRow label="IRR (annualized)" strategies={strategies} render={(s) => formatPct(s.irr)} highlight />
            <StatRow label="CAGR" strategies={strategies} render={(s) => formatPct(s.cagr)} />
            <StatRow label="Max drawdown" strategies={strategies} render={(s) => formatPct(s.max_drawdown)} />
            <StatRow
              label="Stocks held"
              strategies={strategies}
              render={(s) => (s.n_names != null ? `${s.n_names}` : "—")}
            />
          </tbody>
        </table>
      </div>

      {strategies.some((s) => s.note) ? (
        <ul className="backtest-notes">
          {strategies
            .filter((s) => s.note)
            .map((s) => (
              <li key={s.name}>
                <strong>{s.name}:</strong> {s.note}
              </li>
            ))}
        </ul>
      ) : null}

      {result.holdings?.length ? (
        <div className="table-shell">
          <h3 className="backtest-subhead">What the Current strategy bought</h3>
          <table className="stock-table">
            <thead>
              <tr>
                <th>Ticker</th>
                <th>Buys</th>
                <th>Shares</th>
                <th>Invested</th>
                <th>Current value</th>
                <th>Gain</th>
              </tr>
            </thead>
            <tbody>
              {result.holdings.map((h) => (
                <tr key={h.ticker}>
                  <td className="symbol-cell">{h.ticker}</td>
                  <td>{h.lots}</td>
                  <td>{h.shares}</td>
                  <td>{formatUsd(h.invested)}</td>
                  <td>{formatUsd(h.current_value)}</td>
                  <td className={h.gain_pct >= 0 ? "dip-low" : "dip-high"}>
                    {h.gain_pct === null || h.gain_pct === undefined ? "—" : `${h.gain_pct.toFixed(1)}%`}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      ) : null}

      {result.caveats?.length ? (
        <div className="backtest-caveats">
          <h3>Important caveats</h3>
          <ul>
            {result.caveats.map((c) => (
              <li key={c}>{c}</li>
            ))}
          </ul>
        </div>
      ) : null}
    </div>
  );
}

function StatRow({ label, strategies, render, highlight }) {
  return (
    <tr className={highlight ? "stat-row-highlight" : ""}>
      <td className="symbol-cell">{label}</td>
      {strategies.map((s) => (
        <td key={s.name}>{render(s)}</td>
      ))}
    </tr>
  );
}

function BacktestExplainer() {
  return (
    <div className="backtest-explainer">
      <details open>
        <summary>How this backtest works</summary>
        <p>
          Each month you contribute a fixed dollar amount. That amount is split evenly across the
          weeks you select (e.g. $500 on weeks 2 &amp; 4 = $250 per buy). On each buy day the simulator
          ranks every stock in the watchlist by its score and invests in the <em>top-N</em> highest-scored
          names, splitting that buy evenly across them. Fractional shares are allowed, so the whole amount
          is always invested. Positions are <strong>held to the end — nothing is ever sold</strong> (a
          long-term buy-and-hold). A small trading cost (commission + slippage) is deducted on every buy.
        </p>
        <p>
          The <strong>SPY benchmark</strong> invests the exact same dollars on the exact same days into the
          S&amp;P 500 ETF, so you can see whether the stock-picking actually beat just buying the index.
        </p>
      </details>

      <details>
        <summary>How the scores are calculated</summary>
        <p>
          <strong>Current (Improved) strategy:</strong> an evidence-based mean-reversion score (0–100).
          It looks for stocks that have dipped but are still in an uptrend: how oversold the stock is
          (Internal Bar Strength and a fast RSI), how far below its average price it has fallen measured in
          volatility units (ATR), whether the dip came on heavy "capitulation" volume, and whether the stock
          is above its 200-day trend. It avoids "falling knives" by sidestepping drops driven by earnings and
          prefers stock-specific dips over broad market sell-offs. Higher = a more attractive entry.
        </p>
        <p>
          <strong>Legacy strategy:</strong> the original, simpler score (0–100). It blends four pieces:
          where the price sits in its recent 1-month range (35%), a 14-day RSI (35%), a simple
          20-day-vs-50-day trend check (20%), and recent volume (10%). It double-counts "oversold" and has
          no volatility normalization — which is exactly why the Current strategy was built.
        </p>
        <p>
          For both, a score of <strong>65+ = BUY</strong>, 45–64 = DCA, below 45 = WAIT. The backtest buys
          the highest-scored names regardless of label so the two strategies are always fully invested.
        </p>
      </details>

      <details>
        <summary>How to read the results</summary>
        <p>
          <strong>IRR (money-weighted return)</strong> is the number to trust — it correctly accounts for
          money being added gradually over time, and it's directly comparable across the three strategies.
          <strong> CAGR</strong> is shown too but overstates returns for a drip-feed plan because it pretends
          all the money was invested on day one. <strong>Max drawdown</strong> is the worst peak-to-trough
          drop along the way — your tolerance for that pain matters as much as the return.
        </p>
      </details>
    </div>
  );
}
