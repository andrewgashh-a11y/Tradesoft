import React, { useState } from 'react'
import { X, ChevronRight } from 'lucide-react'
import { useApi } from '../hooks/useApi'

const FILTERS = {
  mode: ['', 'paper', 'live'],
  market_type: ['', 'spot', 'futures'],
  status: ['', 'open', 'closed', 'cancelled'],
  symbol: ['', 'BTCUSDT', 'ETHUSDT', 'SOLUSDT', 'BNBUSDT'],
}

function FilterSelect({ label, value, options, onChange }) {
  return (
    <div className="flex flex-col gap-1">
      <label className="text-text/40 text-xs uppercase tracking-widest">{label}</label>
      <select
        value={value}
        onChange={e => onChange(e.target.value)}
        className="bg-surface2 border border-border rounded-lg px-3 py-2 text-sm text-text focus:outline-none focus:border-accent/40"
      >
        {options.map(o => (
          <option key={o} value={o}>{o || 'Все'}</option>
        ))}
      </select>
    </div>
  )
}

function TradeDetail({ trade, onClose }) {
  if (!trade) return null
  const pnl = trade.pnl_usdt || 0

  return (
    <div className="fixed inset-y-0 right-0 w-96 bg-surface border-l border-border overflow-y-auto z-50 shadow-2xl">
      <div className="p-5">
        <div className="flex items-center justify-between mb-5">
          <h2 className="font-sans font-bold text-lg">{trade.symbol.replace('USDT', '/USDT')}</h2>
          <button onClick={onClose} className="text-text/40 hover:text-text">
            <X size={20} />
          </button>
        </div>

        <div className="space-y-4">
          <div className="grid grid-cols-2 gap-3">
            <div className="bg-surface2 rounded-lg p-3">
              <p className="text-text/40 text-xs mb-1">Направление</p>
              <p className={`font-mono font-bold ${trade.direction === 'long' ? 'text-green' : 'text-red'}`}>
                {trade.direction === 'long' ? 'ЛОНГ' : 'ШОРТ'}
              </p>
            </div>
            <div className="bg-surface2 rounded-lg p-3">
              <p className="text-text/40 text-xs mb-1">PnL</p>
              <p className={`font-mono font-bold ${pnl >= 0 ? 'text-green' : 'text-red'}`}>
                {pnl >= 0 ? '+' : ''}{pnl.toFixed(2)}$
              </p>
            </div>
            <div className="bg-surface2 rounded-lg p-3">
              <p className="text-text/40 text-xs mb-1">Вход</p>
              <p className="font-mono">${trade.entry_price?.toLocaleString()}</p>
            </div>
            <div className="bg-surface2 rounded-lg p-3">
              <p className="text-text/40 text-xs mb-1">Выход</p>
              <p className="font-mono">{trade.exit_price ? `$${trade.exit_price.toLocaleString()}` : '—'}</p>
            </div>
            <div className="bg-surface2 rounded-lg p-3">
              <p className="text-text/40 text-xs mb-1">Stop Loss</p>
              <p className="font-mono text-red">${trade.stop_loss?.toLocaleString()}</p>
            </div>
            <div className="bg-surface2 rounded-lg p-3">
              <p className="text-text/40 text-xs mb-1">Take Profit</p>
              <p className="font-mono text-green">${trade.take_profit?.toLocaleString()}</p>
            </div>
          </div>

          <div className="bg-surface2 rounded-lg p-4">
            <p className="text-text/40 text-xs mb-2">AI Reasoning</p>
            <p className="text-sm text-text/80 leading-relaxed">{trade.ai_reasoning || 'Нет данных'}</p>
            <p className="text-accent text-xs mt-2 font-mono">Уверенность: {trade.ai_confidence?.toFixed(0)}%</p>
          </div>

          <div className="grid grid-cols-2 gap-3">
            <div className="bg-surface2 rounded-lg p-3">
              <p className="text-text/40 text-xs mb-1">Стратегия</p>
              <p className="text-sm">{trade.strategy_name}</p>
            </div>
            <div className="bg-surface2 rounded-lg p-3">
              <p className="text-text/40 text-xs mb-1">Тип</p>
              <p className="text-sm uppercase font-mono">{trade.market_type}{trade.leverage > 1 ? ` ${trade.leverage}x` : ''}</p>
            </div>
            <div className="bg-surface2 rounded-lg p-3">
              <p className="text-text/40 text-xs mb-1">Whale сигнал</p>
              <p className={`text-sm font-mono ${trade.whale_signal === 'buy' ? 'text-green' : trade.whale_signal === 'sell' ? 'text-red' : 'text-text/40'}`}>
                {trade.whale_signal || 'neutral'}
              </p>
            </div>
            <div className="bg-surface2 rounded-lg p-3">
              <p className="text-text/40 text-xs mb-1">Sentiment</p>
              <p className={`text-sm font-mono ${trade.news_sentiment === 'bullish' ? 'text-green' : trade.news_sentiment === 'bearish' ? 'text-red' : 'text-text/40'}`}>
                {trade.news_sentiment || 'neutral'}
              </p>
            </div>
          </div>

          <div className="bg-surface2 rounded-lg p-3">
            <p className="text-text/40 text-xs mb-1">Max Profit / Max DD</p>
            <p className="font-mono text-sm">
              <span className="text-green">+{(trade.max_profit || 0).toFixed(2)}%</span>
              {' / '}
              <span className="text-red">{(trade.max_drawdown || 0).toFixed(2)}%</span>
            </p>
          </div>

          <div className="text-text/30 text-xs font-mono space-y-1">
            <p>Открыто: {trade.open_time ? new Date(trade.open_time).toLocaleString('ru') : '—'}</p>
            <p>Закрыто: {trade.close_time ? new Date(trade.close_time).toLocaleString('ru') : '—'}</p>
            <p>Причина: {trade.close_reason || '—'}</p>
          </div>
        </div>
      </div>
    </div>
  )
}

