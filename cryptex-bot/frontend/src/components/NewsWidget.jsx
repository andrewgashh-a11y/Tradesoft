import React from 'react'

export default function NewsWidget({ news }) {
  return (
    <div className="py-2 border-b border-border/40 last:border-0">
      <div className="flex items-center gap-2 mb-0.5">
        <span className={`text-xs px-1.5 py-0.5 rounded font-mono ${
          news.sentiment === 'bullish' ? 'bg-green/10 text-green' :
          news.sentiment === 'bearish' ? 'bg-red/10 text-red' : 'bg-surface2 text-text/40'
        }`}>
          {news.sentiment}
        </span>
        <span className="text-text/40 text-xs">{news.impact_score}/10</span>
      </div>
      <p className="text-sm text-text/80 leading-tight">{news.title}</p>
    </div>
  )
}
