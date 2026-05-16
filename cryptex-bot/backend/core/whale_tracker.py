"""Мониторинг крупных транзакций (китов) через Whale Alert API"""
import aiohttp
import logging
from datetime import datetime, timedelta
from typing import Optional
from config import settings

logger = logging.getLogger(__name__)

# Кэш событий — 10 минут
_whale_cache: list = []
_cache_updated: Optional[datetime] = None
_CACHE_TTL_SECONDS = 600

# Пороговая сумма для фильтрации
_MIN_AMOUNT_USD = 500_000


def _calc_impact_score(amount_usd: float) -> float:
    """Оценка влияния по размеру транзакции (1-10)"""
    if amount_usd >= 50_000_000:
        return 10.0
    if amount_usd >= 10_000_000:
        return 7.0 + (amount_usd - 10_000_000) / (40_000_000) * 3
    if amount_usd >= 5_000_000:
        return 5.0 + (amount_usd - 5_000_000) / (5_000_000) * 2
    if amount_usd >= 1_000_000:
        return 2.0 + (amount_usd - 1_000_000) / (4_000_000) * 3
    return 1.0 + (amount_usd - 500_000) / (500_000)


def _determine_direction(from_owner: str, to_owner: str) -> str:
    """Определение давления: на биржу = sell, с биржи = buy"""
    exchanges = {"binance", "coinbase", "kraken", "okx", "bybit", "huobi", "kucoin", "gate", "bitfinex"}

    from_exchange = any(ex in from_owner.lower() for ex in exchanges)
    to_exchange = any(ex in to_owner.lower() for ex in exchanges)

    if to_exchange and not from_exchange:
        return "sell"   # На биржу — давление продаж
    if from_exchange and not to_exchange:
        return "buy"    # С биржи — давление покупок
    return "neutral"


def _symbol_from_blockchain(blockchain: str, currency: str) -> str:
    """Определение символа по блокчейну и валюте"""
    mapping = {
        "bitcoin": "BTCUSDT",
        "ethereum": "ETHUSDT",
        "solana": "SOLUSDT",
        "bnb": "BNBUSDT",
    }
    currency_mapping = {
        "BTC": "BTCUSDT",
        "ETH": "ETHUSDT",
        "SOL": "SOLUSDT",
        "BNB": "BNBUSDT",
    }
    return mapping.get(blockchain.lower()) or currency_mapping.get(currency.upper(), f"{currency}USDT")


async def fetch_whale_events() -> list:
    """Загрузка событий китов с Whale Alert API"""
    if not settings.WHALE_ALERT_API_KEY:
        logger.warning("WHALE_ALERT_API_KEY не задан, используем тестовые данные")
        return []

    min_ts = int((datetime.utcnow() - timedelta(minutes=10)).timestamp())
    url = "https://api.whale-alert.io/v1/transactions"
    params = {
        "api_key": settings.WHALE_ALERT_API_KEY,
        "min_value": _MIN_AMOUNT_USD,
        "start": min_ts,
        "limit": 100,
    }

    try:
        async with aiohttp.ClientSession() as session:
            async with session.get(url, params=params, timeout=aiohttp.ClientTimeout(total=15)) as resp:
                data = await resp.json()
                if data.get("result") != "success":
                    logger.warning(f"Whale Alert ошибка: {data}")
                    return []
                return data.get("transactions", [])
    except Exception as e:
        logger.error(f"Ошибка Whale Alert: {e}")
        return []


async def update_whale_cache() -> list:
    """Обновление кэша событий китов"""
    global _whale_cache, _cache_updated

    # Возвращаем кэш если он свежий
    if _cache_updated and (datetime.utcnow() - _cache_updated).seconds < _CACHE_TTL_SECONDS:
        return _whale_cache

    raw_events = await fetch_whale_events()
    events = []

    for tx in raw_events:
        amount_usd = tx.get("amount_usd", 0)
        if amount_usd < _MIN_AMOUNT_USD:
            continue

        from_owner = tx.get("from", {}).get("owner", "") or ""
        to_owner = tx.get("to", {}).get("owner", "") or ""
        direction = _determine_direction(from_owner, to_owner)

        event = {
            "timestamp": datetime.utcfromtimestamp(tx.get("timestamp", 0)).isoformat(),
            "symbol": _symbol_from_blockchain(tx.get("blockchain", ""), tx.get("symbol", "")),
            "amount_usd": amount_usd,
            "direction": direction,
            "exchange_from": from_owner,
            "exchange_to": to_owner,
            "impact_score": round(_calc_impact_score(amount_usd), 1),
        }
        events.append(event)

    _whale_cache = events
    _cache_updated = datetime.utcnow()
    logger.info(f"Кэш китов обновлён: {len(events)} событий")
    return events


def get_cached_whale_events() -> list:
    """Возвращает текущий кэш событий"""
    return _whale_cache


def get_whale_pressure(symbol: str, hours: int = 4) -> dict:
    """Суммарное давление китов по символу за N часов"""
    cutoff = datetime.utcnow() - timedelta(hours=hours)
    buy_pressure = 0.0
    sell_pressure = 0.0

    for event in _whale_cache:
        if event["symbol"] != symbol:
            continue
        event_time = datetime.fromisoformat(event["timestamp"])
        if event_time < cutoff:
            continue
        if event["direction"] == "buy":
            buy_pressure += event["amount_usd"]
        elif event["direction"] == "sell":
            sell_pressure += event["amount_usd"]

    net = buy_pressure - sell_pressure
    return {
        "buy_pressure": buy_pressure,
        "sell_pressure": sell_pressure,
        "net": net,
        "signal": "buy" if net > 0 else "sell" if net < 0 else "neutral",
    }
