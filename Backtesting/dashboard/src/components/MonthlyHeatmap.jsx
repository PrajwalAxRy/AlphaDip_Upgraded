import { useMemo } from 'react'
import './MonthlyHeatmap.css'

export default function MonthlyHeatmap({ trades }) {
  const { years, months, cellMap, minRet, maxRet } = useMemo(() => {
    const executed = trades.filter(t => t.return_pct != null)
    const map = {}
    const yrs = new Set()

    executed.forEach(t => {
      const [y, m] = t.month.split('-')
      yrs.add(y)
      map[`${y}-${m}`] = t.return_pct
    })

    const sortedYrs = [...yrs].sort()
    const mons = ['01','02','03','04','05','06','07','08','09','10','11','12']
    const vals = Object.values(map)
    return {
      years: sortedYrs,
      months: mons,
      cellMap: map,
      minRet: Math.min(...vals, 0),
      maxRet: Math.max(...vals, 0),
    }
  }, [trades])

  const monthLabels = ['Jan','Feb','Mar','Apr','May','Jun','Jul','Aug','Sep','Oct','Nov','Dec']

  const getColor = (val) => {
    if (val == null) return 'transparent'
    if (val === 0) return 'rgba(255,255,255,0.04)'
    if (val > 0) {
      const intensity = Math.min(val / (maxRet || 0.1), 1)
      return `rgba(52, 211, 153, ${0.1 + intensity * 0.55})`
    }
    const intensity = Math.min(Math.abs(val) / (Math.abs(minRet) || 0.1), 1)
    return `rgba(239, 91, 107, ${0.1 + intensity * 0.55})`
  }

  return (
    <div className="section-panel glass-panel">
      <div className="section-title">Monthly Returns</div>
      <div className="heatmap-wrap">
        <table className="heatmap-table">
          <thead>
            <tr>
              <th className="hm-corner"></th>
              {monthLabels.map((m, i) => <th key={i} className="hm-month">{m}</th>)}
            </tr>
          </thead>
          <tbody>
            {years.map(y => (
              <tr key={y}>
                <td className="hm-year mono">{y}</td>
                {months.map((m, mi) => {
                  const key = `${y}-${m}`
                  const val = cellMap[key]
                  return (
                    <td key={mi} className="hm-cell" style={{ background: getColor(val) }}>
                      {val != null ? (
                        <span className={`hm-val mono ${val >= 0 ? 'positive' : 'negative'}`}>
                          {(val * 100).toFixed(1)}
                        </span>
                      ) : (
                        <span className="hm-empty">·</span>
                      )}
                    </td>
                  )
                })}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <div className="heatmap-legend">
        <span className="hm-legend-label negative">Loss</span>
        <div className="hm-legend-bar" />
        <span className="hm-legend-label positive">Gain</span>
      </div>
    </div>
  )
}
