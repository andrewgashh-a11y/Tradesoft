"""Риск-менеджер — проверяет все правила перед открытием сделки"""
import logging
from datetime import datetime, timedelta
from typing import Optional
from config import settings

logger = logging.getLogger(__name__)

# Группы корреляции для фьючерсов
CORRELATION_GROUPS = [
    {"BTCUSDT", "ETHUSDT"},
    {"SOLUSDT", "BNBUSDT"},
]


def _get_pnl_for_period(trades: list, days: int) -> float:
    """PnL за последние N дней"""
    cutoff = datetime.utcnow() - timedelta(days=days)
    return sum(
        t.get("pnl_usdt", 0) for t in trades
        if t.get("status") == "closed" and
        t.get("close_time") and
        datetime.fromisoformat(str(t["close_time"])) > cutoff
    )


def _count_open_by_type(trades: list, market_type: str) -> int:
    """Количество открытых позиций по типу рынка"""
    return sum(1 for t in trades if t.get("status") == "open" and t.get("market_type") == market_type)


def _check_correlation_conflict(signal: dict, open_trades: list) -> bool:
    """Проверка конфликта корреляции для фьючерсов"""
    symbol = signal["symbol"]
    direction = signal["direction"]

    for group in CORRELATION_GROUPS:
        if symbol not in group:
            continue
        for trade in open_trades:
            if trade.get("status") != "open":
                continue
            if trade["symbol"] in group and trade["direction"] == direction and trade["symbol"] != symbol:
                return True     # Конфликт: 2 лонга или 2 шорта из одной группы
    return False


def calc_spot_trailing_stop(entry: float, current: float) -> float:
    """Трейлинг-стоп для спот"""
    profit_pct = (current - entry) / entry * 100

    if profit_pct >= 40:
        stops = [entry * 0.92]
        steps = (profit_pct - 25) // 15
        sl = entry * 1.25 + entry * 0.10 * steps
        return max(sl, entry * 1.25)
    if profit_pct >= 25:
        return entry * 1.10
    if profit_pct >= 15:
        return entry * 0.95
    return entry * 0.92


