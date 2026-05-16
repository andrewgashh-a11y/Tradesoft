"""Бумажный трейдер — симуляция сделок без реальных денег"""
import logging
from datetime import datetime, timedelta
from typing import Optional
from config import settings
from database.db import get_session
from database.models import Trade, DailyStat, StrategyStat
from trading.risk_manager import (
    check_all_rules,
    calc_spot_trailing_stop,
    calc_futures_trailing_stop,
)
from core.data_collector import get_cached_market_data
import notifier as notifier_module

logger = logging.getLogger(__name__)

# Текущий баланс бумажного счёта (в памяти)
_paper_balance: float = settings.PAPER_BALANCE
_start_balance: float = settings.PAPER_BALANCE


def get_balance() -> float:
    return _paper_balance


def set_balance(amount: float):
    global _paper_balance
    _paper_balance = amount


async def _get_open_trades(session) -> list:
    """Получить список открытых бумажных сделок"""
    from sqlalchemy import select
    result = await session.execute(
        select(Trade).where(Trade.status == "open", Trade.mode == "paper")
    )
    return result.scalars().all()


async def _get_portfolio(session) -> dict:
    """Собрать портфель для risk_manager"""
    open_trades = await _get_open_trades(session)
    return {
        "balance": _paper_balance,
        "open_trades": [
            {
                "symbol": t.symbol,
                "direction": t.direction,
                "market_type": t.market_type,
                "entry_price": t.entry_price,
                "status": t.status,
                "mode": t.mode,
                "pnl_usdt": t.pnl_usdt,
                "close_time": t.close_time,
            }
            for t in open_trades
        ],
    }


async def open_trade(ai_decision: dict) -> Optional[dict]:
    """Открыть бумажную сделку по решению ИИ"""
    if ai_decision.get("decision") == "no_trade":
        return None

    session = await get_session()
    try:
        portfolio = await _get_portfolio(session)
        risk = check_all_rules(ai_decision, portfolio)

        if not risk["allowed"]:
            logger.info(f"Сделка отклонена риск-менеджером: {risk['reason']}")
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
            mode="paper",
        )
        session.add(trade)
        await session.commit()
        await session.refresh(trade)

        logger.info(f"[PAPER] Открыта сделка #{trade.id}: {trade.symbol} {trade.direction} @ {trade.entry_price}")
        await notifier_module.send_trade_open(trade)
        return {"id": trade.id, "symbol": trade.symbol}

    except Exception as e:
        logger.error(f"Ошибка открытия бумажной сделки: {e}")
        await session.rollback()
        return None
    finally:
        await session.close()


async def check_and_close_trades():
    """Проверка открытых сделок — SL/TP/трейлинг"""
    global _paper_balance

    market_data = get_cached_market_data()
    if not market_data:
        return

    session = await get_session()
    try:
        open_trades = await _get_open_trades(session)

        for trade in open_trades:
            ticker = market_data.get(trade.symbol, {}).get("ticker", {})
            current_price = ticker.get("price", 0)
            if not current_price:
                continue

            close_reason = None

            if trade.direction == "long":
                pnl_pct = (current_price - trade.entry_price) / trade.entry_price * 100
            else:
                pnl_pct = (trade.entry_price - current_price) / trade.entry_price * 100

            # Обновляем max_profit и max_drawdown
            trade.max_profit = max(trade.max_profit or 0, pnl_pct)
            trade.max_drawdown = min(trade.max_drawdown or 0, pnl_pct)

            # Проверка Take Profit
            if trade.direction == "long" and current_price >= trade.take_profit:
                close_reason = "take_profit"
            elif trade.direction == "short" and current_price <= trade.take_profit:
                close_reason = "take_profit"

            # Проверка Stop Loss
            elif trade.direction == "long" and current_price <= trade.stop_loss:
                close_reason = "stop_loss"
            elif trade.direction == "short" and current_price >= trade.stop_loss:
                close_reason = "stop_loss"

            # Трейлинг стоп
            else:
                if trade.market_type == "spot":
                    new_sl = calc_spot_trailing_stop(trade.entry_price, current_price)
                    if new_sl > trade.stop_loss:
                        trade.stop_loss = new_sl
                        if trade.direction == "long" and current_price <= new_sl:
                            close_reason = "trailing_stop"
                else:
                    new_sl = calc_futures_trailing_stop(trade.entry_price, current_price, trade.direction)
                    if new_sl and trade.direction == "long" and new_sl > trade.stop_loss:
                        trade.stop_loss = new_sl
                        if current_price <= new_sl:
                            close_reason = "trailing_stop"
                    elif new_sl and trade.direction == "short" and new_sl < trade.stop_loss:
                        trade.stop_loss = new_sl
                        if current_price >= new_sl:
                            close_reason = "trailing_stop"

            if close_reason:
                # Закрываем сделку
                pnl_usdt = trade.size_usdt * pnl_pct / 100
                trade.exit_price = current_price
                trade.pnl_usdt = round(pnl_usdt, 4)
                trade.pnl_percent = round(pnl_pct, 2)
                trade.status = "closed"
                trade.close_reason = close_reason
                trade.close_time = datetime.utcnow()

                _paper_balance += pnl_usdt
                logger.info(
                    f"[PAPER] Закрыта #{trade.id}: {trade.symbol} "
                    f"{close_reason} PnL={pnl_usdt:.2f} баланс={_paper_balance:.2f}"
                )

                await session.commit()
                await _update_stats(trade)
                await notifier_module.send_trade_close(trade, _paper_balance)
                await _check_live_readiness()
            else:
                await session.commit()

    except Exception as e:
        logger.error(f"Ошибка проверки бумажных сделок: {e}")
        await session.rollback()
    finally:
        await session.close()


