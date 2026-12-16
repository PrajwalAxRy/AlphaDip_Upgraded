import { useMemo, useState } from "react";

function fmtCurrency(v) {
  if (v === null || v === undefined) return "N/A";
  return new Intl.NumberFormat("en-US", { style: "currency", currency: "USD", maximumFractionDigits: 2 }).format(v);
}

function fmtPct(v) {
  if (v === null || v === undefined) return "N/A";
  return `${(v * 100).toFixed(1)}%`;
}

function fmtNum(v, digits = 1) {
  if (v === null || v === undefined || Number.isNaN(v)) return "N/A";
  return v.toFixed(digits);
}

function stageClass(stage) {
  if (!stage) return "neutral";
  const k = stage.toLowerCase();
  if (k.startsWith("strong")) return "strong-rally";
  if (k.startsWith("extended")) return "stretched-late";
  if (k.startsWith("stretched")) return "stretched-late";
  if (k.startsWith("pullback")) return "pullback-uptrend";
  if (k.startsWith("trend")) return "trending";
  if (k.startsWith("lagging")) return "no-trend";
  if (k.startsWith("no")) return "no-trend";
  return "neutral";
}

function qualityClass(q) {
  if (!q) return "unknown";
  return q.toLowerCase();
}

function bandClass(band) {
  if (band === "wait") return "band-wait";
  if (band === "reduced") return "band-reduced";
  return "band-normal";
}

function bandLabel(band) {
  if (band === "wait") return "Wait";
  if (band === "reduced") return "Reduce";
  if (band === "normal") return "OK";
  return "N/A";
}

function fmtZ(v) {
  if (v === null || v === undefined || Number.isNaN(v)) return "N/A";
  return `${v >= 0 ? "+" : ""}${v.toFixed(2)}`;
}

function fmtConf(v) {
  if (v === null || v === undefined || Number.isNaN(v)) return "N/A";
  return `${Math.round(v * 100)}%`;
}

const QUALITY_RANK = { STRONG: 4, GOOD: 3, FAIR: 2, POOR: 1, UNKNOWN: 0 };

const COLUMNS = [
  { key: "rank", label: "#", sortable: false },
  { key: "symbol", label: "Ticker", sortable: false },
  { key: "score", label: "Score", sortable: true },
  { key: "stage", label: "Stage", sortable: false },
  { key: "overextension", label: "Extension", sortable: true },
  { key: "quality", label: "Quality", sortable: true },
  { key: "valuation_room", label: "Val Room", sortable: true },
  { key: "revision_score", label: "Revisions", sortable: true },
  { key: "confidence", label: "Conf", sortable: true },
  { key: "trailing_pe", label: "P/E", sortable: true },
  { key: "revenue_growth_yoy", label: "Rev Growth", sortable: true },
  { key: "current_price", label: "Price", sortable: true },
  { key: "dist_from_52w_high", label: "Below 52W High", sortable: true },
  { key: "dist_from_50dma", label: "vs 50dma", sortable: true },
  { key: "mom_12_1", label: "12-1 Momentum", sortable: true },
  { key: "rsi_14", label: "RSI(14)", sortable: true },
  { key: "suggested_weight", label: "Suggested", sortable: true },
  { key: "action", label: "", sortable: false },
];