export default function Trades() {
  const [filters, setFilters] = useState({ mode: '', status: '', symbol: '', market_type: '' })
  const [selectedTrade, setSelectedTrade] = useState(null)

  const params = new URLSearchParams()
  Object.entries(filters).forEach(([k, v]) => v && params.set(k, v))
  const { data: trades, loading } = useApi(`/trades?${params}`, [JSON.stringify(filters)])

  const setFilter = (key, value) => setFilters(f => ({ ...f, [key]: value }))

  return (
    <div className="p-6">
      <h1 className="font-sans font-bold text-xl mb-5">Сделки</h1>

      {/* Фильтры */}
      <div className="grid grid-cols-2 md:grid-cols-4 gap-4 mb-6">
        <FilterSelect label="Режим" value={filters.mode} options={FILTERS.mode} onChange={v => setFilter('mode', v)} />
        <FilterSelect label="Рынок" value={filters.market_type} options={FILTERS.market_type} onChange={v => setFilter('market_type', v)} />
        <FilterSelect label="Статус" value={filters.status} options={FILTERS.status} onChange={v => setFilter('status', v)} />
        <FilterSelect label="Пара" value={filters.symbol} options={FILTERS.symbol} onChange={v => setFilter('symbol', v)} />
      </div>

      {/* Таблица */}
      {loading ? (
        <div className="space-y-2">
          {[...Array(5)].map((_, i) => <div key={i} className="skeleton h-12 rounded-lg" />)}
        </div>
      ) : (
        <div className="bg-surface border border-border rounded-xl overflow-hidden">
          <table className="w-full text-sm">
            <thead>
              <tr className="border-b border-border text-text/40 text-xs uppercase tracking-widest">
                <th className="text-left px-4 py-3">Пара</th>
                <th className="text-left px-4 py-3">Направление</th>
                <th className="text-left px-4 py-3">Стратегия</th>
                <th className="text-right px-4 py-3">Вход</th>
                <th className="text-right px-4 py-3">SL</th>
                <th className="text-right px-4 py-3">TP</th>
                <th className="text-right px-4 py-3">PnL</th>
                <th className="text-right px-4 py-3">AI %</th>
                <th className="text-right px-4 py-3">Время</th>
                <th className="px-4 py-3"></th>
              </tr>
            </thead>
            <tbody>
              {(trades || []).map(trade => (
                <tr
                  key={trade.id}
                  className="border-b border-border/40 hover:bg-surface2/50 cursor-pointer transition-colors"
                  onClick={() => setSelectedTrade(trade)}
                >
                  <td className="px-4 py-3 font-medium">{trade.symbol.replace('USDT', '/USDT')}</td>
                  <td className="px-4 py-3">
                    <span className={`text-xs px-2 py-0.5 rounded font-mono ${trade.direction === 'long' ? 'bg-green/10 text-green' : 'bg-red/10 text-red'}`}>
                      {trade.direction === 'long' ? 'ЛОНГ' : 'ШОРТ'}
                    </span>
                    {trade.market_type === 'futures' && (
                      <span className="ml-1 text-xs text-text/40 font-mono">{trade.leverage}x</span>
                    )}
                  </td>
                  <td className="px-4 py-3 text-text/60">{trade.strategy_name}</td>
                  <td className="px-4 py-3 text-right font-mono">${trade.entry_price?.toLocaleString()}</td>
                  <td className="px-4 py-3 text-right font-mono text-red">${trade.stop_loss?.toFixed(0)}</td>
                  <td className="px-4 py-3 text-right font-mono text-green">${trade.take_profit?.toFixed(0)}</td>
                  <td className={`px-4 py-3 text-right font-mono font-bold ${(trade.pnl_usdt || 0) >= 0 ? 'text-green' : 'text-red'}`}>
                    {(trade.pnl_usdt || 0) >= 0 ? '+' : ''}{(trade.pnl_usdt || 0).toFixed(2)}$
                  </td>
                  <td className="px-4 py-3 text-right font-mono text-accent">{trade.ai_confidence?.toFixed(0)}%</td>
                  <td className="px-4 py-3 text-right text-text/40 text-xs font-mono">
                    {trade.open_time ? new Date(trade.open_time).toLocaleDateString('ru') : '—'}
                  </td>
                  <td className="px-4 py-3 text-text/30">
                    <ChevronRight size={16} />
                  </td>
                </tr>
              ))}
              {!(trades || []).length && (
                <tr><td colSpan={10} className="px-4 py-8 text-center text-text/30">Нет сделок</td></tr>
              )}
            </tbody>
          </table>
        </div>
      )}

      {/* Боковая панель деталей */}
      {selectedTrade && (
        <>
          <div className="fixed inset-0 bg-black/50 z-40" onClick={() => setSelectedTrade(null)} />
          <TradeDetail trade={selectedTrade} onClose={() => setSelectedTrade(null)} />
        </>
      )}
    </div>
  )
}
