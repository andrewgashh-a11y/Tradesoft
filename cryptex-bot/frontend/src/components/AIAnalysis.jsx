import React from 'react'
import { Brain } from 'lucide-react'

export default function AIAnalysis({ analysis }) {
  if (!analysis) return null
  return (
    <div className="bg-surface2 border border-border rounded-lg p-4">
      <div className="flex items-center gap-2 mb-2">
        <Brain size={16} className="text-accent" />
        <span className="text-sm font-medium">{analysis.symbol}</span>
        <span className={`text-xs px-2 py-0.5 rounded font-mono ${
          analysis.decision === 'long' ? 'bg-green/10 text-green' :
          analysis.decision === 'short' ? 'bg-red/10 text-red' : 'bg-surface text-text/40'
        }`}>
          {analysis.decision?.toUpperCase()} {analysis.confidence?.toFixed(0)}%
        </span>
      </div>
      <p className="text-text/60 text-xs leading-relaxed">{analysis.reasoning}</p>
    </div>
  )
}
