import React, { useState, useEffect, useContext } from 'react'
import { LineChart, Line, XAxis, YAxis, Tooltip, ResponsiveContainer } from 'recharts'
import { Play, Pause, Square, TrendingUp, TrendingDown, Activity, DollarSign, Percent, Target } from 'lucide-react'
import { useApi, apiPost } from '../hooks/useApi'
import { ToastContext } from '../App'

function MetricCard({ label, value, sub, positive }) {
  return (
    <div className="bg-surface border border-border rounded-xl p-5">
      <p className="text-text/50 text-xs uppercase tracking-widest mb-1">{label}</p>
      <p className={`font-mono text-2xl font-bold ${positive === true ? 'text-green' : positive === false ? 'text-red' : 'text-text'}`}>
        {value}
      </p>
      {sub && <p className="text-text/40 text-xs mt-1 font-mono">{sub}</p>}
    </div>
  )
}

function TradeRow({ trade }) {
  const pnl = trade.pnl_usdt || 0
  return (
    <div className="flex items-center justify-between py-2 border-b border-border/40 last:border-0">
      <div className="flex items-center gap-2">
        <span className={`text-xs px-2 py-0.5 rounded font-mono ${trade.direction === 'long' ? 'bg-green/10 text-green' : 'bg-red/10 text-red'}`}>
          {trade.direction === 'long' ? 'ЛОНГ' : 'ШОРТ'}
        </span>
        <span className="text-sm font-medium">{trade.symbol.replace('USDT', '/USDT')}</span>
        <span className="text-text/40 text-xs">{trade.strategy_name}</span>
      </div>
      <div className="text-right">
        <span className={`font-mono text-sm font-bold ${pnl >= 0 ? 'text-green' : 'text-red'}`}>
          {pnl >= 0 ? '+' : ''}{pnl.toFixed(2)}$
        </span>
        <span className="text-text/40 text-xs block">{trade.ai_confidence?.toFixed(0)}% AI</span>
      </div>
    </div>
  )
}

