import React from 'react'
import { NavLink } from 'react-router-dom'
import { LayoutDashboard, ListOrders, BarChart3, Zap, FlaskConical, Settings, ChevronLeft, ChevronRight } from 'lucide-react'

const NAV = [
  { to: '/', icon: LayoutDashboard, label: 'Dashboard' },
  { to: '/trades', icon: ListOrders, label: 'Сделки' },
  { to: '/analytics', icon: BarChart3, label: 'Аналитика' },
  { to: '/strategies', icon: Zap, label: 'Стратегии' },
  { to: '/backtest', icon: FlaskConical, label: 'Бэктест' },
  { to: '/settings', icon: Settings, label: 'Настройки' },
]

export default function Sidebar({ open, onToggle }) {
  return (
    <aside
      className={`flex flex-col bg-surface border-r border-border transition-all duration-300 ${open ? 'w-56' : 'w-16'}`}
    >
      {/* Логотип */}
      <div className="flex items-center gap-3 px-4 py-5 border-b border-border">
        <span className="text-accent font-sans font-black text-xl tracking-widest">C</span>
        {open && <span className="text-text font-sans font-bold text-lg tracking-widest">CRYPTEX</span>}
      </div>

      {/* Навигация */}
      <nav className="flex-1 py-4 flex flex-col gap-1 px-2">
        {NAV.map(({ to, icon: Icon, label }) => (
          <NavLink
            key={to}
            to={to}
            end={to === '/'}
            className={({ isActive }) =>
              `flex items-center gap-3 px-3 py-2.5 rounded-lg transition-colors text-sm font-medium ${
                isActive
                  ? 'bg-accent/10 text-accent border border-accent/20'
                  : 'text-text/60 hover:text-text hover:bg-surface2'
              }`
            }
          >
            <Icon size={18} className="flex-shrink-0" />
            {open && <span>{label}</span>}
          </NavLink>
        ))}
      </nav>

      {/* Кнопка сворачивания */}
      <button
        onClick={onToggle}
        className="flex items-center justify-center py-3 border-t border-border text-text/40 hover:text-accent transition-colors"
      >
        {open ? <ChevronLeft size={18} /> : <ChevronRight size={18} />}
      </button>
    </aside>
  )
}
