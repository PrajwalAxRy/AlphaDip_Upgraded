import { useState, useMemo } from 'react'
import './TradeLogTable.css'

export default function TradeLogTable({ trades }) {
  const [sortKey, setSortKey] = useState('month')
  const [sortDir, setSortDir] = useState('desc')
  const [filter, setFilter] = useState('')

  const sorted = useMemo(() => {
    let list = [...trades]
    if (filter) {
      const q = filter.toLowerCase()
      list = list.filter(t =>
        (t.ticker || '').toLowerCase().includes(q) ||
        t.month.includes(q) ||
        (t.regime || '').toLowerCase().includes(q) ||
        (t.no_buy_reason || '').toLowerCase().includes(q)
      )
    }
    list.sort((a, b) => {
      let va = a[sortKey], vb = b[sortKey]
      if (va == null) va = -Infinity
      if (vb == null) vb = -Infinity
      if (typeof va === 'string') return sortDir === 'asc' ? va.localeCompare(vb) : vb.localeCompare(va)
      return sortDir === 'asc' ? va - vb : vb - va
    })
    return list
  }, [trades, sortKey, sortDir, filter])

  const handleSort = (key) => {
    if (sortKey === key) setSortDir(d => d === 'asc' ? 'desc' : 'asc')
    else { setSortKey(key); setSortDir('desc') }
  }

  const cols = [
    { key: 'month', label: 'Month', w: '90px' },
    { key: 'regime', label: 'Regime', w: '70px' },
    { key: 'ticker', label: 'Ticker', w: '70px' },
    { key: 'alpha_score', label: 'Score', w: '70px' },
    { key: 'buy_price', label: 'Buy $', w: '80px' },
    { key: 'shares', label: 'Shares', w: '65px' },
    { key: 'sell_price', label: 'Sell $', w: '80px' },
    { key: 'pnl', label: 'P&L', w: '90px' },
    { key: 'return_pct', label: 'Return', w: '80px' },
    { key: 'no_buy_reason', label: 'No-Buy Reason', w: '360px' },
  ]

  return (
    <div className="section-panel glass-panel trade-log-panel">
      <div className="trade-log-header">
        <div className="section-title">Trade Log</div>
        <input
          type="text"
          className="trade-filter mono"
          placeholder="Filter by ticker, month..."
          value={filter}
          onChange={e => setFilter(e.target.value)}
        />
      </div>
      <div className="trade-table-wrap">
        <table className="trade-table">
          <thead>
            <tr>
              {cols.map(c => (
                <th
                  key={c.key}
                  style={{ width: c.w }}
                  className={sortKey === c.key ? 'sorted' : ''}
                  onClick={() => handleSort(c.key)}
                >
                  {c.label}
                  {sortKey === c.key && <span className="sort-arrow">{sortDir === 'asc' ? ' ↑' : ' ↓'}</span>}
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {sorted.map((t, i) => (
              <tr key={i} className={t.ticker ? '' : 'row-skip'}>
                <td className="mono">{t.month}</td>
                <td><span className={`regime-badge regime-${(t.regime || '').toLowerCase()}`}>{t.regime || '—'}</span></td>
                <td className="mono ticker-cell">{t.ticker || '—'}</td>
                <td className="mono">{t.alpha_score != null ? t.alpha_score.toFixed(3) : '—'}</td>
                <td className="mono">{t.buy_price != null ? `$${t.buy_price.toFixed(2)}` : '—'}</td>
                <td className="mono">{t.shares || '—'}</td>
                <td className="mono">{t.sell_price != null ? `$${t.sell_price.toFixed(2)}` : '—'}</td>
                <td className={`mono ${t.pnl > 0 ? 'positive' : t.pnl < 0 ? 'negative' : ''}`}>
                  {t.pnl != null ? `${t.pnl >= 0 ? '+' : ''}$${t.pnl.toFixed(2)}` : '—'}
                </td>
                <td className={`mono ${t.return_pct > 0 ? 'positive' : t.return_pct < 0 ? 'negative' : ''}`}>
                  {t.return_pct != null ? `${(t.return_pct * 100).toFixed(2)}%` : '—'}
                </td>
                <td className="reason-cell">{t.no_buy_reason || '—'}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <div className="trade-log-footer muted">
        {sorted.length} of {trades.length} trades
      </div>
    </div>
  )
}
