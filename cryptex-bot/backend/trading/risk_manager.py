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
    """
    PnL закрытых сделок за последние N дней.
    Портфель должен содержать как открытые, так и недавние закрытые сделки.
    """
    cutoff = datetime.utcnow() - timedelta(days=days)
    total = 0.0
    for t in trades:
        if t.get("status") != "closed":
            continue
        close_time = t.get("close_time")
        if not close_time:
            continue
        # close_time может быть datetime или строкой ISO
        if isinstance(close_time, str):
            close_time = datetime.fromisoformat(close_time)
        if close_time > cutoff:
            total += t.get("pnl_usdt", 0)
    return total


def _count_open_by_type(trades: list, market_type: str) -> int:
    """Количество открытых позиций по типу рынка"""
    return sum(1 for t in trades if t.get("status") == "open" and t.get("market_type") == market_type)


def _check_correlation_conflict(signal: dict, open_trades: list) -> bool:
    """
    Проверка конфликта корреляции для фьючерсов.
    Нельзя держать 2 лонга или 2 шорта из одной коррелированной группы.
    """
    symbol = signal["symbol"]
    direction = signal["direction"]

    for group in CORRELATION_GROUPS:
        if symbol not in group:
            continue
        for trade in open_trades:
            if trade.get("status") != "open":
                continue
            if (trade["symbol"] in group
                    and trade["symbol"] != symbol
                    and trade["direction"] == direction):
                return True
    return False


