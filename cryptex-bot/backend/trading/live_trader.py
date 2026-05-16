"""Реальный трейдер — торговля через Bybit API"""
import asyncio
import logging
from datetime import datetime
from typing import Optional
from config import settings
from database.db import get_session
from database.models import Trade
from trading.risk_manager import check_all_rules, calc_futures_trailing_stop
import notifier as notifier_module

logger = logging.getLogger(__name__)

_bybit_session = None


def _get_bybit_session():
    """Инициализация сессии Bybit"""
    global _bybit_session
    if _bybit_session is None:
        try:
            from pybit.unified_trading import HTTP
            _bybit_session = HTTP(
                testnet=settings.BYBIT_TESTNET,
                api_key=settings.BYBIT_API_KEY,
                api_secret=settings.BYBIT_API_SECRET,
            )
        except Exception as e:
            logger.error(f"Ошибка инициализации Bybit: {e}")
    return _bybit_session


async def _check_paper_criteria() -> tuple[bool, str]:
    """Проверка соблюдения критериев paper mode"""
    session = await get_session()
    try:
        from sqlalchemy import select
        result = await session.execute(
            select(Trade).where(Trade.mode == "paper", Trade.status == "closed")
        )
        trades = result.scalars().all()

        if not trades:
            return False, "Нет завершённых бумажных сделок"

        total = len(trades)
        if total < 50:
            return False, f"Нужно минимум 50 сделок, сейчас: {total}"

        wins = sum(1 for t in trades if t.pnl_usdt > 0)
        win_rate = wins / total * 100
        if win_rate < 55:
            return False, f"Win Rate {win_rate:.1f}% < 55%"

        total_gain = sum(t.pnl_usdt for t in trades if t.pnl_usdt > 0)
        total_loss = abs(sum(t.pnl_usdt for t in trades if t.pnl_usdt < 0))
        pf = total_gain / total_loss if total_loss > 0 else 999
        if pf < 1.4:
            return False, f"Profit Factor {pf:.2f} < 1.4"

        if trades:
            days = (datetime.utcnow() - trades[0].open_time).days
            if days < 30:
                return False, f"Работает {days} дней, нужно 30+"

        max_dd = abs(min((t.max_drawdown or 0) for t in trades))
        if max_dd > 20:
            return False, f"Просадка {max_dd:.1f}% > 20%"

        return True, "OK"
    finally:
        await session.close()


async def _place_order_with_retry(session, symbol: str, direction: str,
                                   size: float, leverage: int,
                                   stop_loss: float, take_profit: float) -> Optional[dict]:
    """Размещение ордера с 3 попытками"""
    side = "Buy" if direction == "long" else "Sell"
    qty = round(size / leverage, 3)

    for attempt in range(3):
        try:
            result = session.place_order(
                category="linear",
                symbol=symbol,
                side=side,
                orderType="Market",
                qty=str(qty),
                leverage=str(leverage),
                stopLoss=str(stop_loss),
                takeProfit=str(take_profit),
                tpslMode="Full",
            )
            if result.get("retCode") == 0:
                return result["result"]
            logger.warning(f"Bybit ошибка ордера (попытка {attempt+1}): {result.get('retMsg')}")
        except Exception as e:
            logger.error(f"Ошибка API Bybit (попытка {attempt+1}): {e}")
        if attempt < 2:
            await asyncio.sleep(5)

    await notifier_module.send_message("⚠️ Ошибка размещения ордера после 3 попыток")
    return None


async def open_trade(ai_decision: dict) -> Optional[dict]:
    """Открыть реальную сделку"""
    if ai_decision.get("decision") == "no_trade":
        return None

    # Обязательная проверка критериев paper mode
    ready, reason = await _check_paper_criteria()
    if not ready:
        logger.warning(f"Live торговля недоступна: {reason}")
        return None

    bybit = _get_bybit_session()
    if not bybit:
        logger.error("Bybit сессия не инициализирована")
        return None

    session_db = await get_session()
    try:
        from trading.paper_trader import _get_portfolio
        portfolio = await _get_portfolio(session_db)
        risk = check_all_rules(ai_decision, portfolio)

        if not risk["allowed"]:
            logger.info(f"Live сделка отклонена: {risk['reason']}")
            return None

        order = await _place_order_with_retry(
            bybit,
            symbol=ai_decision["symbol"],
            direction=ai_decision["decision"],
            size=risk["size_usdt"],
            leverage=risk.get("leverage", 1),
            stop_loss=ai_decision["stop_loss"],
            take_profit=ai_decision["take_profit"],
        )

        if not order:
            return None

        trade = Trade(
            symbol=ai_decision["symbol"],
            direction=ai_decision["decision"],
            market_type=ai_decision.get("market_type", "futures"),
            leverage=risk.get("leverage", 1),
            entry_price=ai_decision["entry_price"],
            stop_loss=ai_decision["stop_loss"],
            take_profit=ai_decision["take_profit"],
            size_usdt=risk["size_usdt"],
            strategy_name=ai_decision.get("strategy_name", ""),
            ai_confidence=ai_decision.get("confidence", 0),
            ai_reasoning=ai_decision.get("reasoning", ""),
            status="open",
            mode="live",
        )
        session_db.add(trade)
        await session_db.commit()
        await session_db.refresh(trade)

        logger.info(f"[LIVE] Открыта сделка #{trade.id}: {trade.symbol} @ {trade.entry_price}")
        await notifier_module.send_trade_open(trade)
        return {"id": trade.id}

    except Exception as e:
        logger.error(f"Ошибка открытия live сделки: {e}")
        await session_db.rollback()
        return None
    finally:
        await session_db.close()


async def update_trailing_stops():
    """Обновление трейлинг-стопов для live позиций"""
    from core.data_collector import get_cached_market_data
    from sqlalchemy import select

    market_data = get_cached_market_data()
    session = await get_session()
    bybit = _get_bybit_session()

    try:
        result = await session.execute(
            select(Trade).where(Trade.status == "open", Trade.mode == "live")
        )
        open_trades = result.scalars().all()

        for trade in open_trades:
            current_price = market_data.get(trade.symbol, {}).get("ticker", {}).get("price", 0)
            if not current_price:
                continue

            new_sl = calc_futures_trailing_stop(trade.entry_price, current_price, trade.direction)
            if not new_sl:
                continue

            should_update = (
                (trade.direction == "long" and new_sl > trade.stop_loss) or
                (trade.direction == "short" and new_sl < trade.stop_loss)
            )

            if should_update and bybit:
                try:
                    bybit.set_trading_stop(
                        category="linear",
                        symbol=trade.symbol,
                        stopLoss=str(round(new_sl, 2)),
                        tpslMode="Full",
                    )
                    trade.stop_loss = new_sl
                    await session.commit()
                    logger.info(f"[LIVE] Обновлён SL {trade.symbol}: {new_sl:.2f}")
                except Exception as e:
                    logger.error(f"Ошибка обновления SL {trade.symbol}: {e}")

    finally:
        await session.close()
