import { useMemo, useState } from 'react'
import { ScatterChart, Scatter, XAxis, YAxis, ZAxis, CartesianGrid, Tooltip, ResponsiveContainer, BarChart, Bar, Cell } from 'recharts'
import './AlphaDiagnostics.css'

export default function AlphaDiagnostics({ diagnostics, threshold }) {
  const [view, setView] = useState('scatter') // 'scatter' | 'distribution'

  // Scatter: each eligible stock per month with its score
  const scatterData = useMemo(() => {
    const points = []
    diagnostics.forEach(d => {
      const eligible = (d.scores || []).filter(s => s.eligible && s.alpha_score != null)
      eligible.forEach(s => {
        points.push({
          month: d.date,
          ticker: s.ticker,
          score: s.alpha_score,
          s_opp: s.s_opp,
          s_setup: s.s_setup,
          s_conf: s.s_conf,
        })
      })
    })
    return points
  }, [diagnostics])

  // Distribution: histogram of alpha scores
  const distData = useMemo(() => {
    const bins = Array.from({ length: 20 }, (_, i) => ({
      range: `${(i * 0.05).toFixed(2)}`,
      count: 0,
      low: i * 0.05,
      high: (i + 1) * 0.05,
    }))
    scatterData.forEach(p => {
      const idx = Math.min(Math.floor(p.score / 0.05), 19)
      if (idx >= 0) bins[idx].count++
    })
    return bins.filter(b => b.count > 0)
  }, [scatterData])

  const ScatterTooltip = ({ active, payload }) => {
    if (!active || !payload?.length) return null
    const d = payload[0].payload
    return (
      <div className="chart-tooltip glass-panel">
        <div className="tooltip-label mono">{d.ticker} — {d.month}</div>
        <div className="tooltip-row">
          <span className="tooltip-name">Alpha Score</span>
          <span className="tooltip-val mono">{d.score.toFixed(4)}</span>
        </div>
        <div className="tooltip-row">
          <span className="tooltip-name">S_opp</span>
          <span className="tooltip-val mono">{d.s_opp.toFixed(3)}</span>
        </div>
        <div className="tooltip-row">
          <span className="tooltip-name">S_setup</span>
          <span className="tooltip-val mono">{d.s_setup.toFixed(3)}</span>
        </div>
        <div className="tooltip-row">
          <span className="tooltip-name">S_conf</span>
          <span className="tooltip-val mono">{d.s_conf.toFixed(3)}</span>
        </div>
      </div>
    )
  }

  const DistTooltip = ({ active, payload }) => {
    if (!active || !payload?.length) return null
    const d = payload[0].payload
    return (
      <div className="chart-tooltip glass-panel">
        <div className="tooltip-label mono">{d.low.toFixed(2)} – {d.high.toFixed(2)}</div>
        <div className="tooltip-row">
          <span className="tooltip-name">Count</span>
          <span className="tooltip-val mono">{d.count}</span>
        </div>
      </div>
    )
  }

  return (
    <div className="section-panel glass-panel alpha-panel">
      <div className="alpha-header">
        <div className="section-title">Alpha Score Diagnostics</div>
        <div className="alpha-toggle">
          <button className={`toggle-btn ${view === 'scatter' ? 'active' : ''}`} onClick={() => setView('scatter')}>
            Scatter
          </button>
          <button className={`toggle-btn ${view === 'distribution' ? 'active' : ''}`} onClick={() => setView('distribution')}>
            Distribution
          </button>
        </div>
      </div>

      {view === 'scatter' ? (
        <div className="alpha-chart-wrap">
          <ResponsiveContainer width="100%" height={300}>
            <ScatterChart margin={{ top: 8, right: 8, left: 0, bottom: 0 }}>
              <CartesianGrid strokeDasharray="3 3" stroke="rgba(255,255,255,0.04)" />
              <XAxis
                dataKey="month"
                tick={{ fill: '#a7b6ca', fontSize: 11, fontFamily: 'IBM Plex Mono' }}
                axisLine={{ stroke: 'rgba(166, 186, 212, 0.25)' }}
                tickLine={false}
                interval="preserveStartEnd"
                name="Month"
              />
              <YAxis
                dataKey="score"
                tick={{ fill: '#a7b6ca', fontSize: 11, fontFamily: 'IBM Plex Mono' }}
                axisLine={false}
                tickLine={false}
                name="Score"
                width={40}
                domain={[0, 1]}
              />
              <ZAxis range={[30, 30]} />
              <Tooltip content={<ScatterTooltip />} />
              {/* Threshold line via reference -- drawn as a scatter with custom shape */}
              <Scatter
                data={scatterData.filter(d => d.score >= threshold)}
                fill="#4cd9f0"
                fillOpacity={0.7}
                name="Above threshold"
              />
              <Scatter
                data={scatterData.filter(d => d.score < threshold)}
                fill="#555873"
                fillOpacity={0.35}
                name="Below threshold"
              />
            </ScatterChart>
          </ResponsiveContainer>
          <div className="threshold-line-label mono">
            Threshold: {threshold}
          </div>
        </div>
      ) : (
        <div className="alpha-chart-wrap">
          <ResponsiveContainer width="100%" height={300}>
            <BarChart data={distData} margin={{ top: 8, right: 8, left: 0, bottom: 0 }}>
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
                width={35}
              />
              <Tooltip content={<DistTooltip />} />
              <Bar dataKey="count" radius={[3, 3, 0, 0]} barSize={24}>
                {distData.map((d, i) => (
                  <Cell
                    key={i}
                    fill={d.low >= threshold ? '#4cd9f0' : '#555873'}
                    fillOpacity={d.low >= threshold ? 0.7 : 0.3}
                  />
                ))}
              </Bar>
            </BarChart>
          </ResponsiveContainer>
        </div>
      )}
    </div>
  )
}
