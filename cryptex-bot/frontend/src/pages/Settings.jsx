import React, { useState, useContext } from 'react'
import { Eye, EyeOff, Check, AlertTriangle } from 'lucide-react'
import { useApi, apiPost } from '../hooks/useApi'
import { ToastContext } from '../App'

function ApiKeyField({ label, value, hasKey, onSave }) {
  const [show, setShow] = useState(false)
  const [val, setVal] = useState('')

  return (
    <div className="space-y-1">
      <label className="text-text/50 text-xs uppercase tracking-widest">{label}</label>
      <div className="flex gap-2">
        <div className="relative flex-1">
          <input
            type={show ? 'text' : 'password'}
            value={val}
            onChange={e => setVal(e.target.value)}
            placeholder={hasKey ? '••••••••••••••••' : 'Введите ключ...'}
            className="w-full bg-surface2 border border-border rounded-lg px-3 py-2 text-sm text-text focus:outline-none focus:border-accent/40 pr-10 font-mono"
          />
          <button
            onClick={() => setShow(s => !s)}
            className="absolute right-3 top-1/2 -translate-y-1/2 text-text/40 hover:text-text"
          >
            {show ? <EyeOff size={15} /> : <Eye size={15} />}
          </button>
        </div>
        <div className="flex items-center">
          {hasKey ? (
            <span className="text-green text-xs flex items-center gap-1"><Check size={14} /> Задан</span>
          ) : (
            <span className="text-text/30 text-xs">Не задан</span>
          )}
        </div>
      </div>
    </div>
  )
}

function SettingField({ label, value, type = 'number', onChange }) {
  return (
    <div className="space-y-1">
      <label className="text-text/50 text-xs uppercase tracking-widest">{label}</label>
      <input
        type={type}
        value={value}
        onChange={e => onChange(type === 'number' ? +e.target.value : e.target.value)}
        className="w-full bg-surface2 border border-border rounded-lg px-3 py-2 text-sm text-text focus:outline-none focus:border-accent/40 font-mono"
      />
    </div>
  )
}

