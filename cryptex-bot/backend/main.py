"""FastAPI — главное приложение, WebSocket, CORS"""
import asyncio
import json
import logging
import uuid
from datetime import datetime, timedelta
from typing import Optional, List

from fastapi import FastAPI, WebSocket, WebSocketDisconnect, BackgroundTasks, Depends, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import select, func
from sqlalchemy.ext.asyncio import AsyncSession

from config import settings
from database.db import init_db, get_db
from database.models import Trade, DailyStat, StrategyStat, WhaleEvent, NewsEvent, AIAnalysisLog
from scheduler import setup_scheduler, scheduler
from core.data_collector import get_cached_market_data, collect_market_data
from core.whale_tracker import get_cached_whale_events, update_whale_cache
from core.news_monitor import get_recent_news
from core.strategy_engine import get_strategy_states, toggle_strategy
from trading.paper_trader import get_balance, set_balance
from trading import backtester

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

app = FastAPI(title="CRYPTEX API", version="1.0.0")

# CORS для фронтенда
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173", "http://127.0.0.1:5173"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Подключённые WebSocket клиенты
_ws_clients: list[WebSocket] = []


@app.on_event("startup")
async def startup():
    """Инициализация при запуске"""
    await init_db()
    setup_scheduler()
    scheduler.start()
    # Начальный сбор данных
    asyncio.create_task(collect_market_data())
    asyncio.create_task(update_whale_cache())
    logger.info("CRYPTEX запущен")


@app.on_event("shutdown")
async def shutdown():
    scheduler.shutdown()


async def broadcast_ws(data: dict):
    """Отправить данные всем WebSocket клиентам"""
    if not _ws_clients:
        return
    message = json.dumps(data)
    dead = []
    for ws in _ws_clients:
        try:
            await ws.send_text(message)
        except Exception:
            dead.append(ws)
    for ws in dead:
        _ws_clients.remove(ws)


# ─── WEBSOCKET ──────────────────────────────────────────────────────

@app.websocket("/ws")
async def websocket_endpoint(ws: WebSocket):
    await ws.accept()
    _ws_clients.append(ws)
    try:
        while True:
            # Отправляем обновление цен каждые 5 секунд
            market_data = get_cached_market_data()
            prices = {
                symbol: data.get("ticker", {}).get("price")
                for symbol, data in market_data.items()
                if symbol != "fear_greed"
            }
            await ws.send_text(json.dumps({"type": "prices", "data": prices}))
            await asyncio.sleep(5)
    except WebSocketDisconnect:
        _ws_clients.remove(ws)


# ─── DASHBOARD ─────────────────────────────────────────────────────

@app.get("/api/dashboard")
async def dashboard(db: AsyncSession = Depends(get_db)):
    """Метрики дашборда"""
    # Последние 5 сделок
    trades_result = await db.execute(
        select(Trade).order_by(Trade.open_time.desc()).limit(5)
    )
    recent_trades = trades_result.scalars().all()

    # Баланс и общий PnL
    balance = get_balance()
    pnl_result = await db.execute(
        select(func.sum(Trade.pnl_usdt)).where(Trade.status == "closed", Trade.mode == settings.TRADING_MODE)
    )
    total_pnl = pnl_result.scalar() or 0

    # Открытые позиции
    open_result = await db.execute(
        select(func.count(Trade.id)).where(Trade.status == "open", Trade.mode == settings.TRADING_MODE)
    )
    open_count = open_result.scalar() or 0

    # Win Rate
    all_closed = await db.execute(
        select(Trade).where(Trade.status == "closed", Trade.mode == settings.TRADING_MODE)
    )
    closed = all_closed.scalars().all()
    total = len(closed)
    wins = sum(1 for t in closed if (t.pnl_usdt or 0) > 0)
    win_rate = wins / total * 100 if total else 0

    # Profit Factor
    gains = sum(t.pnl_usdt or 0 for t in closed if (t.pnl_usdt or 0) > 0)
    losses = abs(sum(t.pnl_usdt or 0 for t in closed if (t.pnl_usdt or 0) < 0))
    pf = round(gains / losses, 2) if losses > 0 else 0

    # Дневной PnL
    today = datetime.utcnow().date()
    daily_result = await db.execute(
        select(func.sum(Trade.pnl_usdt)).where(
            Trade.status == "closed",
            Trade.mode == settings.TRADING_MODE,
            Trade.close_time >= datetime.combine(today, datetime.min.time()),
        )
    )
    daily_pnl = daily_result.scalar() or 0

    # AI лог
    ai_result = await db.execute(
        select(AIAnalysisLog).order_by(AIAnalysisLog.timestamp.desc()).limit(3)
    )
    ai_logs = ai_result.scalars().all()

    return {
        "balance": round(balance, 2),
        "total_pnl": round(total_pnl, 2),
        "win_rate": round(win_rate, 2),
        "open_positions": open_count,
        "daily_pnl": round(daily_pnl, 2),
        "profit_factor": pf,
        "mode": settings.TRADING_MODE,
        "recent_trades": [_trade_to_dict(t) for t in recent_trades],
        "ai_analysis": [_ai_log_to_dict(a) for a in ai_logs],
        "whale_alerts": get_cached_whale_events()[-3:],
        "news": get_recent_news(5),
        "fear_greed": get_cached_market_data().get("fear_greed", {}),
    }