def calc_spot_trailing_stop(entry: float, current: float) -> float:
    """
    Трейлинг-стоп для спот позиций по спецификации:
    SL начало = entry * 0.92
    +15% прибыли → SL = entry * 0.95
    +25%         → SL = entry * 1.10
    +40%         → SL = entry * 1.25
    далее каждые +15% → SL + 10% от entry
    """
    if entry <= 0:
        return 0.0
    profit_pct = (current - entry) / entry * 100

    if profit_pct >= 40:
        # После +40% каждые +15% добавляют +10% от entry к SL
        # steps считается от 40%, т.к. 1.25 — базовый уровень для +40%
        extra_steps = int((profit_pct - 40) // 15)
        return entry * (1.25 + 0.10 * extra_steps)
    if profit_pct >= 25:
        return entry * 1.10
    if profit_pct >= 15:
        return entry * 0.95
    return entry * 0.92


def calc_futures_trailing_stop(entry: float, current: float, direction: str) -> float:
    """
    Трейлинг-стоп для фьючерсов по спецификации:
    +5%  → SL на -1% от entry (break-even minus)
    +10% → SL на +4% от entry
    +15% → SL на +9% от entry
    каждые +5% далее → SL ещё +4%
    Для шорта — зеркально.
    Возвращает 0 если прибыль ещё не достигла порога.
    """
    if entry <= 0:
        return 0.0

    if direction == "long":
        profit_pct = (current - entry) / entry * 100
        if profit_pct >= 15:
            extra_steps = int((profit_pct - 15) // 5)
            sl_pct = 9 + extra_steps * 4
            return entry * (1 + sl_pct / 100)
        if profit_pct >= 10:
            return entry * 1.04
        if profit_pct >= 5:
            return entry * 0.99
        return 0.0

    else:  # short
        profit_pct = (entry - current) / entry * 100
        if profit_pct >= 15:
            extra_steps = int((profit_pct - 15) // 5)
            sl_pct = 9 + extra_steps * 4
            return entry * (1 - sl_pct / 100)
        if profit_pct >= 10:
            return entry * 0.96
        if profit_pct >= 5:
            return entry * 1.01
        return 0.0


def calc_sl_by_atr(entry: float, atr: float, direction: str, timeframe: str) -> float:
    """
    Стоп-лосс по ATR в зависимости от таймфрейма:
    scalping (1m/5m):  ATR * 1.0
    intraday (1h/4h):  ATR * 1.5
    swing (4h/1d):     ATR * 2.0
    """
    multiplier_map = {
        "1": 1.0, "5": 1.0,
        "60": 1.5, "240": 1.5,
        "D": 2.0,
    }
    mult = multiplier_map.get(timeframe, 1.5)
    if direction == "long":
        return entry - atr * mult
    return entry + atr * mult


def check_all_rules(signal: dict, portfolio: dict) -> dict:
    """
    Проверяет все правила риска перед открытием сделки.

    portfolio должен содержать:
    - balance: float — текущий баланс
    - open_trades: list — открытые позиции
    - recent_closed: list — закрытые сделки за последний месяц (для PnL-проверок)

    Возвращает {"allowed": bool, "reason": str, "size_usdt": float}
    """
    balance = portfolio.get("balance", 0)
    open_trades = portfolio.get("open_trades", [])
    # Объединяем открытые и недавно закрытые для PnL-проверок
    all_recent_trades = open_trades + portfolio.get("recent_closed", [])

    market_type = signal.get("market_type", "futures")
    symbol = signal.get("symbol", "")
    direction = signal.get("direction", "long")
    entry_price = signal.get("entry_price", 0)
    stop_loss = signal.get("stop_loss", 0)
    leverage = min(signal.get("leverage", 1), settings.MAX_LEVERAGE)

    if not entry_price or not stop_loss:
        return {"allowed": False, "reason": "Нет цены входа или стоп-лосса", "size_usdt": 0}

    if balance <= 0:
        return {"allowed": False, "reason": "Нулевой баланс", "size_usdt": 0}

    # ─── СПОТ ──────────────────────────────────────────────────────
    if market_type == "spot":
        # Уже есть позиция по символу
        if any(t.get("symbol") == symbol and t.get("status") == "open" for t in open_trades):
            return {"allowed": False, "reason": f"Уже открыта позиция по {symbol}", "size_usdt": 0}

        # Максимум 7 позиций
        if _count_open_by_type(open_trades, "spot") >= 7:
            return {"allowed": False, "reason": "Максимум 7 спот-позиций достигнут", "size_usdt": 0}

        # Месячный PnL < -15%
        monthly_pnl = _get_pnl_for_period(all_recent_trades, 30)
        if monthly_pnl < -(balance * 0.15):
            return {"allowed": False, "reason": "Месячный убыток > 15% — торговля заблокирована", "size_usdt": 0}

        # Макс новых покупок за день: суммарный объём открытых сегодня < 30% баланса
        daily_pnl = _get_pnl_for_period(all_recent_trades, 1)
        if daily_pnl < -(balance * 0.30):
            return {"allowed": False, "reason": "Лимит потерь за день превышен (30%)", "size_usdt": 0}

        # Резерв стейблов 20%
        available = balance * 0.80
        # Макс 15% депозита на монету
        size_usdt = min(balance * 0.15, available)

        if size_usdt < 5:
            return {"allowed": False, "reason": "Недостаточно баланса (минимум $5)", "size_usdt": 0}

        return {"allowed": True, "reason": "OK", "size_usdt": round(size_usdt, 2), "leverage": 1}

    # ─── ФЬЮЧЕРСЫ ──────────────────────────────────────────────────
    if market_type == "futures":
        if not stop_loss:
            return {"allowed": False, "reason": "Нет стоп-лосса — сделка запрещена", "size_usdt": 0}

        # Максимум 3 позиции
        if _count_open_by_type(open_trades, "futures") >= 3:
            return {"allowed": False, "reason": "Максимум 3 фьючерс-позиции достигнут", "size_usdt": 0}

        # Уже есть позиция по символу
        if any(t.get("symbol") == symbol and t.get("status") == "open" for t in open_trades):
            return {"allowed": False, "reason": f"Уже открыта позиция по {symbol}", "size_usdt": 0}

        # Корреляция
        if _check_correlation_conflict(signal, open_trades):
            return {"allowed": False, "reason": "Конфликт корреляции: 2 позиции одного направления", "size_usdt": 0}

        # Дневной PnL < -DAILY_STOP_PERCENT%
        daily_pnl = _get_pnl_for_period(all_recent_trades, 1)
        if daily_pnl < -(balance * settings.DAILY_STOP_PERCENT / 100):
            return {
                "allowed": False,
                "reason": f"Дневной убыток > {settings.DAILY_STOP_PERCENT}% — блок 24ч",
                "size_usdt": 0,
            }

        # Недельный PnL < -7%
        weekly_pnl = _get_pnl_for_period(all_recent_trades, 7)
        if weekly_pnl < -(balance * 0.07):
            return {"allowed": False, "reason": "Недельный убыток > 7% — блок 48ч", "size_usdt": 0}

        # Расстояние SL в % от цены входа
        sl_distance_pct = abs(entry_price - stop_loss) / entry_price
        if sl_distance_pct == 0:
            return {"allowed": False, "reason": "SL равен цене входа", "size_usdt": 0}

        # Размер позиции: риск (1% баланса) / расстояние SL
        risk_usdt = balance * settings.RISK_PER_TRADE_PERCENT / 100
        size_usdt = risk_usdt / sl_distance_pct
        leverage = min(leverage, settings.MAX_LEVERAGE)

        return {
            "allowed": True,
            "reason": "OK",
            "size_usdt": round(size_usdt, 2),
            "leverage": leverage,
            "risk_usdt": round(risk_usdt, 2),
        }

    return {"allowed": False, "reason": f"Неизвестный тип рынка: {market_type}", "size_usdt": 0}
