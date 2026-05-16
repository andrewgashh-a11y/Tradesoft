"""Сбор рыночных данных с Bybit и расчёт технических индикаторов"""
import asyncio
import aiohttp
import logging
from datetime import datetime, timedelta
from typing import Optional
from config import settings

logger = logging.getLogger(__name__)

# Кэш последних данных
_market_cache: dict = {}
_fear_greed_cache: dict = {}
_liquidations_cache: dict = {}


def _calc_ema(prices: list, period: int) -> float:
    """Экспоненциальная скользящая средняя"""
    if len(prices) < period:
        return prices[-1] if prices else 0
    k = 2 / (period + 1)
    ema = sum(prices[:period]) / period
    for price in prices[period:]:
        ema = price * k + ema * (1 - k)
    return ema


def _calc_rsi(prices: list, period: int = 14) -> float:
    """RSI (Relative Strength Index)"""
    if len(prices) < period + 1:
        return 50.0
    gains, losses = [], []
    for i in range(1, len(prices)):
        diff = prices[i] - prices[i - 1]
        gains.append(max(diff, 0))
        losses.append(max(-diff, 0))
    avg_gain = sum(gains[-period:]) / period
    avg_loss = sum(losses[-period:]) / period
    if avg_loss == 0:
        return 100.0
    rs = avg_gain / avg_loss
    return 100 - (100 / (1 + rs))


def _calc_macd(prices: list) -> dict:
    """MACD (12,26,9)"""
    if len(prices) < 26:
        return {"line": 0, "signal": 0, "histogram": 0}
    ema12 = _calc_ema(prices, 12)
    ema26 = _calc_ema(prices, 26)
    macd_line = ema12 - ema26
    # Сигнальная линия — EMA9 от MACD
    macd_values = []
    for i in range(26, len(prices) + 1):
        e12 = _calc_ema(prices[:i], 12)
        e26 = _calc_ema(prices[:i], 26)
        macd_values.append(e12 - e26)
    signal = _calc_ema(macd_values, 9) if len(macd_values) >= 9 else macd_line
    return {"line": round(macd_line, 6), "signal": round(signal, 6), "histogram": round(macd_line - signal, 6)}


def _calc_bollinger(prices: list, period: int = 20, multiplier: float = 2.0) -> dict:
    """Полосы Боллинджера"""
    if len(prices) < period:
        p = prices[-1] if prices else 0
        return {"upper": p, "middle": p, "lower": p}
    slice_ = prices[-period:]
    middle = sum(slice_) / period
    variance = sum((x - middle) ** 2 for x in slice_) / period
    std = variance ** 0.5
    return {"upper": round(middle + multiplier * std, 6),
            "middle": round(middle, 6),
            "lower": round(middle - multiplier * std, 6)}


def _calc_atr(candles: list, period: int = 14) -> float:
    """ATR (Average True Range)"""
    if len(candles) < 2:
        return 0
    trs = []
    for i in range(1, len(candles)):
        high = candles[i]["high"]
        low = candles[i]["low"]
        prev_close = candles[i - 1]["close"]
        tr = max(high - low, abs(high - prev_close), abs(low - prev_close))
        trs.append(tr)
    if not trs:
        return 0
    return sum(trs[-period:]) / min(len(trs), period)


def _calc_vwap(candles: list) -> float:
    """VWAP (Volume Weighted Average Price)"""
    total_pv = sum((c["high"] + c["low"] + c["close"]) / 3 * c["volume"] for c in candles)
    total_v = sum(c["volume"] for c in candles)
    return total_pv / total_v if total_v > 0 else 0


def _find_support_resistance(candles: list, count: int = 3) -> dict:
    """Поиск уровней поддержки и сопротивления по локальным экстремумам"""
    highs = [c["high"] for c in candles]
    lows = [c["low"] for c in candles]
    current = candles[-1]["close"] if candles else 0

    # Локальные максимумы (сопротивление)
    resistance = []
    for i in range(1, len(highs) - 1):
        if highs[i] > highs[i - 1] and highs[i] > highs[i + 1] and highs[i] > current:
            resistance.append(highs[i])

    # Локальные минимумы (поддержка)
    support = []
    for i in range(1, len(lows) - 1):
        if lows[i] < lows[i - 1] and lows[i] < lows[i + 1] and lows[i] < current:
            support.append(lows[i])

    # Берём ближайшие к цене уровни
    resistance = sorted(resistance)[:count]
    support = sorted(support, reverse=True)[:count]

    return {"support": support, "resistance": resistance}


