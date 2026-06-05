import { AreaChart, Area, LineChart, Line, XAxis, YAxis, CartesianGrid, Tooltip, ResponsiveContainer, Legend } from 'recharts'
import { useMemo } from 'react'
import './EquityCurve.css'

export default function EquityCurve({ equity, spy }) {
  const merged = useMemo(() => {
    const spyMap = {}
    spy.forEach(s => { spyMap[s.month] = s.spy_equity })
    return equity.map(e => ({
      month: e.month,
      strategy: Math.round(e.total_equity),
      spy: Math.round(spyMap[e.month] || 0),
    }))
  }, [equity, spy])

  const CustomTooltip = ({ active, payload, label }) => {
    if (!active || !payload?.length) return null
    return (
      <div className="chart-tooltip glass-panel">
        <div className="tooltip-label mono">{label}</div>
        {payload.map((p, i) => (
          <div key={i} className="tooltip-row">
            <span className="tooltip-dot" style={{ background: p.color }} />
            <span className="tooltip-name">{p.name}</span>
            <span className="tooltip-val mono">${p.value?.toLocaleString()}</span>
          </div>
        ))}
      </div>
    )
  }

  return (
    <div className="section-panel glass-panel">
      <div className="section-title">Equity Curve</div>
      <div className="equity-chart-wrap">
        <ResponsiveContainer width="100%" height={340}>
          <AreaChart data={merged} margin={{ top: 8, right: 8, left: 0, bottom: 0 }}>
            <defs>
              <linearGradient id="gStrat" x1="0" y1="0" x2="0" y2="1">
                <stop offset="0%" stopColor="#4cd9f0" stopOpacity={0.25} />
                <stop offset="100%" stopColor="#4cd9f0" stopOpacity={0.01} />
              </linearGradient>
              <linearGradient id="gSpy" x1="0" y1="0" x2="0" y2="1">
                <stop offset="0%" stopColor="#8b6cf0" stopOpacity={0.15} />
                <stop offset="100%" stopColor="#8b6cf0" stopOpacity={0.01} />
              </linearGradient>
            </defs>
            <CartesianGrid strokeDasharray="3 3" stroke="rgba(255,255,255,0.04)" />
            <XAxis
              dataKey="month"
              tick={{ fill: '#a7b6ca', fontSize: 12, fontFamily: 'IBM Plex Mono' }}
              axisLine={{ stroke: 'rgba(166, 186, 212, 0.25)' }}
              tickLine={false}
              interval="preserveStartEnd"
            />
            <YAxis
              tick={{ fill: '#a7b6ca', fontSize: 12, fontFamily: 'IBM Plex Mono' }}
              axisLine={false}
              tickLine={false}
              tickFormatter={v => `$${(v / 1000).toFixed(0)}k`}
              width={55}
            />
            <Tooltip content={<CustomTooltip />} />
            <Legend
              verticalAlign="top"
              height={36}
              formatter={(val) => <span style={{ color: '#d8e2f1', fontSize: 13, fontWeight: 600 }}>{val}</span>}
            />
            <Area
              type="monotone"
              dataKey="strategy"
              name="Strategy"
              stroke="#4cd9f0"
              strokeWidth={2}
              fill="url(#gStrat)"
              dot={false}
              activeDot={{ r: 4, fill: '#4cd9f0', stroke: '#06060c', strokeWidth: 2 }}
            />
            <Area
              type="monotone"
              dataKey="spy"
              name="SPY Benchmark"
              stroke="#8b6cf0"
              strokeWidth={1.5}
              fill="url(#gSpy)"
              dot={false}
              strokeDasharray="4 3"
              activeDot={{ r: 3, fill: '#8b6cf0', stroke: '#06060c', strokeWidth: 2 }}
            />
          </AreaChart>
        </ResponsiveContainer>
      </div>
    </div>
  )
}