async def _update_stats(trade: Trade):
    """Обновить дневную и стратегическую статистику"""
    session = await get_session()
    try:
        from sqlalchemy import select
        today = datetime.utcnow().strftime("%Y-%m-%d")

        # Дневная статистика
        result = await session.execute(
            select(DailyStat).where(DailyStat.date == today, DailyStat.mode == "paper")
        )
        stat = result.scalar_one_or_none()
        if not stat:
            stat = DailyStat(date=today, mode="paper", balance=_paper_balance)
            session.add(stat)

        stat.total_trades = (stat.total_trades or 0) + 1
        if trade.pnl_usdt > 0:
            stat.winning_trades = (stat.winning_trades or 0) + 1
        else:
            stat.losing_trades = (stat.losing_trades or 0) + 1
        stat.pnl_usdt = (stat.pnl_usdt or 0) + trade.pnl_usdt
        stat.balance = _paper_balance

        if stat.total_trades:
            stat.win_rate = stat.winning_trades / stat.total_trades * 100

        # Profit Factor
        gains = sum(t.pnl_usdt for t in [trade] if t.pnl_usdt > 0)
        losses = abs(sum(t.pnl_usdt for t in [trade] if t.pnl_usdt < 0))
        if losses > 0:
            stat.profit_factor = round(gains / losses, 2)

        # Стратегическая статистика
        strat_result = await session.execute(
            select(StrategyStat).where(StrategyStat.strategy_name == trade.strategy_name)
        )
        strat_stat = strat_result.scalar_one_or_none()
        if not strat_stat:
            strat_stat = StrategyStat(
                strategy_name=trade.strategy_name,
                market_type=trade.market_type,
            )
            session.add(strat_stat)

        strat_stat.total_trades = (strat_stat.total_trades or 0) + 1
        if trade.pnl_percent > 0:
            strat_stat.best_trade = max(strat_stat.best_trade or 0, trade.pnl_percent)
            new_wins = strat_stat.win_rate / 100 * (strat_stat.total_trades - 1) + 1
            strat_stat.win_rate = new_wins / strat_stat.total_trades * 100
        else:
            strat_stat.worst_trade = min(strat_stat.worst_trade or 0, trade.pnl_percent)

        await session.commit()
    except Exception as e:
        logger.error(f"Ошибка обновления статистики: {e}")
        await session.rollback()
    finally:
        await session.close()


async def _check_live_readiness():
    """Проверка готовности к переходу в live режим"""
    session = await get_session()
    try:
        from sqlalchemy import select, func
        result = await session.execute(
            select(
                func.count(Trade.id).label("total"),
                func.sum(Trade.pnl_usdt.label("total_pnl")),
            ).where(Trade.mode == "paper", Trade.status == "closed")
        )
        row = result.one()
        total_trades = row[0] or 0
        if total_trades < 50:
            return

        # Считаем метрики
        all_trades_result = await session.execute(
            select(Trade).where(Trade.mode == "paper", Trade.status == "closed")
        )
        all_trades = all_trades_result.scalars().all()

        wins = sum(1 for t in all_trades if t.pnl_usdt > 0)
        win_rate = wins / total_trades * 100

        total_gain = sum(t.pnl_usdt for t in all_trades if t.pnl_usdt > 0)
        total_loss = abs(sum(t.pnl_usdt for t in all_trades if t.pnl_usdt < 0))
        pf = total_gain / total_loss if total_loss > 0 else 999

        max_dd = min((t.max_drawdown or 0) for t in all_trades)
        days_running = (datetime.utcnow() - all_trades[0].open_time).days if all_trades else 0

        if (win_rate >= 55 and pf >= 1.4 and total_trades >= 50 and
                days_running >= 30 and abs(max_dd) <= 20):
            await notifier_module.send_ready_for_live(win_rate, pf, total_trades, days_running, abs(max_dd))
    except Exception as e:
        logger.error(f"Ошибка проверки готовности к live: {e}")
    finally:
        await session.close()
