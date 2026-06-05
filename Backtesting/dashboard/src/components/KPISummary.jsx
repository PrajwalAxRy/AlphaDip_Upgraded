import './KPISummary.css'

const fmt = (v, type) => {
  if (v == null) return '—'
  switch (type) {
    case 'pct': return `${(v * 100).toFixed(1)}%`
    case 'pct2': return `${(v * 100).toFixed(2)}%`
    case 'dollar': return `$${v.toLocaleString('en-US', { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`
    case 'ratio': return v === Infinity ? '∞' : v.toFixed(2)
    case 'int': return v.toLocaleString()
    default: return String(v)
  }
}

export default function KPISummary({ metrics, spyMetrics, config }) {
  if (!metrics || metrics.error) return null

  const alpha = metrics.total_return - (spyMetrics?.spy_return || 0)

  const cards = [
    { label: 'Total Return', value: fmt(metrics.total_return, 'pct2'), accent: metrics.total_return >= 0 ? 'emerald' : 'red', sub: `on $${(metrics.total_invested || 0).toLocaleString()}` },
    { label: 'Final Equity', value: fmt(metrics.final_equity, 'dollar'), accent: 'cyan', sub: fmt(metrics.total_pnl, 'dollar') + ' P&L' },
    { label: 'Alpha vs SPY', value: `${alpha >= 0 ? '+' : ''}${(alpha * 100).toFixed(2)}%`, accent: alpha >= 0 ? 'emerald' : 'red', sub: `SPY: ${fmt(spyMetrics?.spy_return, 'pct2')}` },
    { label: 'Sharpe Ratio', value: fmt(metrics.sharpe_ratio, 'ratio'), accent: metrics.sharpe_ratio >= 1 ? 'emerald' : metrics.sharpe_ratio >= 0.5 ? 'amber' : 'red', sub: 'annualized' },
    { label: 'Win Rate', value: fmt(metrics.win_rate, 'pct'), accent: metrics.win_rate >= 0.55 ? 'emerald' : 'amber', sub: `${metrics.invested_months} trades` },
    { label: 'Profit Factor', value: fmt(metrics.profit_factor, 'ratio'), accent: metrics.profit_factor >= 1.5 ? 'emerald' : metrics.profit_factor >= 1 ? 'amber' : 'red', sub: 'winners / losers' },
    { label: 'Max Drawdown', value: fmt(metrics.max_drawdown, 'pct2'), accent: 'red', sub: 'peak to trough' },
    { label: 'Avg Winner', value: fmt(metrics.avg_winner, 'pct2'), accent: 'emerald', sub: `Avg Loser: ${fmt(metrics.avg_loser, 'pct2')}` },
  ]

  return (
    <div className="kpi-grid stagger">
      {cards.map((c, i) => (
        <div key={i} className={`kpi-card glass-panel`}>
          <div className="kpi-label">{c.label}</div>
          <div className={`kpi-value accent-${c.accent}`}>{c.value}</div>
          <div className="kpi-sub">{c.sub}</div>
          <div className={`kpi-glow glow-${c.accent}`} />
        </div>
      ))}
    </div>
  )
}