def _detect_patterns(candles: list) -> list:
    """Определение свечных паттернов для последних 5 свечей"""
    patterns = []
    if len(candles) < 5:
        return patterns

    for c in candles[-5:]:
        body = abs(c["close"] - c["open"])
        total_range = c["high"] - c["low"]
        if total_range == 0:
            continue

        # Доджи — тело < 10% от диапазона
        if body / total_range < 0.1:
            patterns.append("doji")
            continue

        upper_wick = c["high"] - max(c["open"], c["close"])
        lower_wick = min(c["open"], c["close"]) - c["low"]

        # Молот — нижняя тень > 2x тела, маленькая верхняя тень
        if lower_wick > 2 * body and upper_wick < body * 0.3:
            patterns.append("hammer")
        # Падающая звезда — верхняя тень > 2x тела
        elif upper_wick > 2 * body and lower_wick < body * 0.3:
            patterns.append("shooting_star")

    # Поглощение — последние 2 свечи
    if len(candles) >= 2:
        prev, curr = candles[-2], candles[-1]
        prev_body = abs(prev["close"] - prev["open"])
        curr_body = abs(curr["close"] - curr["open"])
        if curr_body > prev_body * 1.5:
            if curr["close"] > curr["open"] and prev["close"] < prev["open"]:
                patterns.append("bullish_engulfing")
            elif curr["close"] < curr["open"] and prev["close"] > prev["open"]:
                patterns.append("bearish_engulfing")

    return patterns


def _calculate_indicators(candles: list) -> dict:
    """Расчёт всех технических индикаторов"""
    closes = [c["close"] for c in candles]
    volumes = [c["volume"] for c in candles]

    ema20 = _calc_ema(closes, 20)
    ema50 = _calc_ema(closes, 50)
    ema200 = _calc_ema(closes, 200)
    vol_avg20 = sum(volumes[-20:]) / min(len(volumes), 20)

    return {
        "ema20": round(ema20, 6),
        "ema50": round(ema50, 6),
        "ema200": round(ema200, 6),
        "rsi14": round(_calc_rsi(closes), 2),
        "macd": _calc_macd(closes),
        "bollinger": _calc_bollinger(closes),
        "atr14": round(_calc_atr(candles), 6),
        "vwap": round(_calc_vwap(candles), 6),
        "volume_ratio": round(volumes[-1] / vol_avg20, 3) if vol_avg20 > 0 else 1.0,
        **_find_support_resistance(candles),
        "patterns": _detect_patterns(candles),
    }


async def fetch_ohlcv(session: aiohttp.ClientSession, symbol: str, interval: str, limit: int = 300) -> list:
    """Загрузка OHLCV свечей с Bybit"""
    url = "https://api.bybit.com/v5/market/kline"
    params = {"category": "linear", "symbol": symbol, "interval": interval, "limit": limit}
    try:
        async with session.get(url, params=params, timeout=aiohttp.ClientTimeout(total=10)) as resp:
            data = await resp.json()
            if data.get("retCode") != 0:
                logger.warning(f"Bybit OHLCV error {symbol} {interval}: {data.get('retMsg')}")
                return []
            candles = []
            for row in reversed(data["result"]["list"]):
                candles.append({
                    "timestamp": int(row[0]),
                    "open": float(row[1]),
                    "high": float(row[2]),
                    "low": float(row[3]),
                    "close": float(row[4]),
                    "volume": float(row[5]),
                })
            return candles
    except Exception as e:
        logger.error(f"Ошибка загрузки OHLCV {symbol} {interval}: {e}")
        return []


async def fetch_ticker(session: aiohttp.ClientSession, symbol: str) -> dict:
    """Текущая цена, bid/ask, OI, funding rate"""
    url = "https://api.bybit.com/v5/market/tickers"
    params = {"category": "linear", "symbol": symbol}
    try:
        async with session.get(url, params=params, timeout=aiohttp.ClientTimeout(total=10)) as resp:
            data = await resp.json()
            if data.get("retCode") != 0 or not data["result"]["list"]:
                return {}
            t = data["result"]["list"][0]
            return {
                "price": float(t.get("lastPrice", 0)),
                "bid": float(t.get("bid1Price", 0)),
                "ask": float(t.get("ask1Price", 0)),
                "oi": float(t.get("openInterest", 0)),
                "funding_rate": float(t.get("fundingRate", 0)),
                "volume_24h": float(t.get("volume24h", 0)),
            }
    except Exception as e:
        logger.error(f"Ошибка тикера {symbol}: {e}")
        return {}