# ─── TRADES ────────────────────────────────────────────────────────

@app.get("/api/trades")
async def get_trades(
    mode: Optional[str] = None,
    status: Optional[str] = None,
    symbol: Optional[str] = None,
    market_type: Optional[str] = None,
    from_date: Optional[str] = None,
    to_date: Optional[str] = None,
    db: AsyncSession = Depends(get_db),
):
    query = select(Trade).order_by(Trade.open_time.desc())
    if mode:
        query = query.where(Trade.mode == mode)
    if status:
        query = query.where(Trade.status == status)
    if symbol:
        query = query.where(Trade.symbol == symbol)
    if market_type:
        query = query.where(Trade.market_type == market_type)
    if from_date:
        query = query.where(Trade.open_time >= datetime.fromisoformat(from_date))
    if to_date:
        query = query.where(Trade.open_time <= datetime.fromisoformat(to_date))

    result = await db.execute(query.limit(200))
    trades = result.scalars().all()
    return [_trade_to_dict(t) for t in trades]


@app.get("/api/trade/{trade_id}")
async def get_trade(trade_id: int, db: AsyncSession = Depends(get_db)):
    result = await db.execute(select(Trade).where(Trade.id == trade_id))
    trade = result.scalar_one_or_none()
    if not trade:
        raise HTTPException(404, "Сделка не найдена")
    return _trade_to_dict(trade)


# ─── ANALYTICS ─────────────────────────────────────────────────────

@app.get("/api/analytics")
async def analytics(db: AsyncSession = Depends(get_db)):
    """Аналитика и статистика"""
    # PnL по дням (последние 30 дней)
    result = await db.execute(
        select(DailyStat).where(DailyStat.mode == settings.TRADING_MODE)
        .order_by(DailyStat.date.desc()).limit(30)
    )
    daily_stats = result.scalars().all()

    # Статистика по парам
    pairs_result = await db.execute(
        select(Trade.symbol, func.sum(Trade.pnl_usdt).label("total_pnl"),
               func.count(Trade.id).label("count"))
        .where(Trade.status == "closed", Trade.mode == settings.TRADING_MODE)
        .group_by(Trade.symbol)
    )
    pairs_stats = [{"symbol": r[0], "pnl": round(r[1] or 0, 2), "count": r[2]} for r in pairs_result]

    # Тепловая карта по часам
    hourly_result = await db.execute(
        select(
            func.strftime("%H", Trade.close_time).label("hour"),
            func.avg(Trade.pnl_percent).label("avg_pnl"),
        )
        .where(Trade.status == "closed", Trade.mode == settings.TRADING_MODE)
        .group_by(func.strftime("%H", Trade.close_time))
    )
    hourly = {r[0]: round(r[1], 2) for r in hourly_result}

    # Стратегии по PF
    strat_result = await db.execute(select(StrategyStat))
    strats = strat_result.scalars().all()

    # Общие метрики
    all_trades_result = await db.execute(
        select(Trade).where(Trade.status == "closed", Trade.mode == settings.TRADING_MODE)
    )
    all_trades = all_trades_result.scalars().all()
    total = len(all_trades)
    wins = sum(1 for t in all_trades if (t.pnl_usdt or 0) > 0)
    gains = sum(t.pnl_usdt or 0 for t in all_trades if (t.pnl_usdt or 0) > 0)
    losses = abs(sum(t.pnl_usdt or 0 for t in all_trades if (t.pnl_usdt or 0) < 0))
    rr_list = [
        abs(t.take_profit - t.entry_price) / abs(t.entry_price - t.stop_loss)
        for t in all_trades
        if (t.take_profit and t.entry_price and t.stop_loss
            and t.entry_price != t.stop_loss
            and abs(t.entry_price - t.stop_loss) > 0)
    ]

    return {
        "win_rate": round(wins / total * 100, 2) if total else 0,
        "profit_factor": round(gains / losses, 2) if losses else 0,
        "avg_rr": round(sum(rr_list) / len(rr_list), 2) if rr_list else 0,
        "max_drawdown": round(min((t.max_drawdown or 0) for t in all_trades), 2) if all_trades else 0,
        "daily_stats": [
            {"date": s.date, "pnl": s.pnl_usdt, "balance": s.balance, "trades": s.total_trades}
            for s in reversed(daily_stats)
        ],
        "pairs_stats": pairs_stats,
        "hourly_heatmap": hourly,
        "strategies": [_strat_to_dict(s) for s in strats],
    }


