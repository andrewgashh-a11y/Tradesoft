import React from 'react'

export default function WhaleAlert({ event }) {
  return (
    <div className="flex items-center justify-between py-2 border-b border-border/40 last:border-0">
      <div>
        <span className="text-sm font-medium">{event.symbol?.replace('USDT', '')}</span>
        <span className={`ml-2 text-xs ${event.direction === 'buy' ? 'text-green' : 'text-red'}`}>
          {event.direction === 'buy' ? '▲' : '▼'} {event.direction}
        </span>
      </div>
      <div className="text-right">
        <span className="font-mono text-sm">${(event.amount_usd / 1e6).toFixed(1)}M</span>
        <span className="text-text/40 text-xs block">Impact: {event.impact_score}/10</span>
      </div>
    </div>
  )
}