async def fetch_orderbook(session: aiohttp.ClientSession, symbol: str) -> dict:
    """Стакан заявок топ-20"""
    url = "https://api.bybit.com/v5/market/orderbook"
    params = {"category": "linear", "symbol": symbol, "limit": 20}
    try:
        async with session.get(url, params=params, timeout=aiohttp.ClientTimeout(total=10)) as resp:
            data = await resp.json()
            if data.get("retCode") != 0:
                return {"bids": [], "asks": []}
            result = data["result"]
            return {
                "bids": [[float(x[0]), float(x[1])] for x in result.get("b", [])],
                "asks": [[float(x[0]), float(x[1])] for x in result.get("a", [])],
            }
    except Exception as e:
        logger.error(f"Ошибка стакана {symbol}: {e}")
        return {"bids": [], "asks": []}


async def fetch_fear_greed() -> dict:
    """Fear & Greed Index от alternative.me"""
    global _fear_greed_cache
    # Кэш на 1 час (total_seconds корректно работает для любого интервала)
    if _fear_greed_cache and (datetime.utcnow() - _fear_greed_cache.get("updated", datetime.min)).total_seconds() < 3600:
        return _fear_greed_cache

    try:
        async with aiohttp.ClientSession() as session:
            async with session.get("https://api.alternative.me/fng/", timeout=aiohttp.ClientTimeout(total=10)) as resp:
                data = await resp.json()
                item = data["data"][0]
                _fear_greed_cache = {
                    "value": int(item["value"]),
                    "classification": item["value_classification"],
                    "updated": datetime.utcnow(),
                }
                return _fear_greed_cache
    except Exception as e:
        logger.error(f"Ошибка Fear&Greed: {e}")
        return {"value": 50, "classification": "Neutral"}


async def fetch_liquidations() -> dict:
    """Ликвидации с Coinglass (открытое API)"""
    global _liquidations_cache
    if _liquidations_cache and (datetime.utcnow() - _liquidations_cache.get("updated", datetime.min)).seconds < 300:
        return _liquidations_cache

    try:
        async with aiohttp.ClientSession() as session:
            url = "https://open-api.coinglass.com/public/v2/liquidation_history"
            async with session.get(url, timeout=aiohttp.ClientTimeout(total=10)) as resp:
                data = await resp.json()
                _liquidations_cache = {"data": data.get("data", []), "updated": datetime.utcnow()}
                return _liquidations_cache
    except Exception as e:
        logger.error(f"Ошибка ликвидаций Coinglass: {e}")
        return {"data": []}


async def collect_market_data() -> dict:
    """Главная функция — собирает все данные по всем парам и таймфреймам"""
    result = {}
    fear_greed = await fetch_fear_greed()

    async with aiohttp.ClientSession() as session:
        tasks = []
        for symbol in settings.TRADING_PAIRS:
            tasks.append(_collect_symbol_data(session, symbol))
        symbol_results = await asyncio.gather(*tasks, return_exceptions=True)

        for symbol, data in zip(settings.TRADING_PAIRS, symbol_results):
            if isinstance(data, Exception):
                logger.error(f"Ошибка сбора данных {symbol}: {data}")
                continue
            result[symbol] = data

    result["fear_greed"] = fear_greed
    _market_cache.update(result)
    return result


async def _collect_symbol_data(session: aiohttp.ClientSession, symbol: str) -> dict:
    """Сбор данных по одному символу — все запросы параллельно"""
    # Все OHLCV таймфреймы + тикер + стакан запускаем одновременно
    ohlcv_coros = [fetch_ohlcv(session, symbol, tf) for tf in settings.TIMEFRAMES]

    results = await asyncio.gather(
        fetch_ticker(session, symbol),
        fetch_orderbook(session, symbol),
        *ohlcv_coros,
        return_exceptions=True,
    )

    ticker = results[0] if not isinstance(results[0], Exception) else {}
    orderbook = results[1] if not isinstance(results[1], Exception) else {"bids": [], "asks": []}

    # Собираем OHLCV по таймфреймам (результаты 2..N)
    ohlcv_results = {}
    for i, tf in enumerate(settings.TIMEFRAMES):
        candles = results[2 + i]
        if isinstance(candles, Exception):
            logger.warning(f"OHLCV {symbol} {tf} ошибка: {candles}")
            ohlcv_results[tf] = []
        else:
            ohlcv_results[tf] = candles

    # Индикаторы по каждому таймфрейму (CPU, не IO — без gather)
    indicators = {}
    for tf, candles in ohlcv_results.items():
        if len(candles) >= 2:
            indicators[tf] = _calculate_indicators(candles)

    return {
        "symbol": symbol,
        "ticker": ticker,
        "orderbook": orderbook,
        "ohlcv": ohlcv_results,
        "indicators": indicators,
        "updated_at": datetime.utcnow().isoformat(),
    }


def get_cached_market_data() -> dict:
    """Возвращает последние закэшированные данные"""
    return _market_cache
