import React, { useState, useEffect } from 'react'
import { LineChart, Line, XAxis, YAxis, Tooltip, ResponsiveContainer, BarChart, Bar, Cell } from 'recharts'
import { Play, Loader } from 'lucide-react'
import { useApi, apiPost } from '../hooks/useApi'

const STRATEGIES = [
  'dca_accumulation', 'breakout_volume', 'whale_accumulation',
  'ema_crossover', 'liquidation_hunt', 'funding_arbitrage', 'scalping_volume',
]

const PAIRS = ['BTCUSDT', 'ETHUSDT', 'SOLUSDT', 'BNBUSDT']

export default function Backtest() {
  const [form, setForm] = useState({
    symbol: 'BTCUSDT',
    days: 30,
    strategies: [...STRATEGIES],
  })
  const [taskId, setTaskId] = useState(null)
  const [taskData, setTaskData] = useState(null)
  const [running, setRunning] = useState(false)
  const { data: results } = useApi('/backtest')

  // Polling результата задачи
  useEffect(() => {
    if (!taskId || taskData?.status === 'completed' || taskData?.status === 'error') return
    const interval = setInterval(async () => {
      try {
        const res = await fetch(`/api/backtest/${taskId}`)
        const data = await res.json()
        setTaskData(data)
        if (data.status === 'completed' || data.status === 'error') {
          setRunning(false)
          clearInterval(interval)
        }
      } catch {}
    }, 2000)
    return () => clearInterval(interval)
  }, [taskId, taskData?.status])

  const handleRun = async () => {
    try {
      setRunning(true)
      setTaskData(null)
      const res = await apiPost('/backtest/run', form)
      setTaskId(res.task_id)
    } catch (e) {
      setRunning(false)
      alert(e.message)
    }
  }

  const toggleStrategy = (name) => {
    setForm(f => ({
      ...f,
      strategies: f.strategies.includes(name)
        ? f.strategies.filter(s => s !== name)
        : [...f.strategies, name],
    }))
  }

  const activeResult = taskData?.status === 'completed' ? taskData : null
  const stats = activeResult?.stats

  return (
    <div className="p-6 space-y-6">
      <h1 className="font-sans font-bold text-xl">Бэктест</h1>

      {/* Форма */}
      <div className="bg-surface border border-border rounded-xl p-5 space-y-5">
        <div className="grid grid-cols-1 md:grid-cols-3 gap-4">
          {/* Пара */}
          <div>
            <label className="text-text/40 text-xs uppercase tracking-widest block mb-2">Пара</label>
            <select
              value={form.symbol}
              onChange={e => setForm(f => ({ ...f, symbol: e.target.value }))}
              className="w-full bg-surface2 border border-border rounded-lg px-3 py-2 text-sm text-text focus:outline-none focus:border-accent/40"
            >
              {PAIRS.map(p => <option key={p} value={p}>{p.replace('USDT', '/USDT')}</option>)}
            </select>
          </div>

          {/* Период */}
          <div>
            <label className="text-text/40 text-xs uppercase tracking-widest block mb-2">Период (дней)</label>
            <input
              type="number"
              min={7} max={365}
              value={form.days}
              onChange={e => setForm(f => ({ ...f, days: +e.target.value }))}
              className="w-full bg-surface2 border border-border rounded-lg px-3 py-2 text-sm text-text focus:outline-none focus:border-accent/40 font-mono"
            />
          </div>

          {/* Кнопка запуска */}
          <div className="flex items-end">
            <button
              onClick={handleRun}
              disabled={running}
              className="w-full flex items-center justify-center gap-2 px-4 py-2.5 bg-accent text-bg font-bold rounded-lg hover:bg-accent/80 transition-colors disabled:opacity-50"
            >
              {running ? <Loader size={18} className="animate-spin" /> : <Play size={18} />}
              {running ? `${taskData?.progress || 0}%` : 'Запустить'}
            </button>
          </div>
        </div>

        {/* Стратегии */}
        <div>
          <label className="text-text/40 text-xs uppercase tracking-widest block mb-2">Стратегии</label>
          <div className="flex flex-wrap gap-2">
            {STRATEGIES.map(s => (
              <button
                key={s}
                onClick={() => toggleStrategy(s)}
                className={`px-3 py-1.5 text-xs rounded-lg border transition-colors ${
                  form.strategies.includes(s)
                    ? 'bg-accent/10 border-accent/30 text-accent'
                    : 'bg-surface2 border-border text-text/40'
                }`}
              >
                {s.replace(/_/g, ' ')}
              </button>
            ))}
          </div>
        </div>
      </div>

      {/* Прогресс */}
      {running && (
        <div className="bg-surface border border-border rounded-xl p-5">
          <div className="flex items-center justify-between mb-2">
            <span className="text-sm">Прогон стратегий...</span>
            <span className="font-mono text-accent">{taskData?.progress || 0}%</span>
          </div>
          <div className="w-full h-2 bg-surface2 rounded-full overflow-hidden">
            <div
              className="h-full bg-accent rounded-full transition-all"
              style={{ width: `${taskData?.progress || 0}%` }}
            />
          </div>
        </div>
      )}

      {/* Результаты */}
      {stats && (
        <div className="space-y-5">
          {/* Метрики */}
          <div className="grid grid-cols-2 md:grid-cols-4 gap-4">
            <div className="bg-surface border border-border rounded-xl p-5">
              <p className="text-text/50 text-xs uppercase tracking-widest mb-1">Win Rate</p>
              <p className={`font-mono text-2xl font-bold ${stats.win_rate >= 55 ? 'text-green' : 'text-red'}`}>
                {stats.win_rate?.toFixed(1)}%
              </p>
            </div>
            <div className="bg-surface border border-border rounded-xl p-5">
              <p className="text-text/50 text-xs uppercase tracking-widest mb-1">Profit Factor</p>
              <p className={`font-mono text-2xl font-bold ${stats.profit_factor >= 1.4 ? 'text-green' : stats.profit_factor >= 1 ? 'text-yellow' : 'text-red'}`}>
                {stats.profit_factor?.toFixed(2)}
              </p>
            </div>
            <div className="bg-surface border border-border rounded-xl p-5">
              <p className="text-text/50 text-xs uppercase tracking-widest mb-1">Итог. PnL</p>
              <p className={`font-mono text-2xl font-bold ${stats.total_pnl >= 0 ? 'text-green' : 'text-red'}`}>
                {stats.total_pnl >= 0 ? '+' : ''}{stats.total_pnl?.toFixed(2)}$
              </p>
            </div>
            <div className="bg-surface border border-border rounded-xl p-5">
              <p className="text-text/50 text-xs uppercase tracking-widest mb-1">Сделок</p>
              <p className="font-mono text-2xl font-bold">{stats.total_trades}</p>
            </div>
          </div>

          {/* Equity Curve */}
          {activeResult?.equity_curve?.length > 1 && (
            <div className="bg-surface border border-border rounded-xl p-5">
              <p className="text-text/50 text-xs uppercase tracking-widest mb-4">Equity Curve</p>
              <ResponsiveContainer width="100%" height={200}>
                <LineChart data={activeResult.equity_curve}>
                  <XAxis dataKey="date" hide />
                  <YAxis hide domain={['auto', 'auto']} />
                  <Tooltip
                    contentStyle={{ background: '#0d1117', border: '1px solid #1e2d3d', borderRadius: 8 }}
                    formatter={(v) => [`$${v.toFixed(2)}`, 'Баланс']}
                  />
                  <Line type="monotone" dataKey="balance" stroke="#00e5ff" strokeWidth={2} dot={false} />
                </LineChart>
              </ResponsiveContainer>
            </div>
          )}

          {/* Таблица сделок */}
          {activeResult?.trades?.length > 0 && (
            <div className="bg-surface border border-border rounded-xl overflow-hidden">
              <div className="px-5 py-3 border-b border-border">
                <p className="text-text/50 text-xs uppercase tracking-widest">Сделки бэктеста (последние 100)</p>
              </div>
              <table className="w-full text-sm">
                <thead>
                  <tr className="border-b border-border text-text/40 text-xs uppercase tracking-widest">
                    <th className="text-left px-4 py-2">Пара</th>
                    <th className="text-left px-4 py-2">Стратегия</th>
                    <th className="text-left px-4 py-2">Направление</th>
                    <th className="text-right px-4 py-2">Вход</th>
                    <th className="text-right px-4 py-2">Выход</th>
                    <th className="text-right px-4 py-2">PnL %</th>
                    <th className="text-left px-4 py-2">Причина</th>
                  </tr>
                </thead>
                <tbody>
                  {activeResult.trades.map((t, i) => (
                    <tr key={i} className="border-b border-border/40 hover:bg-surface2/50">
                      <td className="px-4 py-2">{t.symbol.replace('USDT', '/USDT')}</td>
                      <td className="px-4 py-2 text-text/60">{t.strategy}</td>
                      <td className="px-4 py-2">
                        <span className={`text-xs px-2 py-0.5 rounded ${t.direction === 'long' ? 'bg-green/10 text-green' : 'bg-red/10 text-red'}`}>
                          {t.direction === 'long' ? 'ЛОНГ' : 'ШОРТ'}
                        </span>
                      </td>
                      <td className="px-4 py-2 text-right font-mono">${t.entry?.toFixed(2)}</td>
                      <td className="px-4 py-2 text-right font-mono">${t.exit?.toFixed(2)}</td>
                      <td className={`px-4 py-2 text-right font-mono font-bold ${t.pnl_pct >= 0 ? 'text-green' : 'text-red'}`}>
                        {t.pnl_pct >= 0 ? '+' : ''}{t.pnl_pct?.toFixed(2)}%
                      </td>
                      <td className="px-4 py-2 text-text/50">{t.result}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </div>
      )}

      {/* Ошибка */}
      {taskData?.status === 'error' && (
        <div className="bg-red/10 border border-red/30 rounded-xl p-5">
          <p className="text-red font-bold">Ошибка бэктеста</p>
          <p className="text-text/60 text-sm mt-1">{taskData.message}</p>
        </div>
      )}
    </div>
  )
}
