import { BarChart, Bar, XAxis, YAxis, Tooltip, ResponsiveContainer, Cell } from 'recharts'
import { useMemo } from 'react'
import './TickerDistribution.css'

const COLORS = [
  '#4cd9f0', '#5b8def', '#8b6cf0', '#34d399',
  '#f0b84c', '#f06292', '#ef5b6b', '#4dd0e1',
  '#81c784', '#ba68c8', '#ff8a65', '#a1887f',
]

export default function TickerDistribution({ tickerCounts }) {
  const data = useMemo(() => {
    return Object.entries(tickerCounts)
      .map(([ticker, count]) => ({ ticker, count }))
      .sort((a, b) => b.count - a.count)
  }, [tickerCounts])

  const total = data.reduce((s, d) => s + d.count, 0)

  const CustomTooltip = ({ active, payload }) => {
    if (!active || !payload?.length) return null
    const d = payload[0].payload
    return (
      <div className="chart-tooltip glass-panel">
        <div className="tooltip-label mono">{d.ticker}</div>
        <div className="tooltip-row">
          <span className="tooltip-name">Picks</span>
          <span className="tooltip-val mono">{d.count}</span>
        </div>
        <div className="tooltip-row">
          <span className="tooltip-name">Share</span>
          <span className="tooltip-val mono">{((d.count / total) * 100).toFixed(1)}%</span>
        </div>
      </div>
    )
  }

  return (
    <div className="section-panel glass-panel ticker-panel">
      <div className="section-title">Pick Distribution</div>
      <div className="ticker-chart-wrap">
        <ResponsiveContainer width="100%" height={340}>
          <BarChart data={data} layout="vertical" margin={{ top: 4, right: 16, left: 4, bottom: 4 }}>
            <XAxis
              type="number"
              tick={{ fill: '#a7b6ca', fontSize: 11, fontFamily: 'IBM Plex Mono' }}
              axisLine={false}
              tickLine={false}
            />
            <YAxis
              type="category"
              dataKey="ticker"
              tick={{ fill: '#d8e2f1', fontSize: 12, fontFamily: 'IBM Plex Mono', fontWeight: 600 }}
              axisLine={false}
              tickLine={false}
              width={50}
            />
            <Tooltip content={<CustomTooltip />} cursor={{ fill: 'rgba(80, 213, 255, 0.11)' }} />
            <Bar dataKey="count" radius={[0, 4, 4, 0]} barSize={20}>
              {data.map((_, i) => (
                <Cell key={i} fill={COLORS[i % COLORS.length]} fillOpacity={0.75} />
              ))}
            </Bar>
          </BarChart>
        </ResponsiveContainer>
      </div>
    </div>
  )
}
