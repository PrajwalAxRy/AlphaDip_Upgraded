import { useMemo } from 'react'
import { BarChart, Bar, XAxis, YAxis, CartesianGrid, Tooltip, ResponsiveContainer, Cell, PieChart, Pie } from 'recharts'
import './WinLossAnalysis.css'

export default function WinLossAnalysis({ trades }) {
  const executed = useMemo(() => trades.filter(t => t.return_pct != null), [trades])

  const winners = executed.filter(t => t.return_pct > 0)
  const losers = executed.filter(t => t.return_pct <= 0)

  // Histogram bins
  const histogram = useMemo(() => {
    const step = 5
    const bins = {}
    executed.forEach(t => {
      const pct = t.return_pct * 100
      const bucket = Math.floor(pct / step) * step
      const key = bucket
      if (!bins[key]) bins[key] = { range: `${bucket}%`, low: bucket, count: 0 }
      bins[key].count++
    })
    return Object.values(bins).sort((a, b) => a.low - b.low)
  }, [executed])

  // Pie data
  const pieData = [
    { name: 'Winners', value: winners.length, color: '#34d399' },
    { name: 'Losers', value: losers.length, color: '#ef5b6b' },
  ]

  const avgWin = winners.length ? winners.reduce((s, t) => s + t.return_pct, 0) / winners.length : 0
  const avgLoss = losers.length ? losers.reduce((s, t) => s + t.return_pct, 0) / losers.length : 0
  const bestTrade = executed.reduce((best, t) => t.return_pct > (best?.return_pct || -Infinity) ? t : best, null)
  const worstTrade = executed.reduce((worst, t) => t.return_pct < (worst?.return_pct || Infinity) ? t : worst, null)

  const HistTooltip = ({ active, payload }) => {
    if (!active || !payload?.length) return null
    const d = payload[0].payload
    return (
      <div className="chart-tooltip glass-panel">
        <div className="tooltip-label mono">{d.low}% to {d.low + 5}%</div>
        <div className="tooltip-row">
          <span className="tooltip-name">Trades</span>
          <span className="tooltip-val mono">{d.count}</span>
        </div>
      </div>
    )
  }

  return (
    <div className="section-panel glass-panel wl-panel">
      <div className="section-title">Win / Loss Analysis</div>

      <div className="wl-top-row">
        {/* Pie chart */}
        <div className="wl-pie-wrap">
          <ResponsiveContainer width={130} height={130}>
            <PieChart>
              <Pie
                data={pieData}
                cx="50%"
                cy="50%"
                innerRadius={38}
                outerRadius={56}
                dataKey="value"
                stroke="none"
                startAngle={90}
                endAngle={-270}
              >
                {pieData.map((d, i) => (
                  <Cell key={i} fill={d.color} fillOpacity={0.75} />
                ))}
              </Pie>
            </PieChart>
          </ResponsiveContainer>
          <div className="wl-pie-center mono">
            {((winners.length / (executed.length || 1)) * 100).toFixed(0)}%
          </div>
        </div>

        {/* Stats */}
        <div className="wl-stats">
          <div className="wl-stat-row">
            <span className="wl-stat-label">Winners</span>
            <span className="wl-stat-val positive mono">{winners.length}</span>
          </div>
          <div className="wl-stat-row">
            <span className="wl-stat-label">Losers</span>
            <span className="wl-stat-val negative mono">{losers.length}</span>
          </div>
          <div className="wl-stat-row">
            <span className="wl-stat-label">Avg Win</span>
            <span className="wl-stat-val positive mono">{(avgWin * 100).toFixed(2)}%</span>
          </div>
          <div className="wl-stat-row">
            <span className="wl-stat-label">Avg Loss</span>
            <span className="wl-stat-val negative mono">{(avgLoss * 100).toFixed(2)}%</span>
          </div>
          {bestTrade && (
            <div className="wl-stat-row">
              <span className="wl-stat-label">Best</span>
              <span className="wl-stat-val positive mono">{bestTrade.ticker} {(bestTrade.return_pct * 100).toFixed(1)}%</span>
            </div>
          )}
          {worstTrade && (
            <div className="wl-stat-row">
              <span className="wl-stat-label">Worst</span>
              <span className="wl-stat-val negative mono">{worstTrade.ticker} {(worstTrade.return_pct * 100).toFixed(1)}%</span>
            </div>
          )}
        </div>
      </div>

      {/* Return distribution histogram */}
      <div className="wl-hist-wrap">
        <ResponsiveContainer width="100%" height={160}>
          <BarChart data={histogram} margin={{ top: 4, right: 4, left: 0, bottom: 0 }}>
            <CartesianGrid strokeDasharray="3 3" stroke="rgba(255,255,255,0.04)" />
            <XAxis
              dataKey="range"
              tick={{ fill: '#a7b6ca', fontSize: 11, fontFamily: 'IBM Plex Mono' }}
              axisLine={{ stroke: 'rgba(166, 186, 212, 0.25)' }}
              tickLine={false}
            />
            <YAxis
              tick={{ fill: '#a7b6ca', fontSize: 11, fontFamily: 'IBM Plex Mono' }}
              axisLine={false}
              tickLine={false}
              width={30}
            />
            <Tooltip content={<HistTooltip />} />
            <Bar dataKey="count" radius={[3, 3, 0, 0]} barSize={20}>
              {histogram.map((d, i) => (
                <Cell key={i} fill={d.low >= 0 ? '#34d399' : '#ef5b6b'} fillOpacity={0.65} />
              ))}
            </Bar>
          </BarChart>
        </ResponsiveContainer>
      </div>
    </div>
  )
}
