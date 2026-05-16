import React from 'react'
import {
  BarChart, Bar, LineChart, Line, XAxis, YAxis, Tooltip,
  ResponsiveContainer, Cell, CartesianGrid,
} from 'recharts'
import { useApi } from '../hooks/useApi'

function MetricCard({ label, value, color }) {
  return (
    <div className="bg-surface border border-border rounded-xl p-5">
      <p className="text-text/50 text-xs uppercase tracking-widest mb-1">{label}</p>
      <p className={`font-mono text-2xl font-bold ${color || 'text-text'}`}>{value}</p>
    </div>
  )
}

const HOURS = Array.from({ length: 24 }, (_, i) => String(i).padStart(2, '0'))
const DAYS = ['Пн', 'Вт', 'Ср', 'Чт', 'Пт', 'Сб', 'Вс']

export default function Analytics() {
  const { data, loading } = useApi('/analytics')

  if (loading) return (
    <div className="p-6 grid grid-cols-4 gap-4">
      {[...Array(4)].map((_, i) => <div key={i} className="skeleton h-24 rounded-xl" />)}
    </div>
  )

  const d = data || {}
  const hourly = d.hourly_heatmap || {}
  const dailyStats = d.daily_stats || []
  const pairsStats = d.pairs_stats || []
  const strategies = d.strategies || []

  // Цвет ячейки тепловой карты
  const heatColor = (val) => {
    if (!val) return '#131a24'
    if (val > 1) return `rgba(0,255,136,${Math.min(val / 5, 1)})`
    if (val < -1) return `rgba(255,61,113,${Math.min(Math.abs(val) / 5, 1)})`
    return '#1e2d3d'
  }

  return (
    <div className="p-6 space-y-6">
      <h1 className="font-sans font-bold text-xl">Аналитика</h1>

      {/* Метрики */}
      <div className="grid grid-cols-2 md:grid-cols-4 gap-4">
        <MetricCard label="Win Rate" value={`${(d.win_rate || 0).toFixed(1)}%`} color={d.win_rate >= 55 ? 'text-green' : 'text-red'} />
        <MetricCard label="Profit Factor" value={(d.profit_factor || 0).toFixed(2)} color={d.profit_factor >= 1.4 ? 'text-green' : 'text-red'} />
        <MetricCard label="Avg RR" value={`1:${(d.avg_rr || 0).toFixed(1)}`} color={d.avg_rr >= 2 ? 'text-green' : 'text-text'} />
        <MetricCard label="Max Drawdown" value={`${(d.max_drawdown || 0).toFixed(1)}%`} color="text-red" />
      </div>

      {/* PnL по дням */}
      {dailyStats.length > 0 && (
        <div className="bg-surface border border-border rounded-xl p-5">
          <p className="text-text/50 text-xs uppercase tracking-widest mb-4">PnL по дням</p>
          <ResponsiveContainer width="100%" height={200}>
            <BarChart data={dailyStats}>
              <XAxis dataKey="date" tick={{ fontSize: 11, fill: '#e2e8f0' }} tickFormatter={d => d.slice(5)} />
              <YAxis tick={{ fontSize: 11, fill: '#e2e8f0' }} />
              <Tooltip
                contentStyle={{ background: '#0d1117', border: '1px solid #1e2d3d', borderRadius: 8 }}
                formatter={(v) => [`${v >= 0 ? '+' : ''}$${v.toFixed(2)}`, 'PnL']}
              />
              <Bar dataKey="pnl" radius={[3, 3, 0, 0]}>
                {dailyStats.map((entry, i) => (
                  <Cell key={i} fill={entry.pnl >= 0 ? '#00ff88' : '#ff3d71'} />
                ))}
              </Bar>
            </BarChart>
          </ResponsiveContainer>
        </div>
      )}

      {/* Тепловая карта по часам */}
      <div className="bg-surface border border-border rounded-xl p-5">
        <p className="text-text/50 text-xs uppercase tracking-widest mb-4">Активность по часам</p>
        <div className="flex gap-1 overflow-x-auto">
          {HOURS.map(h => (
            <div key={h} className="flex flex-col items-center gap-1 min-w-[32px]">
              <div
                className="w-8 h-12 rounded"
                style={{ background: heatColor(hourly[h]) }}
                title={`${h}:00 — avg ${(hourly[h] || 0).toFixed(2)}%`}
              />
              <span className="text-text/30 text-xs">{h}</span>
            </div>
          ))}
        </div>
      </div>

      {/* Топ пар */}
      {pairsStats.length > 0 && (
        <div className="bg-surface border border-border rounded-xl p-5">
          <p className="text-text/50 text-xs uppercase tracking-widest mb-4">Топ пар по PnL</p>
          <ResponsiveContainer width="100%" height={180}>
            <BarChart data={pairsStats} layout="vertical">
              <XAxis type="number" tick={{ fontSize: 11, fill: '#e2e8f0' }} />
              <YAxis dataKey="symbol" type="category" tick={{ fontSize: 11, fill: '#e2e8f0' }} tickFormatter={s => s.replace('USDT', '')} width={50} />
              <Tooltip
                contentStyle={{ background: '#0d1117', border: '1px solid #1e2d3d', borderRadius: 8 }}
                formatter={(v) => [`${v >= 0 ? '+' : ''}$${v.toFixed(2)}`, 'PnL']}
              />
              <Bar dataKey="pnl" radius={[0, 3, 3, 0]}>
                {pairsStats.map((entry, i) => (
                  <Cell key={i} fill={entry.pnl >= 0 ? '#00ff88' : '#ff3d71'} />
                ))}
              </Bar>
            </BarChart>
          </ResponsiveContainer>
        </div>
      )}

      {/* Стратегии по PF */}
      {strategies.length > 0 && (
        <div className="bg-surface border border-border rounded-xl p-5">
          <p className="text-text/50 text-xs uppercase tracking-widest mb-4">Стратегии по Profit Factor</p>
          <ResponsiveContainer width="100%" height={200}>
            <BarChart data={strategies}>
              <XAxis dataKey="strategy_name" tick={{ fontSize: 10, fill: '#e2e8f0' }} />
              <YAxis tick={{ fontSize: 11, fill: '#e2e8f0' }} />
              <Tooltip
                contentStyle={{ background: '#0d1117', border: '1px solid #1e2d3d', borderRadius: 8 }}
                formatter={(v) => [v.toFixed(2), 'PF']}
              />
              <Bar dataKey="profit_factor" radius={[3, 3, 0, 0]}>
                {strategies.map((entry, i) => (
                  <Cell key={i} fill={entry.profit_factor >= 1.4 ? '#00ff88' : entry.profit_factor >= 1.0 ? '#ffd60a' : '#ff3d71'} />
                ))}
              </Bar>
            </BarChart>
          </ResponsiveContainer>
        </div>
      )}
    </div>
  )
}
