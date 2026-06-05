import { useState, useEffect } from 'react'
import KPISummary from './components/KPISummary'
import EquityCurve from './components/EquityCurve'
import TradeLogTable from './components/TradeLogTable'
import MonthlyHeatmap from './components/MonthlyHeatmap'
import DrawdownChart from './components/DrawdownChart'
import TickerDistribution from './components/TickerDistribution'
import AlphaDiagnostics from './components/AlphaDiagnostics'
import WinLossAnalysis from './components/WinLossAnalysis'
import './App.css'

function App() {
  const [data, setData] = useState(null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState(null)

  useEffect(() => {
    fetch('/api/backtest')
      .then(res => {
        if (!res.ok) throw new Error(`HTTP ${res.status}`)
        return res.json()
      })
      .then(d => { setData(d); setLoading(false) })
      .catch(err => { setError(err.message); setLoading(false) })
  }, [])

  if (loading) return <LoadingScreen />
  if (error) return <ErrorScreen message={error} />

  return (
    <div className="dashboard">
      {/* Header */}
      <header className="dash-header fade-in">
        <div className="header-left">
          <div className="logo-mark">
            <span className="logo-alpha">Alpha</span>
            <span className="logo-dip">Dip</span>
          </div>
          <span className="header-divider" />
          <span className="header-subtitle">Backtesting Dashboard</span>
        </div>
        <div className="header-right">
          <div className="header-tag">{data.config.start} → {data.config.end || 'present'}</div>
          <div className="header-tag">${data.config.monthly_contribution}/mo</div>
          <div className="header-tag">{data.config.universe.length} stocks</div>
        </div>
      </header>

      {/* KPI Cards */}
      <section className="fade-in" style={{ animationDelay: '0.06s' }}>
        <KPISummary metrics={data.metrics} spyMetrics={data.spy_metrics} config={data.config} />
      </section>

      {/* Equity Curve + Drawdown */}
      <div className="chart-row fade-in" style={{ animationDelay: '0.12s' }}>
        <div className="chart-col chart-col-wide">
          <EquityCurve equity={data.equity} spy={data.spy_benchmark} />
        </div>
        <div className="chart-col chart-col-narrow">
          <DrawdownChart drawdown={data.drawdown} />
        </div>
      </div>

      {/* Monthly Heatmap + Ticker Dist */}
      <div className="chart-row fade-in" style={{ animationDelay: '0.18s' }}>
        <div className="chart-col chart-col-wide">
          <MonthlyHeatmap trades={data.trades} />
        </div>
        <div className="chart-col chart-col-narrow">
          <TickerDistribution tickerCounts={data.ticker_counts} />
        </div>
      </div>

      {/* Alpha Diagnostics + Win/Loss */}
      <div className="chart-row fade-in" style={{ animationDelay: '0.24s' }}>
        <div className="chart-col chart-col-half">
          <AlphaDiagnostics diagnostics={data.diagnostics} threshold={data.config.alpha_threshold} />
        </div>
        <div className="chart-col chart-col-half">
          <WinLossAnalysis trades={data.trades} />
        </div>
      </div>

      {/* Trade Log */}
      <section className="fade-in" style={{ animationDelay: '0.30s' }}>
        <TradeLogTable trades={data.trades} />
      </section>

      {/* Footer */}
      <footer className="dash-footer fade-in" style={{ animationDelay: '0.36s' }}>
        <span className="muted">AlphaDip v3 — Backtesting Framework</span>
      </footer>
    </div>
  )
}

function LoadingScreen() {
  return (
    <div className="loading-screen">
      <div className="loading-content">
        <div className="loading-spinner" />
        <p className="loading-text">Running backtest&hellip;</p>
        <p className="loading-sub muted">Crunching the numbers across the universe</p>
      </div>
    </div>
  )
}

function ErrorScreen({ message }) {
  return (
    <div className="loading-screen">
      <div className="loading-content">
        <div className="error-icon">!</div>
        <p className="loading-text">Failed to load</p>
        <p className="loading-sub muted">{message}</p>
        <p className="loading-sub muted" style={{ marginTop: 12 }}>
          Make sure the API is running: <code className="mono">python api.py</code>
        </p>
      </div>
    </div>
  )
}

export default App
