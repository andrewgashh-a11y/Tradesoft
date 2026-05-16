"""Telegram-уведомления"""
import logging
from config import settings

logger = logging.getLogger(__name__)


async def send_message(text: str):
    """Отправка произвольного сообщения"""
    if not settings.TELEGRAM_BOT_TOKEN or not settings.TELEGRAM_CHAT_ID:
        logger.debug(f"Telegram не настроен, сообщение: {text[:100]}")
        return
    try:
        import aiohttp
        url = f"https://api.telegram.org/bot{settings.TELEGRAM_BOT_TOKEN}/sendMessage"
        payload = {"chat_id": settings.TELEGRAM_CHAT_ID, "text": text, "parse_mode": "HTML"}
        async with aiohttp.ClientSession() as session:
            async with session.post(url, json=payload, timeout=aiohttp.ClientTimeout(total=10)) as resp:
                if resp.status != 200:
                    logger.warning(f"Telegram ошибка {resp.status}")
    except Exception as e:
        logger.error(f"Ошибка Telegram: {e}")


async def send_trade_open(trade):
    """Уведомление об открытии сделки"""
    market_emoji = "📈" if trade.direction == "long" else "📉"
    mode = f"[{trade.mode.upper()}]"
    symbol = trade.symbol.replace("USDT", "/USDT")
    direction = "ЛОНГ" if trade.direction == "long" else "ШОРТ"
    market = "FUTURES" if trade.market_type == "futures" else "SPOT"
    leverage_str = f" {trade.leverage}x" if trade.market_type == "futures" else ""

    rr = abs(trade.take_profit - trade.entry_price) / abs(trade.entry_price - trade.stop_loss) if trade.stop_loss != trade.entry_price else 0

    text = (
        f"📊 {mode} ОТКРЫТА | {symbol} {direction} {market}{leverage_str}\n"
        f"Вход: ${trade.entry_price:,.2f} | SL: ${trade.stop_loss:,.2f} | TP: ${trade.take_profit:,.2f}\n"
        f"Размер: ${trade.size_usdt:.0f} | Стратегия: {trade.strategy_name}\n"
        f"ИИ: {trade.ai_confidence:.0f}% | RR: 1:{rr:.1f}\n"
        f"💬 {trade.ai_reasoning}"
    )
    await send_message(text)


async def send_trade_close(trade, balance: float):
    """Уведомление о закрытии сделки"""
    if trade.pnl_usdt >= 0:
        emoji = "✅"
        pnl_str = f"+{trade.pnl_percent:.1f}% / +${trade.pnl_usdt:.1f}"
    else:
        emoji = "❌"
        pnl_str = f"{trade.pnl_percent:.1f}% / -${abs(trade.pnl_usdt):.1f}"

    mode = f"[{trade.mode.upper()}]"
    symbol = trade.symbol.replace("USDT", "/USDT")
    direction = "ЛОНГ" if trade.direction == "long" else "ШОРТ"
    reason_map = {
        "take_profit": "Take Profit",
        "stop_loss": "Stop Loss",
        "trailing_stop": "Trailing Stop",
        "manual": "Вручную",
    }
    reason = reason_map.get(trade.close_reason, trade.close_reason)

    duration = ""
    if trade.open_time and trade.close_time:
        delta = trade.close_time - trade.open_time
        hours = delta.seconds // 3600
        minutes = (delta.seconds % 3600) // 60
        duration = f" | Время: {hours}ч {minutes}м"

    text = (
        f"{emoji} {mode} {pnl_str} | {symbol} {direction}\n"
        f"Выход: ${trade.exit_price:,.2f} | Причина: {reason}{duration}\n"
        f"Баланс: ${balance:.2f}"
    )
    await send_message(text)


async def send_whale_alert(event: dict):
    """Уведомление о крупной транзакции кита"""
    symbol = event["symbol"].replace("USDT", "")
    amount = event["amount_usd"]
    direction = "buy_pressure" if event["direction"] == "buy" else "sell_pressure"
    impact = event["impact_score"]

    text = (
        f"🐋 КИТ | {symbol}: ${amount:,.0f} {direction}\n"
        f"{event.get('exchange_from', '?')}→{event.get('exchange_to', '?')} "
        f"| Impact: {impact:.0f}/10"
    )
    await send_message(text)


async def send_news_alert(news: dict):
    """Уведомление о важной новости"""
    sentiment_emoji = {"bullish": "🟢", "bearish": "🔴", "neutral": "⚪"}.get(news["sentiment"], "⚪")
    symbols = ", ".join(news.get("symbols_affected", []))

    text = (
        f"📰 {sentiment_emoji} {news['sentiment'].upper()} НОВОСТЬ | Impact: {news['impact_score']:.0f}/10\n"
        f"{news['title']}\n"
        f"Монеты: {symbols or 'рынок в целом'}"
    )
    await send_message(text)


async def send_stop_out(reason: str, hours: int):
    """Уведомление о достижении стоп-аута"""
    text = (
        f"⛔ СТОП-АУТ | {reason}\n"
        f"Торговля приостановлена на {hours} часов"
    )
    await send_message(text)


async def send_daily_report(stats: dict, balance: float, start_balance: float, mode: str):
    """Ежедневный отчёт"""
    from datetime import date
    pnl_pct = (balance - start_balance) / start_balance * 100

    text = (
        f"📋 ОТЧЁТ | {date.today()} | {mode.upper()}\n"
        f"Баланс: ${balance:.2f} ({pnl_pct:+.1f}% от старта)\n"
        f"Сделок: {stats.get('total_trades', 0)} "
        f"(✅{stats.get('winning_trades', 0)} / ❌{stats.get('losing_trades', 0)}) "
        f"| WR: {stats.get('win_rate', 0):.1f}%\n"
        f"PF: {stats.get('profit_factor', 0):.2f} | "
        f"Лучшая: {stats.get('best_strategy', 'N/A')}"
    )
    await send_message(text)


async def send_ready_for_live(win_rate: float, pf: float, trades: int, days: int, max_dd: float):
    """Уведомление о готовности к live торговле"""
    text = (
        f"🚀 PAPER MODE ЗАВЕРШЁН — бот готов к live!\n"
        f"WR: {win_rate:.0f}% ✅ | PF: {pf:.1f} ✅ | Сделок: {trades} ✅\n"
        f"Дней: {days} ✅ | Drawdown: {max_dd:.0f}% ✅\n"
        f"Переключи режим в Settings дашборда."
    )
    await send_message(text)
