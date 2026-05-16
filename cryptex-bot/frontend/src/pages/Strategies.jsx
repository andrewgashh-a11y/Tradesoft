import React, { useState, useContext } from 'react'
import { useApi, apiPost } from '../hooks/useApi'
import { ToastContext } from '../App'
import { ToggleLeft, ToggleRight, TrendingUp, TrendingDown } from 'lucide-react'

const STRATEGY_LABELS = {
  dca_accumulation: 'DCA Accumulation',
  breakout_volume: 'Breakout Volume',
  whale_accumulation: 'Whale Accumulation',
  ema_crossover: 'EMA Crossover',
  liquidation_hunt: 'Liquidation Hunt',
  funding_arbitrage: 'Funding Arbitrage',
  scalping_volume: 'Scalping Volume',
}

const STRATEGY_DESC = {
  dca_accumulation: 'Накопление на RSI < 35 вблизи EMA200 с высоким объёмом',
  breakout_volume: 'Пробой сопротивления на 4H с объёмом > 2x среднего',
  whale_accumulation: 'Следование за покупками китов > $1M за 2 часа',
  ema_crossover: 'Пересечение EMA20/EMA50 на 4H с подтверждением MACD',
  liquidation_hunt: 'Вход перед кластером ликвидаций в 1.5% от цены',
  funding_arbitrage: 'Шорт при funding > +0.15%, лонг при < -0.15%',
  scalping_volume: 'Скальпинг на пробое с объёмом в 3x выше среднего',
}

function StrategyCard({ strategy, onToggle }) {
  const [expanded, setExpanded] = useState(false)

  return (
    <div
      className={`bg-surface border rounded-xl p-5 cursor-pointer transition-all ${
        strategy.active ? 'border-border hover:border-accent/30' : 'border-border/40 opacity-60'
      }`}
      onClick={() => setExpanded(e => !e)}
    >
      <div className="flex items-start justify-between">
        <div className="flex-1">
          <div className="flex items-center gap-3 mb-1">
            <h3 className="font-sans font-bold">{STRATEGY_LABELS[strategy.name] || strategy.name}</h3>
            <span className={`text-xs px-2 py-0.5 rounded font-mono uppercase ${
              strategy.market_type === 'futures' ? 'bg-accent/10 text-accent' : 'bg-yellow/10 text-yellow'
            }`}>
              {strategy.market_type}
            </span>
          </div>
          <p className="text-text/50 text-sm">{STRATEGY_DESC[strategy.name] || ''}</p>
        </div>
        <button
          onClick={e => { e.stopPropagation(); onToggle(strategy.name, !strategy.active) }}
          className="text-text/60 hover:text-accent transition-colors ml-4"
        >
          {strategy.active ? <ToggleRight size={28} className="text-accent" /> : <ToggleLeft size={28} />}
        </button>
      </div>

      {/* Метрики */}
      <div className="grid grid-cols-3 gap-3 mt-4">
        <div>
          <p className="text-text/40 text-xs mb-0.5">Win Rate</p>
          <p className={`font-mono font-bold ${strategy.win_rate >= 55 ? 'text-green' : 'text-text'}`}>
            {(strategy.win_rate || 0).toFixed(1)}%
          </p>
        </div>
        <div>
          <p className="text-text/40 text-xs mb-0.5">Profit Factor</p>
          <p className={`font-mono font-bold ${strategy.profit_factor >= 1.4 ? 'text-green' : strategy.profit_factor >= 1 ? 'text-yellow' : 'text-red'}`}>
            {(strategy.profit_factor || 0).toFixed(2)}
          </p>
        </div>
        <div>
          <p className="text-text/40 text-xs mb-0.5">Сделок</p>
          <p className="font-mono font-bold">{strategy.total_trades || 0}</p>
        </div>
      </div>

      {/* Расширенная статистика */}
      {expanded && (
        <div className="grid grid-cols-2 gap-3 mt-3 pt-3 border-t border-border/40">
          <div>
            <p className="text-text/40 text-xs mb-0.5">Лучшая сделка</p>
            <p className="font-mono text-green">{(strategy.best_trade || 0).toFixed(2)}%</p>
          </div>
          <div>
            <p className="text-text/40 text-xs mb-0.5">Худшая сделка</p>
            <p className="font-mono text-red">{(strategy.worst_trade || 0).toFixed(2)}%</p>
          </div>
        </div>
      )}
    </div>
  )
}

export default function Strategies() {
  const addToast = useContext(ToastContext)
  const { data: strategies, loading, refetch } = useApi('/strategies')

  const handleToggle = async (name, active) => {
    try {
      await apiPost('/strategy/toggle', { name, active })
      addToast(`${STRATEGY_LABELS[name] || name}: ${active ? 'включена' : 'выключена'}`, 'success')
      refetch()
    } catch (e) {
      addToast(e.message, 'error')
    }
  }

  const spot = (strategies || []).filter(s => s.market_type === 'spot')
  const futures = (strategies || []).filter(s => s.market_type === 'futures')

  return (
    <div className="p-6 space-y-6">
      <h1 className="font-sans font-bold text-xl">Стратегии</h1>

      {loading ? (
        <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
          {[...Array(7)].map((_, i) => <div key={i} className="skeleton h-32 rounded-xl" />)}
        </div>
      ) : (
        <>
          <div>
            <h2 className="text-text/50 text-xs uppercase tracking-widest mb-3">
              <span className="text-yellow">Спот</span> — {spot.filter(s => s.active).length}/{spot.length} активных
            </h2>
            <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-4">
              {spot.map(s => <StrategyCard key={s.name} strategy={s} onToggle={handleToggle} />)}
            </div>
          </div>

          <div>
            <h2 className="text-text/50 text-xs uppercase tracking-widest mb-3">
              <span className="text-accent">Фьючерсы</span> — {futures.filter(s => s.active).length}/{futures.length} активных
            </h2>
            <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-4">
              {futures.map(s => <StrategyCard key={s.name} strategy={s} onToggle={handleToggle} />)}
            </div>
          </div>
        </>
      )}
    </div>
  )
}
