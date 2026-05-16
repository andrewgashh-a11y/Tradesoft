"""APScheduler — планировщик задач бота"""
import asyncio
import logging
from datetime import datetime
from apscheduler.schedulers.asyncio import AsyncIOScheduler
from apscheduler.triggers.cron import CronTrigger
from config import settings
import notifier

logger = logging.getLogger(__name__)

# Трекинг уже отправленных уведомлений: title → timestamp
_notified_news: dict = {}
_notified_whales: set = set()

scheduler = AsyncIOScheduler(timezone="UTC")


async def task_update_prices():
    """Каждую минуту: обновление цен и проверка SL/TP"""
    from core.data_collector import collect_market_data
    from trading.paper_trader import check_and_close_trades
    from trading.live_trader import update_trailing_stops

    await collect_market_data()

    if settings.TRADING_MODE == "paper":
        await check_and_close_trades()
    elif settings.TRADING_MODE == "live":
        await check_and_close_trades()
        await update_trailing_stops()


async def task_scan_5m():
    """Каждые 5 минут: скан + ИИ на 5M таймфрейме"""
    from core.data_collector import get_cached_market_data
    from core.strategy_engine import scan_all
    from core.ai_analyzer import analyze

    if settings.TRADING_MODE == "paused":
        return

    market_data = get_cached_market_data()
    if not market_data:
        return

    signals = scan_all(market_data)
    signals_5m = [s for s in signals if s.get("timeframe") == "5"]
    if not signals_5m:
        return

    from trading.paper_trader import _get_portfolio, get_balance
    from database.db import get_session
    session = await get_session()
    try:
        portfolio = await _get_portfolio(session)
    finally:
        await session.close()

    decision = await analyze(signals_5m, market_data, portfolio)
    if not decision or decision.get("decision") == "no_trade":
        return

    if settings.TRADING_MODE == "paper":
        from trading.paper_trader import open_trade
        await open_trade(decision)
    elif settings.TRADING_MODE == "live":
        from trading.live_trader import open_trade
        await open_trade(decision)


async def task_scan_15m():
    """Каждые 15 минут: скан 15M + новости"""
    from core.news_monitor import process_new_news, get_recent_news

    await process_new_news()

    # Уведомления о важных новостях (без повторов)
    news = get_recent_news(10)
    for n in news:
        title = n.get("title", "")
        if n.get("impact_score", 0) >= 8 and title not in _notified_news:
            _notified_news[title] = datetime.utcnow()
            await notifier.send_news_alert(n)

    # Чистим старые записи (> 24 часов)
    cutoff = datetime.utcnow().timestamp() - 86400
    for title in list(_notified_news.keys()):
        if _notified_news[title].timestamp() < cutoff:
            del _notified_news[title]


async def task_scan_1h():
    """Каждый час: киты + fear&greed"""
    from core.whale_tracker import update_whale_cache, get_cached_whale_events

    events = await update_whale_cache()

    # Уведомления о крупных китах (без повторов)
    for event in events:
        if event.get("impact_score", 0) > 7:
            # Ключ: символ + timestamp — каждое событие один раз
            event_key = f"{event.get('symbol')}_{event.get('timestamp')}"
            if event_key not in _notified_whales:
                _notified_whales.add(event_key)
                await notifier.send_whale_alert(event)


async def task_scan_4h():
    """Каждые 4 часа: полный ИИ анализ всех пар"""
    from core.data_collector import collect_market_data, get_cached_market_data
    from core.strategy_engine import scan_all
    from core.ai_analyzer import analyze

    if settings.TRADING_MODE == "paused":
        return

    await collect_market_data()
    market_data = get_cached_market_data()
    signals = scan_all(market_data)

    if not signals:
        return

    from trading.paper_trader import _get_portfolio
    from database.db import get_session
    session = await get_session()
    try:
        portfolio = await _get_portfolio(session)
    finally:
        await session.close()

    decision = await analyze(signals, market_data, portfolio)
    if not decision or decision.get("decision") == "no_trade":
        return

    if settings.TRADING_MODE == "paper":
        from trading.paper_trader import open_trade
        await open_trade(decision)
    elif settings.TRADING_MODE == "live":
        from trading.live_trader import open_trade
        await open_trade(decision)


async def task_daily_reset():
    """Ежедневно 00:00: статистика и сброс лимитов"""
    from database.db import get_session
    from database.models import DailyStat
    from sqlalchemy import select
    from datetime import date

    session = await get_session()
    try:
        today = date.today().strftime("%Y-%m-%d")
        result = await session.execute(
            select(DailyStat).where(DailyStat.date == today, DailyStat.mode == settings.TRADING_MODE)
        )
        stat = result.scalar_one_or_none()

        from trading.paper_trader import get_balance, _start_balance
        balance = get_balance()
        stats_dict = {
            "total_trades": stat.total_trades if stat else 0,
            "winning_trades": stat.winning_trades if stat else 0,
            "losing_trades": stat.losing_trades if stat else 0,
            "win_rate": stat.win_rate if stat else 0,
            "profit_factor": stat.profit_factor if stat else 0,
            "best_strategy": "N/A",
        }
        await notifier.send_daily_report(stats_dict, balance, _start_balance, settings.TRADING_MODE)
    except Exception as e:
        logger.error(f"Ошибка ежедневного отчёта: {e}")
    finally:
        await session.close()


async def task_weekly_report():
    """Воскресенье 10:00: недельный отчёт"""
    from database.db import get_session
    from database.models import Trade
    from sqlalchemy import select
    from datetime import datetime, timedelta

    session = await get_session()
    try:
        week_ago = datetime.utcnow() - timedelta(days=7)
        result = await session.execute(
            select(Trade).where(
                Trade.status == "closed",
                Trade.mode == settings.TRADING_MODE,
                Trade.close_time >= week_ago
            )
        )
        trades = result.scalars().all()
        total = len(trades)
        wins = sum(1 for t in trades if (t.pnl_usdt or 0) > 0)
        pnl = sum(t.pnl_usdt or 0 for t in trades)
        win_rate = wins / total * 100 if total > 0 else 0.0

        text = (
            f"📊 НЕДЕЛЬНЫЙ ОТЧЁТ | {settings.TRADING_MODE.upper()}\n"
            f"Сделок: {total} | WR: {win_rate:.1f}% | PnL: ${pnl:+.2f}"
        )
        await notifier.send_message(text)
    except Exception as e:
        logger.error(f"Ошибка недельного отчёта: {e}")
    finally:
        await session.close()


def setup_scheduler():
    """Регистрация всех задач в планировщике"""
    # Каждую минуту
    scheduler.add_job(task_update_prices, "interval", minutes=1, id="update_prices")
    # Каждые 5 минут
    scheduler.add_job(task_scan_5m, "interval", minutes=5, id="scan_5m")
    # Каждые 15 минут
    scheduler.add_job(task_scan_15m, "interval", minutes=15, id="scan_15m")
    # Каждый час
    scheduler.add_job(task_scan_1h, "interval", hours=1, id="scan_1h")
    # Каждые 4 часа
    scheduler.add_job(task_scan_4h, "interval", hours=4, id="scan_4h")
    # Ежедневно 00:00 UTC
    scheduler.add_job(task_daily_reset, CronTrigger(hour=0, minute=0), id="daily_reset")
    # Воскресенье 10:00 UTC
    scheduler.add_job(task_weekly_report, CronTrigger(day_of_week="sun", hour=10), id="weekly_report")

    logger.info("Планировщик настроен")