# ─── STRATEGIES ────────────────────────────────────────────────────

@app.get("/api/strategies")
async def get_strategies(db: AsyncSession = Depends(get_db)):
    states = get_strategy_states()
    result = await db.execute(select(StrategyStat))
    stats = {s.strategy_name: s for s in result.scalars().all()}

    strategies = []
    for name, active in states.items():
        stat = stats.get(name)
        strategies.append({
            "name": name,
            "active": active,
            "total_trades": stat.total_trades if stat else 0,
            "win_rate": stat.win_rate if stat else 0,
            "profit_factor": stat.profit_factor if stat else 0,
            "best_trade": stat.best_trade if stat else 0,
            "worst_trade": stat.worst_trade if stat else 0,
            "market_type": stat.market_type if stat else "futures",
        })
    return strategies


@app.post("/api/strategy/toggle")
async def toggle_strategy_endpoint(body: dict):
    name = body.get("name")
    active = body.get("active", True)
    if not name:
        raise HTTPException(400, "name обязателен")
    toggle_strategy(name, active)
    return {"status": "ok", "name": name, "active": active}


# ─── BACKTEST ──────────────────────────────────────────────────────

@app.get("/api/backtest")
async def get_backtest_results():
    return backtester.get_all_results()


@app.post("/api/backtest/run")
async def run_backtest(body: dict, background_tasks: BackgroundTasks):
    symbol = body.get("symbol", "BTCUSDT")
    days = body.get("days", 30)
    strategies = body.get("strategies", [])
    task_id = str(uuid.uuid4())
    background_tasks.add_task(backtester.run_backtest, task_id, symbol, days, strategies)
    return {"task_id": task_id, "status": "started"}


@app.get("/api/backtest/{task_id}")
async def get_backtest_task(task_id: str):
    result = backtester.get_task_status(task_id)
    if result is None:
        raise HTTPException(404, "Задача не найдена")
    return result


# ─── WHALE / NEWS / AI ─────────────────────────────────────────────

@app.get("/api/whale-events")
async def get_whale_events():
    return get_cached_whale_events()


@app.get("/api/news")
async def get_news():
    return get_recent_news(50)


@app.get("/api/ai-log")
async def get_ai_log(db: AsyncSession = Depends(get_db)):
    result = await db.execute(
        select(AIAnalysisLog).order_by(AIAnalysisLog.timestamp.desc()).limit(50)
    )
    return [_ai_log_to_dict(a) for a in result.scalars().all()]


@app.get("/api/market-data")
async def get_market_data():
    data = get_cached_market_data()
    return {
        symbol: {
            "price": v.get("ticker", {}).get("price"),
            "funding_rate": v.get("ticker", {}).get("funding_rate"),
            "oi": v.get("ticker", {}).get("oi"),
        }
        for symbol, v in data.items()
        if symbol != "fear_greed"
    }


# ─── SETTINGS ──────────────────────────────────────────────────────