export default function MomentumCandidates({ candidates, onMarkBought }) {
  const [sortBy, setSortBy] = useState({ key: "score", direction: "desc" });
  const [topPicksOnly, setTopPicksOnly] = useState(false);

  const filtered = useMemo(() => {
    if (!topPicksOnly) return candidates;
    return candidates.filter(
      (c) =>
        c.score >= 85 &&
        (c.quality === "STRONG" || c.quality === "GOOD") &&
        c.overext_band !== "wait"
    );
  }, [candidates, topPicksOnly]);

  const sorted = useMemo(() => {
    if (!sortBy.key) return filtered;
    return [...filtered].sort((a, b) => {
      let l = a[sortBy.key];
      let r = b[sortBy.key];
      // Translate quality string -> rank for sortability.
      if (sortBy.key === "quality") {
        l = QUALITY_RANK[l] ?? 0;
        r = QUALITY_RANK[r] ?? 0;
      }
      if (l === null || l === undefined) return 1;
      if (r === null || r === undefined) return -1;
      const diff = l - r;
      return sortBy.direction === "asc" ? diff : -diff;
    });
  }, [sortBy, filtered]);

  const toggleSort = (key) => {
    setSortBy((cur) => {
      if (cur.key !== key) return { key, direction: "desc" };
      return { key, direction: cur.direction === "desc" ? "asc" : "desc" };
    });
  };

  const indicator = (key) => (sortBy.key === key ? (sortBy.direction === "desc" ? "v" : "^") : "-");

  return (
    <>
      <div style={{ display: "flex", alignItems: "center", gap: "0.7rem", marginBottom: "0.7rem" }}>
        <label className={`filter-toggle${topPicksOnly ? " active" : ""}`}>
          <input
            type="checkbox"
            checked={topPicksOnly}
            onChange={(e) => setTopPicksOnly(e.target.checked)}
          />
          Top picks only (Score ≥ 85 + Quality ≥ GOOD, not overextended)
        </label>
        <span className="filter-count">
          {topPicksOnly
            ? `Showing ${filtered.length} of ${candidates.length}`
            : `Showing ${candidates.length}`}
        </span>
      </div>

      <div className="table-shell">
        <table className="stock-table">
          <thead>
            <tr>
              {COLUMNS.map((c) => (
                <th key={c.key}>
                  {c.sortable ? (
                    <button type="button" className="sort-button" onClick={() => toggleSort(c.key)}>
                      <span>{c.label}</span>
                      <span className="sort-indicator">{indicator(c.key)}</span>
                    </button>
                  ) : (
                    c.label
                  )}
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {sorted.length ? (
              sorted.map((cand, i) => (
                <tr key={cand.symbol} className="stock-row">
                  <td className="rank-cell">{i + 1}</td>
                  <td className="symbol-cell">{cand.symbol}</td>
                  <td><strong>{cand.score}</strong></td>
                  <td><span className={`stage-badge ${stageClass(cand.stage)}`}>{cand.stage}</span></td>
                  <td title={cand.overextension != null ? `Overextension ${cand.overextension.toFixed(0)}/100` : ""}>
                    <span className={`band-badge ${bandClass(cand.overext_band)}`}>
                      {bandLabel(cand.overext_band)}
                    </span>
                  </td>
                  <td title={cand.quality_reason || ""}>
                    <span className={`quality-badge ${qualityClass(cand.quality)}`}>{cand.quality}</span>
                  </td>
                  <td title="Sector-relative valuation room (z-score; higher = cheaper vs peers)">
                    {fmtZ(cand.valuation_room)}
                  </td>
                  <td title="Analyst-revision blend (z-score; higher = upgrades)">
                    {fmtZ(cand.revision_score)}
                  </td>
                  <td title="Decision confidence (price/fundamental/analyst data quality)">
                    {fmtConf(cand.confidence)}
                  </td>
                  <td>{fmtNum(cand.trailing_pe, 1)}</td>
                  <td style={{ color: (cand.revenue_growth_yoy ?? 0) >= 0 ? "#14693a" : "#9a1c2a" }}>
                    {fmtPct(cand.revenue_growth_yoy)}
                  </td>
                  <td>{fmtCurrency(cand.current_price ?? cand.last_close)}</td>
                  <td>{fmtPct(cand.dist_from_52w_high)}</td>
                  <td>{fmtPct(cand.dist_from_50dma)}</td>
                  <td>{fmtPct(cand.mom_12_1)}</td>
                  <td>{cand.rsi_14 === null ? "N/A" : cand.rsi_14.toFixed(1)}</td>
                  <td title={cand.suggested_dollars != null ? fmtCurrency(cand.suggested_dollars) : ""}>
                    {cand.suggested_weight != null ? `${(cand.suggested_weight * 100).toFixed(1)}%` : "N/A"}
                  </td>
                  <td>
                    <button
                      type="button"
                      className="action-button"
                      onClick={() => onMarkBought(cand)}
                    >
                      Mark Bought
                    </button>
                  </td>
                </tr>
              ))
            ) : (
              <tr>
                <td colSpan={COLUMNS.length} className="empty-block">
                  {topPicksOnly
                    ? "No stocks pass the Score ≥ 85 + Quality filter right now. Toggle off to see the full list."
                    : "No candidates yet — click Refresh Scan to compute the first scan."}
                </td>
              </tr>
            )}
          </tbody>
        </table>
      </div>
    </>
  );
}
