import React, { useState, useEffect } from 'react'
import { Routes, Route } from 'react-router-dom'
import Sidebar from './components/Sidebar'
import Dashboard from './pages/Dashboard'
import Trades from './pages/Trades'
import Analytics from './pages/Analytics'
import Strategies from './pages/Strategies'
import Backtest from './pages/Backtest'
import Settings from './pages/Settings'

export const ToastContext = React.createContext(null)

export default function App() {
  const [toasts, setToasts] = useState([])
  const [sidebarOpen, setSidebarOpen] = useState(true)

  const addToast = (message, type = 'info') => {
    const id = Date.now()
    setToasts(prev => [...prev, { id, message, type }])
    setTimeout(() => setToasts(prev => prev.filter(t => t.id !== id)), 4000)
  }

  return (
    <ToastContext.Provider value={addToast}>
      <div className="flex h-screen overflow-hidden bg-bg">
        <Sidebar open={sidebarOpen} onToggle={() => setSidebarOpen(o => !o)} />
        <main className="flex-1 overflow-y-auto">
          <Routes>
            <Route path="/" element={<Dashboard />} />
            <Route path="/trades" element={<Trades />} />
            <Route path="/analytics" element={<Analytics />} />
            <Route path="/strategies" element={<Strategies />} />
            <Route path="/backtest" element={<Backtest />} />
            <Route path="/settings" element={<Settings />} />
          </Routes>
        </main>

        {/* Toast уведомления */}
        <div className="toast flex flex-col gap-2">
          {toasts.map(t => (
            <div
              key={t.id}
              className={`px-4 py-3 rounded-lg text-sm font-mono shadow-lg transition-all ${
                t.type === 'success' ? 'bg-green text-bg' :
                t.type === 'error' ? 'bg-red text-white' :
                'bg-surface2 border border-border text-text'
              }`}
            >
              {t.message}
            </div>
          ))}
        </div>
      </div>
    </ToastContext.Provider>
  )
}