def calc_futures_trailing_stop(entry: float, current: float, direction: str) -> float:
    """Трейлинг-стоп для фьючерсов"""
    if direction == "long":
        profit_pct = (current - entry) / entry * 100
        if profit_pct >= 15:
            extra = ((profit_pct - 15) // 5) * 4
            return entry * (1 + (9 + extra) / 100)
        if profit_pct >= 10:
            return entry * 1.04
        if profit_pct >= 5:
            return entry * 0.99
    else:
        profit_pct = (entry - current) / entry * 100
        if profit_pct >= 15:
            extra = ((profit_pct - 15) // 5) * 4
            return entry * (1 - (9 + extra) / 100)
        if profit_pct >= 10:
            return entry * 0.96
        if profit_pct >= 5:
            return entry * 1.01
    return 0


def calc_sl_by_atr(entry: float, atr: float, direction: str, timeframe: str) -> float:
    """Стоп-лосс по ATR в зависимости от таймфрейма"""
    multiplier_map = {
        "1": 1.0, "5": 1.0,       # scalping
        "60": 1.5, "240": 1.5,    # intraday
        "D": 2.0,                  # swing
    }
    mult = multiplier_map.get(timeframe, 1.5)
    if direction == "long":
        return entry - atr * mult
    return entry + atr * mult


def check_all_rules(signal: dict, portfolio: dict) -> dict:
    """
    Проверяет все правила риска перед открытием сделки.
    Возвращает {"allowed": bool, "reason": str, "size_usdt": float}
    """
    balance = portfolio.get("balance", 0)
    open_trades = portfolio.get("open_trades", [])
    market_type = signal.get("market_type", "futures")
    symbol = signal.get("symbol", "")
    direction = signal.get("direction", "long")
    entry_price = signal.get("entry_price", 0)
    stop_loss = signal.get("stop_loss", 0)
    leverage = min(signal.get("leverage", 1), settings.MAX_LEVERAGE)

    if not entry_price or not stop_loss:
        return {"allowed": False, "reason": "Нет цены входа или стоп-лосса", "size_usdt": 0}

    # ─── СПОТ ──────────────────────────────────────────────────────
    if market_type == "spot":
        # Уже есть позиция по символу
        if any(t.get("symbol") == symbol and t.get("status") == "open" for t in open_trades):
            return {"allowed": False, "reason": f"Уже открыта позиция по {symbol}", "size_usdt": 0}

        # Максимум 7 позиций
        open_spot = _count_open_by_type(open_trades, "spot")
        if open_spot >= 7:
            return {"allowed": False, "reason": "Максимум 7 спот-позиций достигнут", "size_usdt": 0}

        # Резерв стейблов 20%
        reserved_balance = balance * 0.20
        available = balance - reserved_balance

        # Макс 15% депозита на монету
        max_size = balance * 0.15
        size_usdt = min(max_size, available)

        # Макс новых покупок за день 30%
        today_pnl = _get_pnl_for_period(open_trades, 1)
        if today_pnl < -(balance * 0.30):
            return {"allowed": False, "reason": "Лимит новых покупок за день превышен (30%)", "size_usdt": 0}

        # Месячный PnL < -15%
        monthly_pnl = _get_pnl_for_period(open_trades, 30)
        if monthly_pnl < -(balance * 0.15):
            return {"allowed": False, "reason": "Месячный убыток > 15% — торговля заблокирована", "size_usdt": 0}

        if size_usdt < 5:
            return {"allowed": False, "reason": "Недостаточно баланса", "size_usdt": 0}

        return {"allowed": True, "reason": "OK", "size_usdt": round(size_usdt, 2), "leverage": 1}

    # ─── ФЬЮЧЕРСЫ ──────────────────────────────────────────────────
    if market_type == "futures":
        if not stop_loss:
            return {"allowed": False, "reason": "Нет стоп-лосса — сделка запрещена", "size_usdt": 0}

        # Максимум 3 позиции
        open_futures = _count_open_by_type(open_trades, "futures")
        if open_futures >= 3:
            return {"allowed": False, "reason": "Максимум 3 фьючерс-позиции достигнут", "size_usdt": 0}

        # Уже есть позиция по символу
        if any(t.get("symbol") == symbol and t.get("status") == "open" for t in open_trades):
            return {"allowed": False, "reason": f"Уже открыта позиция по {symbol}", "size_usdt": 0}

        # Корреляция
        if _check_correlation_conflict(signal, open_trades):
            return {"allowed": False, "reason": "Конфликт корреляции: 2 позиции одного направления", "size_usdt": 0}

        # Дневной PnL < -3%
        daily_pnl = _get_pnl_for_period(open_trades, 1)
        if daily_pnl < -(balance * settings.DAILY_STOP_PERCENT / 100):
            return {"allowed": False, "reason": f"Дневной убыток > {settings.DAILY_STOP_PERCENT}% — блок 24ч", "size_usdt": 0}

        # Недельный PnL < -7%
        weekly_pnl = _get_pnl_for_period(open_trades, 7)
        if weekly_pnl < -(balance * 0.07):
            return {"allowed": False, "reason": "Недельный убыток > 7% — блок 48ч", "size_usdt": 0}

        # Размер позиции = риск (1% депозита) / расстояние SL %
        risk_usdt = balance * settings.RISK_PER_TRADE_PERCENT / 100
        sl_distance_pct = abs(entry_price - stop_loss) / entry_price
        if sl_distance_pct == 0:
            return {"allowed": False, "reason": "SL равен цене входа", "size_usdt": 0}

        size_usdt = risk_usdt / sl_distance_pct
        # Ограничиваем плечо
        leverage = min(leverage, settings.MAX_LEVERAGE)

        return {
            "allowed": True,
            "reason": "OK",
            "size_usdt": round(size_usdt, 2),
            "leverage": leverage,
            "risk_usdt": round(risk_usdt, 2),
        }

    return {"allowed": False, "reason": f"Неизвестный тип рынка: {market_type}", "size_usdt": 0}