export default function Settings() {
  const addToast = useContext(ToastContext)
  const { data: settings, loading, refetch } = useApi('/settings')
  const [form, setForm] = useState({})
  const [showLiveModal, setShowLiveModal] = useState(false)
  const [saving, setSaving] = useState(false)

  const s = { ...settings, ...form }

  const update = (key, val) => setForm(f => ({ ...f, [key]: val }))

  const handleSave = async () => {
    setSaving(true)
    try {
      await apiPost('/settings', form)
      addToast('Настройки сохранены', 'success')
      setForm({})
      refetch()
    } catch (e) {
      addToast(e.message, 'error')
    } finally {
      setSaving(false)
    }
  }

  const handleModeSwitch = async (mode) => {
    try {
      await apiPost('/mode', { mode })
      addToast(`Режим переключён: ${mode}`, 'success')
      setShowLiveModal(false)
      refetch()
    } catch (e) {
      addToast(e.message, 'error')
    }
  }

  if (loading) return <div className="p-6"><div className="skeleton h-96 rounded-xl" /></div>

  return (
    <div className="p-6 space-y-6 max-w-2xl">
      <h1 className="font-sans font-bold text-xl">Настройки</h1>

      {/* Секция 1: API ключи */}
      <section className="bg-surface border border-border rounded-xl p-5 space-y-4">
        <h2 className="font-sans font-bold text-sm uppercase tracking-widest text-text/50">API Ключи</h2>
        <p className="text-text/40 text-xs">Ключи хранятся в файле .env и не передаются никуда. Для изменения отредактируйте файл .env и перезапустите сервер.</p>

        <div className="space-y-3">
          <ApiKeyField label="Bybit API Key" hasKey={s.has_bybit_key} />
          <ApiKeyField label="OpenRouter API Key" hasKey={s.has_openrouter_key} />
          <ApiKeyField label="Telegram Bot Token" hasKey={s.has_telegram} />
          <ApiKeyField label="Whale Alert API Key" hasKey={s.has_whale_key} />
          <ApiKeyField label="CryptoPanic API Key" hasKey={s.has_cryptopanic_key} />
        </div>

        <div className="flex items-center gap-2 mt-2">
          <span className="text-text/40 text-xs">Bybit Testnet:</span>
          <span className={`text-xs font-mono px-2 py-0.5 rounded ${s.bybit_testnet ? 'bg-yellow/10 text-yellow' : 'bg-green/10 text-green'}`}>
            {s.bybit_testnet ? 'Включён' : 'Выключен'}
          </span>
        </div>
      </section>

      {/* Секция 2: Торговые параметры */}
      <section className="bg-surface border border-border rounded-xl p-5 space-y-4">
        <h2 className="font-sans font-bold text-sm uppercase tracking-widest text-text/50">Параметры торговли</h2>

        <div className="grid grid-cols-2 gap-4">
          <SettingField
            label="Баланс Paper ($)"
            value={s.paper_balance || 200}
            onChange={v => update('paper_balance', v)}
          />
          <SettingField
            label="Макс. плечо"
            value={s.max_leverage || 5}
            onChange={v => update('max_leverage', v)}
          />
          <SettingField
            label="Риск на сделку (%)"
            value={s.risk_per_trade || 1}
            onChange={v => update('risk_per_trade', v)}
          />
          <SettingField
            label="Дневной стоп (%)"
            value={s.daily_stop || 3}
            onChange={v => update('daily_stop', v)}
          />
        </div>

        <div>
          <p className="text-text/50 text-xs uppercase tracking-widest mb-2">Торгуемые пары</p>
          <div className="flex flex-wrap gap-2">
            {['BTCUSDT', 'ETHUSDT', 'SOLUSDT', 'BNBUSDT'].map(pair => {
              const active = (s.trading_pairs || []).includes(pair)
              return (
                <button
                  key={pair}
                  onClick={() => {
                    const current = s.trading_pairs || []
                    update('trading_pairs', active ? current.filter(p => p !== pair) : [...current, pair])
                  }}
                  className={`px-3 py-1.5 text-xs rounded-lg border transition-colors font-mono ${
                    active ? 'bg-accent/10 border-accent/30 text-accent' : 'bg-surface2 border-border text-text/40'
                  }`}
                >
                  {pair.replace('USDT', '/USDT')}
                </button>
              )
            })}
          </div>
        </div>

        <button
          onClick={handleSave}
          disabled={saving || Object.keys(form).length === 0}
          className="w-full py-2.5 bg-accent text-bg font-bold rounded-lg hover:bg-accent/80 transition-colors disabled:opacity-40"
        >
          {saving ? 'Сохранение...' : 'Сохранить настройки'}
        </button>
      </section>

      {/* Секция 3: Переключение режима */}
      <section className="bg-surface border border-border rounded-xl p-5 space-y-4">
        <h2 className="font-sans font-bold text-sm uppercase tracking-widest text-text/50">Режим торговли</h2>

        <div className="flex items-center gap-3">
          <span className={`px-4 py-2 rounded-lg font-mono font-bold text-sm border ${
            s.mode === 'paper' ? 'border-yellow bg-yellow/10 text-yellow' :
            s.mode === 'live' ? 'border-green bg-green/10 text-green' :
            'border-border bg-surface2 text-text/40'
          }`}>
            {(s.mode || 'paper').toUpperCase()}
          </span>

          <div className="flex gap-2">
            {s.mode !== 'paper' && (
              <button
                onClick={() => handleModeSwitch('paper')}
                className="px-3 py-2 text-xs border border-yellow/40 text-yellow rounded-lg hover:bg-yellow/10 transition-colors"
              >
                → Paper
              </button>
            )}
            {s.mode !== 'live' && (
              <button
                onClick={() => setShowLiveModal(true)}
                className="px-3 py-2 text-xs border border-green/40 text-green rounded-lg hover:bg-green/10 transition-colors"
              >
                → Live
              </button>
            )}
            {s.mode !== 'paused' && (
              <button
                onClick={() => handleModeSwitch('paused')}
                className="px-3 py-2 text-xs border border-border text-text/40 rounded-lg hover:border-text/40 transition-colors"
              >
                Пауза
              </button>
            )}
          </div>
        </div>

        <div className="flex items-start gap-2 bg-yellow/5 border border-yellow/20 rounded-lg p-3">
          <AlertTriangle size={16} className="text-yellow mt-0.5 flex-shrink-0" />
          <p className="text-text/60 text-xs leading-relaxed">
            Переход в Live разрешён только после выполнения критериев Paper Mode:
            WR ≥ 55%, PF ≥ 1.4, ≥ 50 сделок, ≥ 30 дней, просадка ≤ 20%.
            Бот уведомит в Telegram когда будет готов.
          </p>
        </div>
      </section>

      {/* Модальное окно подтверждения Live */}
      {showLiveModal && (
        <div className="fixed inset-0 bg-black/70 flex items-center justify-center z-50">
          <div className="bg-surface border border-red/40 rounded-xl p-6 max-w-sm w-full mx-4">
            <h3 className="font-bold text-lg mb-3 text-red">⚠️ Переход в Live Mode</h3>
            <p className="text-text/70 text-sm mb-5">
              Вы переключаете бота в режим реальной торговли.
              Все сделки будут совершаться на реальные деньги через Bybit API.
              Убедитесь, что баланс настроен корректно.
            </p>
            <div className="flex gap-3">
              <button
                onClick={() => setShowLiveModal(false)}
                className="flex-1 py-2 border border-border rounded-lg text-sm hover:border-text/40 transition-colors"
              >
                Отмена
              </button>
              <button
                onClick={() => handleModeSwitch('live')}
                className="flex-1 py-2 bg-red text-white font-bold rounded-lg text-sm hover:bg-red/80 transition-colors"
              >
                Подтвердить
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  )
}
