import { useCallback, useEffect, useMemo, useState } from "react";
import { useNavigate } from "react-router-dom";
import { fetchDashboard, clearCache } from "../api/client";
import StockTable from "../components/StockTable";
import BacktestSection from "../components/BacktestSection";
import Tabs from "../components/Tabs";
import MomentumPanel from "../components/MomentumPanel";

function formatTimestamp(value) {
  if (!value) {
    return "N/A";
  }
  const date = new Date(value);
  return date.toLocaleString("en-US", {
    month: "short",
    day: "numeric",
    year: "numeric",
    hour: "2-digit",
    minute: "2-digit",
  });
}

export default function DashboardPage() {
  const navigate = useNavigate();
  const [stocks, setStocks] = useState([]);
  const [apiErrors, setApiErrors] = useState([]);
  const [generatedAt, setGeneratedAt] = useState(null);
  const [isLoading, setIsLoading] = useState(true);
  const [errorMessage, setErrorMessage] = useState("");

  const hardRefresh = useCallback(async () => {
    setIsLoading(true);
    setErrorMessage("");
    try {
      await clearCache();
    } catch {
      // best-effort; proceed to reload even if clear fails
    }
    try {
      const payload = await fetchDashboard();
      setStocks(payload.stocks || []);
      setApiErrors(payload.errors || []);
      setGeneratedAt(payload.generated_at || null);
    } catch (error) {
      setErrorMessage(error instanceof Error ? error.message : "Failed to load dashboard data.");
    } finally {
      setIsLoading(false);
    }
  }, []);

  const loadDashboard = useCallback(async () => {
    setIsLoading(true);
    setErrorMessage("");

    try {
      const payload = await fetchDashboard();
      setStocks(payload.stocks || []);
      setApiErrors(payload.errors || []);
      setGeneratedAt(payload.generated_at || null);
    } catch (error) {
      setErrorMessage(error instanceof Error ? error.message : "Failed to load dashboard data.");
    } finally {
      setIsLoading(false);
    }
  }, []);

  useEffect(() => {
    loadDashboard();
  }, [loadDashboard]);

  const worstDip = useMemo(() => {
    const values = stocks
      .map((stock) => stock.down_from_1y_high_pct)
      .filter((value) => value !== null && value !== undefined);

    if (!values.length) {
      return null;
    }

    return Math.max(...values);
  }, [stocks]);

  const strongestRecovery = useMemo(() => {
    const values = stocks
      .map((stock) => stock.down_from_1y_high_pct)
      .filter((value) => value !== null && value !== undefined);

    if (!values.length) {
      return null;
    }

    return Math.min(...values);
  }, [stocks]);

  return (
    <main className="app-shell">
      <header className="hero-panel reveal-up">
        <div className="hero-topline">
          <p className="hero-kicker">AlphaDip Monitor</p>
          <span className="hero-tag">Live Scanner</span>
        </div>

        <div className="hero-main hero-main--stack">
          <div>
            <h1>US Stock Drawdown Dashboard</h1>
            <p className="hero-subtitle">
              Track how far quality names are trading from their multi-year highs and quickly drill into
              one-year trend behavior.
            </p>
          </div>

          <div style={{ display: "flex", gap: "0.5rem" }}>
            <button className="refresh-button" onClick={loadDashboard} disabled={isLoading}>
              {isLoading ? "Refreshing..." : "Refresh Data"}
            </button>
            <button className="refresh-button secondary" onClick={hardRefresh} disabled={isLoading}>
              {isLoading ? "Refreshing..." : "Clear Cache & Refresh"}
            </button>
          </div>
        </div>

        <div className="hero-metrics">
          <div>
            <span className="metric-label">Tracked Stocks</span>
            <span className="metric-value">{stocks.length}</span>
          </div>
          <div>
            <span className="metric-label">Worst 1Y Drawdown</span>
            <span className="metric-value">{worstDip === null ? "N/A" : `${worstDip.toFixed(2)}%`}</span>
          </div>
          <div>
            <span className="metric-label">Closest To 1Y High</span>
            <span className="metric-value metric-small">
              {strongestRecovery === null ? "N/A" : `${strongestRecovery.toFixed(2)}%`}
            </span>
          </div>
          <div>
            <span className="metric-label">Last Update</span>
            <span className="metric-value metric-small">{formatTimestamp(generatedAt)}</span>
          </div>
        </div>
      </header>

      {errorMessage ? <div className="error-banner reveal-up">{errorMessage}</div> : null}

      <Tabs
        defaultKey="mean-reversion"
        tabs={[
          {
            key: "mean-reversion",
            label: "Mean Reversion",
            render: () => (
              <>
                {!!apiErrors.length && (
                  <section className="warning-panel reveal-up">
                    <h2>Data Source Warnings</h2>
                    <ul>
                      {apiErrors.map((error) => (
                        <li key={error.symbol}>
                          <strong>{error.symbol}</strong>: {error.message}
                        </li>
                      ))}
                    </ul>
                  </section>
                )}

                <section className="panel reveal-up delay-1">
                  <div className="panel-head">
                    <h2>Dip Table</h2>
                    <p>Sort columns and open any ticker for a one-year trend breakdown.</p>
                  </div>

                  {isLoading ? (
                    <div className="loading-state">Loading stock data...</div>
                  ) : (
                    <StockTable stocks={stocks} onSelectSymbol={(symbol) => navigate(`/stock/${symbol}`)} />
                  )}
                </section>

                <BacktestSection />
              </>
            ),
          },
          {
            key: "momentum",
            label: "Momentum",
            render: () => <MomentumPanel />,
          },
        ]}
      />
    </main>
  );
}
