import { useState } from "react";

function fmtCurrency(v) {
  if (v === null || v === undefined) return "N/A";
  return new Intl.NumberFormat("en-US", { style: "currency", currency: "USD", maximumFractionDigits: 2 }).format(v);
}
function fmtPct(v) {
  if (v === null || v === undefined) return "N/A";
  const sign = v >= 0 ? "+" : "";
  return `${sign}${v.toFixed(2)}%`;
}

function badgeClass(level) {
  if (level === "HOLD") return "hold";
  if (level === "WATCH") return "watch";
  if (level === "SELL_SOFT") return "sell-soft";
  if (level === "SELL_HARD") return "sell-hard";
  return "warming";
}

function RiskCell({ p }) {
  const chips = [];
  if (p.atr_trail_hit) chips.push(<span key="atr" className="risk-chip risk-high">ATR hit</span>);
  if (p.rank_decay_count > 0) {
    chips.push(
      <span key="decay" className={`risk-chip ${p.rank_decay_count >= 2 ? "risk-high" : "risk-warn"}`}>
        decay {p.rank_decay_count}/2
      </span>
    );
  } else if (p.below_universe_median) {
    chips.push(<span key="bm" className="risk-chip risk-warn">below median</span>);
  }
  if (p.overext_band === "wait") chips.push(<span key="b" className="risk-chip risk-high">extended</span>);
  else if (p.overext_band === "reduced") chips.push(<span key="b" className="risk-chip risk-warn">stretched</span>);
  if (!chips.length) return <span className="risk-chip risk-ok">OK</span>;
  return <span style={{ display: "inline-flex", gap: "0.25rem", flexWrap: "wrap" }}>{chips}</span>;
}

function SignalCell({ sig }) {
  if (!sig) return <td>—</td>;
  const cls = sig.warming_up ? "warming" : badgeClass(sig.level);
  return (
    <td>
      <span className={`signal-badge ${cls}`}>{sig.level}</span>
      <span className="signal-reason">{sig.reason}</span>
    </td>
  );
}

export default function MomentumPositions({ open, closed, onMarkSold, busy, todayById }) {
  const [showClosed, setShowClosed] = useState(false);
  // Render the today columns only after a Check Today has been requested at least once.
  const showToday = Boolean(todayById);
  const emptyColSpan = showToday ? 15 : 13;

  return (
    <>
      <div className="table-shell">
        <table className="stock-table">
          <thead>
            <tr>
              <th>Symbol</th>
              <th>Entry</th>
              <th>Current</th>
              <th>Return</th>
              <th>High</th>
              <th>Trail Stop</th>
              <th>ATR Stop</th>
              <th>Score</th>
              <th>Stage</th>
              <th>Risk</th>
              <th>Biweekly</th>
              <th>Monthly</th>
              {showToday ? <th>Biweekly (today)</th> : null}
              {showToday ? <th>Monthly (today)</th> : null}
              <th></th>
            </tr>
          </thead>
          <tbody>
            {open.length ? (
              open.map((p) => {
                const today = todayById?.[p.id];
                return (
                  <tr key={p.id} className="stock-row">
                    <td className="symbol-cell">{p.symbol}</td>
                    <td>{fmtCurrency(p.entry_price)}</td>
                    <td>{fmtCurrency(p.current_price)}</td>
                    <td style={{ color: (p.return_pct ?? 0) >= 0 ? "#14693a" : "#9a1c2a" }}>
                      {fmtPct(p.return_pct)}
                    </td>
                    <td>{fmtCurrency(p.high_since_entry)}</td>
                    <td>{fmtCurrency(p.trailing_stop_price)}</td>
                    <td className={p.atr_trail_hit ? "atr-hit" : ""}
                        title={p.atr_trail_hit ? "ATR trail breached" : ""}>
                      {fmtCurrency(p.atr_trail_price)}
                    </td>
                    <td>{p.current_score ?? "—"}</td>
                    <td>{p.current_stage ?? "—"}</td>
                    <td><RiskCell p={p} /></td>
                    <SignalCell sig={p.biweekly} />
                    <SignalCell sig={p.monthly} />
                    {showToday ? <SignalCell sig={today?.biweekly} /> : null}
                    {showToday ? <SignalCell sig={today?.monthly} /> : null}
                    <td>
                      <button
                        type="button"
                        className="action-button danger"
                        onClick={() => onMarkSold(p)}
                        disabled={busy}
                      >
                        Mark Sold
                      </button>
                    </td>
                  </tr>
                );
              })
            ) : (
              <tr>
                <td colSpan={emptyColSpan} className="empty-block">
                  No open positions yet. Click <strong>Mark Bought</strong> on a candidate above.
                </td>
              </tr>
            )}
          </tbody>
        </table>
      </div>

      {closed.length > 0 && (
        <div>
          <button
            type="button"
            className="history-toggle"
            onClick={() => setShowClosed((v) => !v)}
          >
            {showClosed ? "Hide" : "Show"} History ({closed.length})
          </button>
          {showClosed && (
            <div className="table-shell" style={{ marginTop: "0.5rem" }}>
              <table className="stock-table">
                <thead>
                  <tr>
                    <th>Symbol</th>
                    <th>Entry Date</th>
                    <th>Exit Date</th>
                    <th>Entry</th>
                    <th>Exit</th>
                    <th>Return</th>
                    <th>Reason</th>
                  </tr>
                </thead>
                <tbody>
                  {closed.map((c) => (
                    <tr key={c.id}>
                      <td className="symbol-cell">{c.symbol}</td>
                      <td>{c.entry_date}</td>
                      <td>{c.exit_date}</td>
                      <td>{fmtCurrency(c.entry_price)}</td>
                      <td>{fmtCurrency(c.exit_price)}</td>
                      <td style={{ color: c.return_pct >= 0 ? "#14693a" : "#9a1c2a" }}>
                        {fmtPct(c.return_pct)}
                      </td>
                      <td>{c.exit_reason}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </div>
      )}
    </>
  );
}
