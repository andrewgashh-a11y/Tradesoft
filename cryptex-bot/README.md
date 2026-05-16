# CRYPTEX — AI Trading Bot

Криптовалютный торговый бот с ИИ анализом рынка на базе DeepSeek R1.

## Стек

| Слой | Технология |
|------|-----------|
| Backend | Python 3.11, FastAPI, APScheduler, SQLAlchemy |
| Frontend | React + Vite, TailwindCSS, Recharts, Lucide |
| БД | SQLite (локально) |
| ИИ | OpenRouter DeepSeek R1 free |
| Биржа | Bybit API (pybit) |
| Уведомления | Telegram Bot |

## Установка

```bash
# 1. Клонируй репозиторий
git clone ...
cd cryptex-bot

# 2. Backend
cd backend
pip install -r requirements.txt
cp .env.example .env
# Заполни .env своими ключами

# 3. Frontend
cd ../frontend
npm install
```

## Запуск

```bash
# Backend (порт 8000)
cd backend
uvicorn main:app --reload --port 8000

# Frontend (порт 5173)
cd frontend
npm run dev
# Открыть: http://localhost:5173
```

## Настройка (.env)

| Ключ | Описание |
|------|---------|
| `BYBIT_API_KEY` | Ключ Bybit API |
| `BYBIT_API_SECRET` | Секрет Bybit API |
| `BYBIT_TESTNET` | `true` для тестнета (рекомендуется) |
| `OPENROUTER_API_KEY` | Ключ OpenRouter (DeepSeek R1 бесплатно) |
| `WHALE_ALERT_API_KEY` | Whale Alert API |
| `CRYPTOPANIC_API_KEY` | CryptoPanic API |
| `TELEGRAM_BOT_TOKEN` | Токен Telegram бота |
| `TELEGRAM_CHAT_ID` | ID чата для уведомлений |
| `PAPER_BALANCE` | Начальный баланс paper mode (default: 200) |
| `MAX_LEVERAGE` | Максимальное плечо (default: 5) |
| `RISK_PER_TRADE_PERCENT` | Риск на сделку % (default: 1) |
| `DAILY_STOP_PERCENT` | Дневной стоп % (default: 3) |

## Стратегии

### Спот
- **DCA Accumulation** — накопление на RSI < 35 вблизи EMA200
- **Breakout Volume** — пробой сопротивления на 4H с объёмом > 2x
- **Whale Accumulation** — следование за покупками китов > $1M

### Фьючерсы
- **EMA Crossover** — пересечение EMA20/EMA50 на 4H + MACD
- **Liquidation Hunt** — вход перед кластером ликвидаций
- **Funding Arbitrage** — торговля против экстремального финдинга
- **Scalping Volume** — скальпинг на всплеске объёма (3x)

## Важно

> **Первые 30+ дней только Paper Mode!**
> В Live только когда бот сам уведомит о готовности в Telegram.
> Плечо никогда выше x5.

### Критерии перехода в Live
- Win Rate ≥ 55%
- Profit Factor ≥ 1.4
- Количество сделок ≥ 50
- Дней работы ≥ 30
- Максимальная просадка ≤ 20%

## Архитектура

```
backend/
├── main.py              FastAPI + WebSocket + CORS
├── config.py            Настройки из .env
├── scheduler.py         APScheduler задачи
├── notifier.py          Telegram уведомления
├── database/
│   ├── models.py        SQLAlchemy модели
│   └── db.py            Подключение к SQLite
├── core/
│   ├── data_collector.py    Bybit + индикаторы
│   ├── ai_analyzer.py       OpenRouter запросы
│   ├── whale_tracker.py     Мониторинг китов
│   ├── news_monitor.py      Новости + sentiment
│   └── strategy_engine.py   Стратегии
└── trading/
    ├── paper_trader.py  Симуляция сделок
    ├── live_trader.py   Реальная торговля
    ├── risk_manager.py  Риск-менеджмент
    └── backtester.py    Бэктест
```
