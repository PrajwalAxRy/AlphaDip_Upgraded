import { useEffect, useMemo, useState } from "react";
import { Link, useParams } from "react-router-dom";
import { fetchStockTrend } from "../api/client";
import TrendChart from "../components/TrendChart";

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

export default function StockDetailPage() {
  const { symbol = "" } = useParams();
  const [payload, setPayload] = useState(null);
  const [error, setError] = useState("");
  const [isLoading, setIsLoading] = useState(true);

  useEffect(() => {
    let isActive = true;

    async function loadTrend() {
      setIsLoading(true);
      setError("");

      try {
        const response = await fetchStockTrend(symbol, "1y");
        if (isActive) {
          setPayload(response);
        }
      } catch (requestError) {
        if (isActive) {
          setError(requestError instanceof Error ? requestError.message : "Failed to load trend data.");
        }
      } finally {
        if (isActive) {
          setIsLoading(false);
        }
      }
    }

    loadTrend();

    return () => {
      isActive = false;
    };
  }, [symbol]);

  const firstClose = useMemo(() => {
    if (!payload?.points?.length) {
      return null;
    }
    return payload.points[0].close;
  }, [payload]);

  const netMoveFromStart = useMemo(() => {
    if (!payload || firstClose === null || firstClose === undefined || firstClose === 0) {
      return null;
    }

    return ((payload.current_price - firstClose) / firstClose) * 100;
  }, [firstClose, payload]);

  return (
    <main className="app-shell detail-shell">
      <header className="hero-panel reveal-up">
        <div className="hero-topline">
          <p className="hero-kicker">Trend Detail</p>
          <span className="hero-tag">{symbol?.toUpperCase() || "Ticker"}</span>
        </div>

        <div className="hero-main hero-main--stack">
          <div>
            <h1>{symbol?.toUpperCase()} Price Trend</h1>
            <p className="hero-subtitle">
              One-year daily close profile with quick context on short-term momentum and range start.
            </p>
          </div>

          <Link className="refresh-button secondary" to="/">
            Back To Dashboard
          </Link>
        </div>

        {payload ? (
          <div className="hero-metrics">
            <div>
              <span className="metric-label">Current Price</span>
              <span className="metric-value">{formatCurrency(payload.current_price)}</span>
            </div>
            <div>
              <span className="metric-label">1D Change</span>
              <span className={`metric-value ${payload.change_1d_pct >= 0 ? "positive" : "negative"}`}>
                {payload.change_1d_pct === null || payload.change_1d_pct === undefined
                  ? "N/A"
                  : `${payload.change_1d_pct.toFixed(2)}%`}
              </span>
            </div>
            <div>
              <span className="metric-label">Range Start Price</span>
              <span className="metric-value metric-small">{formatCurrency(firstClose)}</span>
            </div>
            <div>
              <span className="metric-label">Move From Start</span>
              <span className={`metric-value ${netMoveFromStart >= 0 ? "positive" : "negative"}`}>
                {netMoveFromStart === null ? "N/A" : `${netMoveFromStart.toFixed(2)}%`}
              </span>
            </div>
          </div>
        ) : null}
      </header>

      {error ? <section className="error-banner reveal-up">{error}</section> : null}

      <section className="panel reveal-up delay-1">
        <div className="panel-head">
          <h2>1 Year Daily Trend</h2>
          <p>Adjusted close values from yfinance daily candles.</p>
        </div>

        {isLoading ? (
          <div className="loading-state">Loading trend chart...</div>
        ) : payload?.points?.length ? (
          <TrendChart points={payload.points} symbol={symbol.toUpperCase()} />
        ) : (
          <div className="loading-state">No trend data available.</div>
        )}
      </section>
    </main>
  );
}