@app.get("/api/settings")
async def get_settings():
    return {
        "paper_balance": settings.PAPER_BALANCE,
        "max_leverage": settings.MAX_LEVERAGE,
        "risk_per_trade": settings.RISK_PER_TRADE_PERCENT,
        "daily_stop": settings.DAILY_STOP_PERCENT,
        "trading_pairs": settings.TRADING_PAIRS,
        "mode": settings.TRADING_MODE,
        "bybit_testnet": settings.BYBIT_TESTNET,
        "has_bybit_key": bool(settings.BYBIT_API_KEY),
        "has_openrouter_key": bool(settings.OPENROUTER_API_KEY),
        "has_telegram": bool(settings.TELEGRAM_BOT_TOKEN),
        "has_whale_key": bool(settings.WHALE_ALERT_API_KEY),
        "has_cryptopanic_key": bool(settings.CRYPTOPANIC_API_KEY),
    }


@app.post("/api/settings")
async def update_settings(body: dict):
    """Обновление настроек (обновляет в памяти)"""
    if "paper_balance" in body:
        settings.PAPER_BALANCE = float(body["paper_balance"])
        set_balance(settings.PAPER_BALANCE)
    if "max_leverage" in body:
        settings.MAX_LEVERAGE = int(body["max_leverage"])
    if "risk_per_trade" in body:
        settings.RISK_PER_TRADE_PERCENT = float(body["risk_per_trade"])
    if "daily_stop" in body:
        settings.DAILY_STOP_PERCENT = float(body["daily_stop"])
    if "trading_pairs" in body:
        settings.TRADING_PAIRS = body["trading_pairs"]
    return {"status": "ok"}


@app.post("/api/mode")
async def set_mode(body: dict):
    """Переключение режима торговли"""
    mode = body.get("mode")
    if mode not in ("paper", "live", "paused"):
        raise HTTPException(400, "Режим должен быть: paper / live / paused")

    if mode == "live":
        from trading.live_trader import _check_paper_criteria
        ready, reason = await _check_paper_criteria()
        if not ready:
            raise HTTPException(400, f"Переход в live заблокирован: {reason}")

    settings.TRADING_MODE = mode
    logger.info(f"Режим переключён на: {mode}")
    return {"status": "ok", "mode": mode}


# ─── ВСПОМОГАТЕЛЬНЫЕ ФУНКЦИИ ────────────────────────────────────────

def _trade_to_dict(t: Trade) -> dict:
    return {
        "id": t.id,
        "symbol": t.symbol,
        "direction": t.direction,
        "market_type": t.market_type,
        "leverage": t.leverage,
        "entry_price": t.entry_price,
        "exit_price": t.exit_price,
        "stop_loss": t.stop_loss,
        "take_profit": t.take_profit,
        "size_usdt": t.size_usdt,
        "pnl_usdt": t.pnl_usdt,
        "pnl_percent": t.pnl_percent,
        "strategy_name": t.strategy_name,
        "ai_confidence": t.ai_confidence,
        "ai_reasoning": t.ai_reasoning,
        "whale_signal": t.whale_signal,
        "news_sentiment": t.news_sentiment,
        "status": t.status,
        "open_time": t.open_time.isoformat() if t.open_time else None,
        "close_time": t.close_time.isoformat() if t.close_time else None,
        "close_reason": t.close_reason,
        "max_drawdown": t.max_drawdown,
        "max_profit": t.max_profit,
        "mode": t.mode,
    }


def _strat_to_dict(s: StrategyStat) -> dict:
    return {
        "name": s.strategy_name,
        "total_trades": s.total_trades,
        "win_rate": s.win_rate,
        "profit_factor": s.profit_factor,
        "avg_profit": s.avg_profit,
        "avg_loss": s.avg_loss,
        "best_trade": s.best_trade,
        "worst_trade": s.worst_trade,
        "market_type": s.market_type,
        "active": s.is_active,
    }


def _ai_log_to_dict(a: AIAnalysisLog) -> dict:
    return {
        "id": a.id,
        "timestamp": a.timestamp.isoformat() if a.timestamp else None,
        "symbol": a.symbol,
        "decision": a.decision,
        "confidence": a.confidence,
        "reasoning": a.reasoning,
    }
