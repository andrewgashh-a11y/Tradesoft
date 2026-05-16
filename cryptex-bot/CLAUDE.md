# CRYPTEX — AI Trading Bot

## Контекст проекта
Криптовалютный торговый бот с ИИ анализом рынка.
Стек: Python + FastAPI (backend), React + Vite + TailwindCSS (frontend).
БД: SQLite. ИИ: OpenRouter DeepSeek R1 free / DeepSeek V3 free.
Биржа: Bybit API (pybit). Уведомления: Telegram Bot.

## Архитектура
backend/core/data_collector.py   — Bybit OHLCV + индикаторы
backend/core/ai_analyzer.py      — OpenRouter запросы
backend/core/whale_tracker.py    — мониторинг китов
backend/core/news_monitor.py     — новости + sentiment
backend/core/strategy_engine.py  — стратегии (scan_all → сигналы)
backend/trading/risk_manager.py  — правила риска (check_all_rules)
backend/trading/paper_trader.py  — симуляция сделок
backend/trading/live_trader.py   — реальная торговля
backend/trading/backtester.py    — бэктест на истории
backend/scheduler.py             — APScheduler задачи
backend/notifier.py              — Telegram уведомления
backend/main.py                  — FastAPI + WebSocket + CORS
frontend/src/pages/              — Dashboard, Trades, Analytics,
                                   Strategies, Backtest, Settings

## Статус модулей
- [x] database/models.py
- [x] database/db.py
- [x] config.py
- [x] core/data_collector.py
- [x] core/whale_tracker.py
- [x] core/news_monitor.py
- [x] core/strategy_engine.py
- [x] core/ai_analyzer.py
- [x] trading/risk_manager.py
- [x] trading/paper_trader.py
- [x] trading/live_trader.py
- [x] trading/backtester.py
- [x] scheduler.py
- [x] notifier.py
- [x] main.py (FastAPI + WebSocket)
- [x] frontend/Dashboard.jsx
- [x] frontend/Trades.jsx
- [x] frontend/Analytics.jsx
- [x] frontend/Strategies.jsx
- [x] frontend/Backtest.jsx
- [x] frontend/Settings.jsx
- [x] .env.example
- [x] requirements.txt
- [x] README.md

## Текущий статус
Все модули созданы. Проект готов к запуску.

## Ключевые правила (не менять без команды)
- ИИ запускается ТОЛЬКО если strategy_engine вернул хотя бы 1 сигнал
- risk_manager.check_all_rules() обязателен перед каждой сделкой
- Paper mode: win_rate>=55%, PF>=1.4, сделок>=50, дней>=30, drawdown<=20%
- Фьючерсы: риск макс 1% депозита, плечо макс x5, макс 3 позиции
- Спот: макс 15% депозита на монету, макс 7 позиций
- Все комментарии в коде на русском языке

## Как продолжать в новой сессии
Прочитай этот файл, посмотри статус модулей,
найди первый незавершённый — и пиши его.
Не переписывай уже готовые модули.
