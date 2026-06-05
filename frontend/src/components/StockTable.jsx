import { useMemo, useState } from "react";

function formatCurrency(value) {
  if (value === null || value === undefined) {
    return "N/A";
  }
  return new Intl.NumberFormat("en-US", {
    style: "currency",
    currency: "USD",
    maximumFractionDigits: 2,
  }).format(value);
}

function formatPercent(value) {
  if (value === null || value === undefined) {
    return "N/A";
  }
  return `${value.toFixed(2)}%`;
}

function formatRatio(value) {
  if (value === null || value === undefined) {
    return "N/A";
  }
  return value.toFixed(2);
}

function dipClass(value) {
  if (value === null || value === undefined) {
    return "dip-neutral";
  }
  if (value < 10) {
    return "dip-low";
  }
  if (value < 25) {
    return "dip-mid";
  }
  return "dip-high";
}

function confidenceClass(label) {
  if (label === "BUY")  return "confidence-buy";
  if (label === "DCA")  return "confidence-dca";
  if (label === "WAIT") return "confidence-wait";
  return "";
}

function scoreCell(score, label) {
  if (score === null || score === undefined) {
    return "N/A";
  }
  return label ? `${score} — ${label}` : `${score}`;
}

const COLUMNS = [
  { key: "rank", label: "#", sortable: false },
  { key: "symbol", label: "Ticker", sortable: false },
  { key: "current_price", label: "Current Price", sortable: false },
  { key: "pe_ratio", label: "P/E Ratio", sortable: false },
  { key: "down_from_6m_high_pct", label: "Down from 6M High", sortable: true },
  { key: "down_from_1y_high_pct", label: "Down from 1Y High", sortable: true },
  { key: "down_from_3y_high_pct", label: "Down from 3Y High", sortable: true },
  { key: "down_from_5y_high_pct", label: "Down from 5Y High", sortable: true },
  { key: "confidence_score", label: "Score (Current)", sortable: true },
  { key: "legacy_confidence_score", label: "Legacy Score", sortable: true },
];

export default function StockTable({ stocks, onSelectSymbol }) {
  const [sortBy, setSortBy] = useState({ key: "confidence_score", direction: "desc" });

  const sortedStocks = useMemo(() => {
    if (!sortBy.key) {
      return stocks;
    }

    const sorted = [...stocks].sort((a, b) => {
      const left = a[sortBy.key];
      const right = b[sortBy.key];

      if (left === null || left === undefined) {
        return 1;
      }
      if (right === null || right === undefined) {
        return -1;
      }

      const diff = left - right;
      return sortBy.direction === "asc" ? diff : -diff;
    });

    return sorted;
  }, [sortBy, stocks]);

  const toggleSort = (key) => {
    setSortBy((current) => {
      if (current.key !== key) {
        return { key, direction: "desc" };
      }

      return {
        key,
        direction: current.direction === "desc" ? "asc" : "desc",
      };
    });
  };

  const sortIndicator = (key) => {
    if (sortBy.key !== key) {
      return "-";
    }
    return sortBy.direction === "desc" ? "v" : "^";
  };

  return (
    <div className="table-shell">
      <table className="stock-table">
        <thead>
          <tr>
            {COLUMNS.map((column) => (
              <th key={column.key}>
                {column.sortable ? (
                  <button
                    type="button"
                    className="sort-button"
                    onClick={() => toggleSort(column.key)}
                    aria-label={`Sort by ${column.label}`}
                  >
                    <span>{column.label}</span>
                    <span className="sort-indicator" aria-hidden="true">
                      {sortIndicator(column.key)}
                    </span>
                  </button>
                ) : (
                  column.label
                )}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {sortedStocks.length ? (
            sortedStocks.map((stock, index) => (
              <tr
                key={stock.symbol}
                className="stock-row"
                onClick={() => onSelectSymbol(stock.symbol)}
                onKeyDown={(event) => {
                  if (event.key === "Enter" || event.key === " ") {
                    event.preventDefault();
                    onSelectSymbol(stock.symbol);
                  }
                }}
                tabIndex={0}
                role="button"
              >
                <td className="rank-cell">{index + 1}</td>
                <td className="symbol-cell">{stock.symbol}</td>
                <td>{formatCurrency(stock.current_price)}</td>
                <td>{formatRatio(stock.pe_ratio)}</td>
                <td className={dipClass(stock.down_from_6m_high_pct)}>
                  {formatPercent(stock.down_from_6m_high_pct)}
                </td>
                <td className={dipClass(stock.down_from_1y_high_pct)}>
                  {formatPercent(stock.down_from_1y_high_pct)}
                </td>
                <td className={dipClass(stock.down_from_3y_high_pct)}>
                  {formatPercent(stock.down_from_3y_high_pct)}
                </td>
                <td className={dipClass(stock.down_from_5y_high_pct)}>
                  {formatPercent(stock.down_from_5y_high_pct)}
                </td>
                <td className={confidenceClass(stock.confidence_label)}>
                  {scoreCell(stock.confidence_score, stock.confidence_label)}
                </td>
                <td className={confidenceClass(stock.legacy_confidence_label)}>
                  {scoreCell(stock.legacy_confidence_score, stock.legacy_confidence_label)}
                </td>
              </tr>
            ))
          ) : (
            <tr>
              <td className="empty-table" colSpan={COLUMNS.length}>
                No stocks available from the API right now.
              </td>
            </tr>
          )}
        </tbody>
      </table>
    </div>
  );
}
