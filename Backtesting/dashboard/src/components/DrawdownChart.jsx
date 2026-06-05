import { AreaChart, Area, XAxis, YAxis, CartesianGrid, Tooltip, ResponsiveContainer } from 'recharts'
import './DrawdownChart.css'

export default function DrawdownChart({ drawdown }) {
  const data = drawdown.map(d => ({
    month: d.month,
    drawdown: +(d.drawdown * 100).toFixed(2),
  }))

  const CustomTooltip = ({ active, payload, label }) => {
    if (!active || !payload?.length) return null
    return (
      <div className="chart-tooltip glass-panel">
        <div className="tooltip-label mono">{label}</div>
        <div className="tooltip-row">
          <span className="tooltip-dot" style={{ background: '#ef5b6b' }} />
          <span className="tooltip-name">Drawdown</span>
          <span className="tooltip-val mono negative">{payload[0].value.toFixed(2)}%</span>
        </div>
      </div>
    )
  }

  return (
    <div className="section-panel glass-panel dd-panel">
      <div className="section-title">Drawdown</div>
      <div className="dd-chart-wrap">
        <ResponsiveContainer width="100%" height={340}>
          <AreaChart data={data} margin={{ top: 8, right: 8, left: 0, bottom: 0 }}>
            <defs>
              <linearGradient id="gDD" x1="0" y1="0" x2="0" y2="1">
                <stop offset="0%" stopColor="#ef5b6b" stopOpacity={0.3} />
                <stop offset="100%" stopColor="#ef5b6b" stopOpacity={0.02} />
              </linearGradient>
            </defs>
            <CartesianGrid strokeDasharray="3 3" stroke="rgba(255,255,255,0.04)" />
            <XAxis
              dataKey="month"
              tick={{ fill: '#a7b6ca', fontSize: 11, fontFamily: 'IBM Plex Mono' }}
              axisLine={{ stroke: 'rgba(166, 186, 212, 0.25)' }}
              tickLine={false}
              interval="preserveStartEnd"
            />
            <YAxis
              tick={{ fill: '#a7b6ca', fontSize: 11, fontFamily: 'IBM Plex Mono' }}
              axisLine={false}
              tickLine={false}
              tickFormatter={v => `${v}%`}
              width={48}
              domain={['dataMin', 0]}
            />
            <Tooltip content={<CustomTooltip />} />
            <Area
              type="monotone"
              dataKey="drawdown"
              stroke="#ef5b6b"
              strokeWidth={1.5}
              fill="url(#gDD)"
              dot={false}
              activeDot={{ r: 3, fill: '#ef5b6b', stroke: '#06060c', strokeWidth: 2 }}
            />
          </AreaChart>
        </ResponsiveContainer>
      </div>
    </div>
  )
}
