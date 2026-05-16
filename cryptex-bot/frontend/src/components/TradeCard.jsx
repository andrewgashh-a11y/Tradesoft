import React from 'react'

export default function TradeCard({ trade }) {
  const pnl = trade.pnl_usdt || 0
  return (
    <div className="bg-surface2 border border-border rounded-lg p-4">
      <div className="flex items-center justify-between mb-2">
        <span className="font-medium">{trade.symbol.replace('USDT', '/USDT')}</span>
        <span className={`text-xs px-2 py-0.5 rounded font-mono ${trade.direction === 'long' ? 'bg-green/10 text-green' : 'bg-red/10 text-red'}`}>
          {trade.direction === 'long' ? 'ЛОНГ' : 'ШОРТ'}
        </span>
      </div>
      <div className="flex justify-between text-sm">
        <span className="text-text/50">PnL</span>
        <span className={`font-mono font-bold ${pnl >= 0 ? 'text-green' : 'text-red'}`}>
          {pnl >= 0 ? '+' : ''}{pnl.toFixed(2)}$
        </span>
      </div>
    </div>
  )
}