export default function Dashboard() {
  const addToast = useContext(ToastContext)
  const { data, loading, refetch } = useApi('/dashboard')
  const { data: balanceHistory } = useApi('/analytics')
  const [ws, setWs] = useState(null)
  const [livePrices, setLivePrices] = useState({})

  useEffect(() => {
    const socket = new WebSocket(`ws://${window.location.hostname}:8000/ws`)
    socket.onmessage = (e) => {
      const msg = JSON.parse(e.data)
      if (msg.type === 'prices') setLivePrices(msg.data)
    }
    setWs(socket)
    return () => socket.close()
  }, [])

  const setMode = async (mode) => {
    try {
      await apiPost('/mode', { mode })
      addToast(`Режим переключён: ${mode}`, 'success')
      refetch()
    } catch (e) {
      addToast(e.message, 'error')
    }
  }

  if (loading) {
    return (
      <div className="p-6 grid grid-cols-3 gap-4">
        {[...Array(6)].map((_, i) => (
          <div key={i} className="skeleton h-24 rounded-xl" />
        ))}
      </div>
    )
  }

  const d = data || {}
  const modeBadge = d.mode === 'live' ? 'bg-green/20 text-green' : d.mode === 'paused' ? 'bg-yellow/20 text-yellow' : 'bg-yellow/20 text-yellow'
  const equityData = balanceHistory?.daily_stats?.map(s => ({ date: s.date, balance: s.balance })) || []

  return (
    <div className="p-6 space-y-6">
      {/* Хедер */}
      <div className="flex items-center justify-between">
        <div className="flex items-center gap-3">
          <h1 className="font-sans font-black text-2xl tracking-widest text-accent">CRYPTEX</h1>
          <span className={`text-xs px-3 py-1 rounded-full font-mono font-bold uppercase ${modeBadge}`}>
            {d.mode || 'paper'}
          </span>
          <span className="flex items-center gap-1 text-green text-xs">
            <span className="w-2 h-2 rounded-full bg-green animate-pulse" />
            Активен
          </span>
        </div>
        <div className="flex gap-2">
          <button onClick={() => setMode('paper')} className="flex items-center gap-1 px-3 py-1.5 bg-surface2 border border-border rounded-lg text-xs hover:border-accent/40 transition-colors">
            <Play size={14} /> Запуск
          </button>
          <button onClick={() => setMode('paused')} className="flex items-center gap-1 px-3 py-1.5 bg-surface2 border border-border rounded-lg text-xs hover:border-yellow/40 transition-colors">
            <Pause size={14} /> Пауза
          </button>
          <button onClick={() => setMode('paused')} className="flex items-center gap-1 px-3 py-1.5 bg-surface2 border border-border rounded-lg text-xs hover:border-red/40 transition-colors">
            <Square size={14} /> Стоп
          </button>
        </div>
      </div>

      {/* Метрики */}
      <div className="grid grid-cols-2 md:grid-cols-3 lg:grid-cols-6 gap-4">
        <MetricCard label="Баланс" value={`$${(d.balance || 0).toLocaleString('ru', { maximumFractionDigits: 2 })}`} />
        <MetricCard label="Общий PnL" value={`${d.total_pnl >= 0 ? '+' : ''}$${(d.total_pnl || 0).toFixed(2)}`} positive={d.total_pnl >= 0} />
        <MetricCard label="Win Rate" value={`${(d.win_rate || 0).toFixed(1)}%`} positive={d.win_rate >= 55} />
        <MetricCard label="Позиции" value={d.open_positions || 0} />
        <MetricCard label="Дневной PnL" value={`${d.daily_pnl >= 0 ? '+' : ''}$${(d.daily_pnl || 0).toFixed(2)}`} positive={d.daily_pnl >= 0} />
        <MetricCard label="Profit Factor" value={(d.profit_factor || 0).toFixed(2)} positive={d.profit_factor >= 1.4} />
      </div>

      {/* График баланса */}
      {equityData.length > 1 && (
        <div className="bg-surface border border-border rounded-xl p-5">
          <p className="text-text/50 text-xs uppercase tracking-widest mb-4">Кривая баланса (30 дней)</p>
          <ResponsiveContainer width="100%" height={160}>
            <LineChart data={equityData}>
              <XAxis dataKey="date" hide />
              <YAxis hide domain={['auto', 'auto']} />
              <Tooltip
                contentStyle={{ background: '#0d1117', border: '1px solid #1e2d3d', borderRadius: 8 }}
                labelStyle={{ color: '#e2e8f0', fontSize: 12 }}
                formatter={(v) => [`$${v.toFixed(2)}`, 'Баланс']}
              />
              <Line type="monotone" dataKey="balance" stroke="#00e5ff" strokeWidth={2} dot={false} />
            </LineChart>
          </ResponsiveContainer>
        </div>
      )}

      {/* Строка 1: Последние сделки + AI Analysis */}
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
        {/* Последние сделки */}
        <div className="bg-surface border border-border rounded-xl p-5">
          <p className="text-text/50 text-xs uppercase tracking-widest mb-4">Последние сделки</p>
          {(d.recent_trades || []).length === 0 ? (
            <p className="text-text/30 text-sm text-center py-4">Нет сделок</p>
          ) : (
            (d.recent_trades || []).map(t => <TradeRow key={t.id} trade={t} />)
          )}
        </div>

        {/* AI Analysis */}
        <div className="bg-surface border border-border rounded-xl p-5">
          <p className="text-text/50 text-xs uppercase tracking-widest mb-4">AI Анализ</p>
          {(d.ai_analysis || []).map((a, i) => (
            <div key={i} className="mb-3 pb-3 border-b border-border/40 last:border-0">
              <div className="flex items-center justify-between mb-1">
                <span className="text-sm font-medium">{a.symbol}</span>
                <span className={`text-xs font-mono px-2 py-0.5 rounded ${
                  a.decision === 'long' ? 'bg-green/10 text-green' :
                  a.decision === 'short' ? 'bg-red/10 text-red' : 'bg-surface2 text-text/40'
                }`}>
                  {a.decision?.toUpperCase()} {a.confidence ? `${a.confidence.toFixed(0)}%` : ''}
                </span>
              </div>
              <p className="text-text/60 text-xs">{a.reasoning || 'Нет данных'}</p>
            </div>
          ))}
          {!(d.ai_analysis || []).length && (
            <p className="text-text/30 text-sm text-center py-4">Нет анализа</p>
          )}
        </div>
      </div>

      {/* Строка 2: Whale Alerts + Новости */}
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
        {/* Whale Alerts */}
        <div className="bg-surface border border-border rounded-xl p-5">
          <p className="text-text/50 text-xs uppercase tracking-widest mb-4">🐋 Whale Alerts</p>
          {(d.whale_alerts || []).map((e, i) => (
            <div key={i} className="flex items-center justify-between py-2 border-b border-border/40 last:border-0">
              <div>
                <span className="text-sm font-medium">{e.symbol?.replace('USDT', '')}</span>
                <span className={`ml-2 text-xs ${e.direction === 'buy' ? 'text-green' : 'text-red'}`}>
                  {e.direction === 'buy' ? '↑ buy' : '↓ sell'}
                </span>
              </div>
              <div className="text-right">
                <span className="font-mono text-sm">${(e.amount_usd / 1e6).toFixed(1)}M</span>
                <span className="text-text/40 text-xs block">Impact: {e.impact_score}/10</span>
              </div>
            </div>
          ))}
          {!(d.whale_alerts || []).length && (
            <p className="text-text/30 text-sm text-center py-4">Нет событий</p>
          )}
        </div>

        {/* Новости */}
        <div className="bg-surface border border-border rounded-xl p-5">
          <p className="text-text/50 text-xs uppercase tracking-widest mb-4">📰 Новости</p>
          {(d.news || []).map((n, i) => (
            <div key={i} className="py-2 border-b border-border/40 last:border-0">
              <div className="flex items-center gap-2 mb-0.5">
                <span className={`text-xs px-1.5 py-0.5 rounded font-mono ${
                  n.sentiment === 'bullish' ? 'bg-green/10 text-green' :
                  n.sentiment === 'bearish' ? 'bg-red/10 text-red' : 'bg-surface2 text-text/40'
                }`}>
                  {n.sentiment}
                </span>
                <span className="text-text/40 text-xs">{n.impact_score}/10</span>
              </div>
              <p className="text-sm text-text/80 leading-tight">{n.title}</p>
            </div>
          ))}
          {!(d.news || []).length && (
            <p className="text-text/30 text-sm text-center py-4">Нет новостей</p>
          )}
        </div>
      </div>

      {/* Fear & Greed */}
      {d.fear_greed?.value && (
        <div className="bg-surface border border-border rounded-xl p-5">
          <div className="flex items-center justify-between">
            <div>
              <p className="text-text/50 text-xs uppercase tracking-widest mb-1">Fear & Greed Index</p>
              <p className="font-mono text-3xl font-bold text-accent">{d.fear_greed.value}</p>
              <p className="text-text/60 text-sm">{d.fear_greed.classification}</p>
            </div>
            <div className="w-48 h-3 bg-surface2 rounded-full overflow-hidden">
              <div
                className="h-full rounded-full transition-all"
                style={{
                  width: `${d.fear_greed.value}%`,
                  background: d.fear_greed.value < 25 ? '#ff3d71' : d.fear_greed.value < 50 ? '#ffd60a' : '#00ff88',
                }}
              />
            </div>
          </div>
        </div>
      )}
    </div>
  )
}
