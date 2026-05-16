"""Движок стратегий — сканирует рынок и возвращает торговые сигналы"""
import logging
from typing import Optional
from core.whale_tracker import get_whale_pressure
from core.data_collector import _calc_ema, _calculate_indicators, _liquidations_cache

logger = logging.getLogger(__name__)

# Активные стратегии (управляется через API)
_active_strategies = {
    "dca_accumulation": True,
    "breakout_volume": True,
    "whale_accumulation": True,
    "ema_crossover": True,
    "liquidation_hunt": True,
    "funding_arbitrage": True,
    "scalping_volume": True,
}


def toggle_strategy(name: str, active: bool):
    """Включить/выключить стратегию"""
    if name in _active_strategies:
        _active_strategies[name] = active
        logger.info(f"Стратегия {name}: {'включена' if active else 'выключена'}")


def get_strategy_states() -> dict:
    """Статус всех стратегий"""
    return dict(_active_strategies)


def _get_ind(market_data: dict, symbol: str, tf: str) -> Optional[dict]:
    """Получить индикаторы символа на таймфрейме"""
    return market_data.get(symbol, {}).get("indicators", {}).get(tf)


def _get_last_candles(market_data: dict, symbol: str, tf: str) -> list:
    """Последние свечи символа"""
    return market_data.get(symbol, {}).get("ohlcv", {}).get(tf, [])


def _get_current_price(market_data: dict, symbol: str) -> float:
    """Текущая цена инструмента"""
    return market_data.get(symbol, {}).get("ticker", {}).get("price", 0)


# ─── СПОТ СТРАТЕГИИ ────────────────────────────────────────────────

def _strategy_dca_accumulation(market_data: dict, symbol: str) -> Optional[dict]:
    """
    DCA Accumulation — накопление при перепроданности.
    Условия: RSI14 на 1D < 35 + цена в ±2% от EMA200 + объём ratio > 1.3
    """
    if not _active_strategies.get("dca_accumulation"):
        return None

    ind_1d = _get_ind(market_data, symbol, "D")
    if not ind_1d:
        return None

    price = _get_current_price(market_data, symbol)
    if not price:
        return None

    rsi = ind_1d.get("rsi14", 50)
    ema200 = ind_1d.get("ema200", 0)
    vol_ratio = ind_1d.get("volume_ratio", 1)
    atr = ind_1d.get("atr14", 0)

    if rsi < 35 and ema200 > 0 and abs(price - ema200) / ema200 < 0.02 and vol_ratio > 1.3:
        return {
            "strategy_name": "dca_accumulation",
            "symbol": symbol,
            "direction": "long",
            "market_type": "spot",
            "timeframe": "D",
            "atr": atr,
            "params": {"rsi": rsi, "ema200": ema200, "vol_ratio": vol_ratio},
        }
    return None


def _strategy_breakout_volume(market_data: dict, symbol: str) -> Optional[dict]:
    """
    Breakout Volume — пробой уровня сопротивления с объёмом.
    Условия: свеча 4H закрылась выше resistance + объём > 2x среднего + EMA20 > EMA50
    """
    if not _active_strategies.get("breakout_volume"):
        return None

    ind_4h = _get_ind(market_data, symbol, "240")
    candles_4h = _get_last_candles(market_data, symbol, "240")
    if not ind_4h or len(candles_4h) < 21:
        return None

    last_candle = candles_4h[-1]
    resistance_levels = ind_4h.get("resistance", [])
    vol_ratio = ind_4h.get("volume_ratio", 1)
    ema20 = ind_4h.get("ema20", 0)
    ema50 = ind_4h.get("ema50", 0)
    atr = ind_4h.get("atr14", 0)

    # Ищем пробой: свеча открылась ниже сопротивления и закрылась выше
    broken_resistance = None
    for level in resistance_levels:
        if last_candle["open"] < level < last_candle["close"]:
            broken_resistance = level
            break

    if broken_resistance and vol_ratio > 2.0 and ema20 > ema50:
        return {
            "strategy_name": "breakout_volume",
            "symbol": symbol,
            "direction": "long",
            "market_type": "spot",
            "timeframe": "240",
            "atr": atr,
            "params": {
                "broken_level": broken_resistance,
                "vol_ratio": vol_ratio,
                "ema20": ema20,
                "ema50": ema50,
            },
        }
    return None


def _strategy_whale_accumulation(market_data: dict, symbol: str) -> Optional[dict]:
    """
    Whale Accumulation — вход вместе с крупными покупателями.
    Условия: buy_pressure китов > $1M за 2ч + цена > EMA50 + бычий тренд EMA на 1D
    """
    if not _active_strategies.get("whale_accumulation"):
        return None

    ind_1d = _get_ind(market_data, symbol, "D")
    if not ind_1d:
        return None

    whale = get_whale_pressure(symbol, hours=2)
    if whale["buy_pressure"] <= 1_000_000:
        return None

    price = _get_current_price(market_data, symbol)
    if not price:
        return None

    ema50 = ind_1d.get("ema50", 0)
    ema20 = ind_1d.get("ema20", 0)
    ema200 = ind_1d.get("ema200", 0)
    atr = ind_1d.get("atr14", 0)

    if price > ema50 and ema20 > ema50 > ema200:
        return {
            "strategy_name": "whale_accumulation",
            "symbol": symbol,
            "direction": "long",
            "market_type": "spot",
            "timeframe": "D",
            "atr": atr,
            "params": {
                "whale_buy": whale["buy_pressure"],
                "ema_trend": f"{ema20:.2f}>{ema50:.2f}>{ema200:.2f}",
            },
        }
    return None


# ─── ФЬЮЧЕРС СТРАТЕГИИ ─────────────────────────────────────────────

def _strategy_ema_crossover(market_data: dict, symbol: str) -> Optional[dict]:
    """
    EMA Crossover — пересечение EMA20/EMA50 на 4H с подтверждением MACD.
    Лонг: EMA20 пересекла EMA50 снизу вверх + MACD > 0 + RSI 40-65
    Шорт: EMA20 пересекла EMA50 сверху вниз + MACD < 0 + RSI 35-60
    Leverage: 3x
    """
    if not _active_strategies.get("ema_crossover"):
        return None

    candles_4h = _get_last_candles(market_data, symbol, "240")
    if len(candles_4h) < 52:
        return None

    curr_closes = [c["close"] for c in candles_4h]
    prev_closes = curr_closes[:-1]   # Серия без последнего бара — EMA предыдущего периода

    curr_ema20 = _calc_ema(curr_closes, 20)
    curr_ema50 = _calc_ema(curr_closes, 50)
    prev_ema20 = _calc_ema(prev_closes, 20)
    prev_ema50 = _calc_ema(prev_closes, 50)

    ind_4h = _get_ind(market_data, symbol, "240")
    if not ind_4h:
        return None

    macd_hist = ind_4h.get("macd", {}).get("histogram", 0)
    rsi = ind_4h.get("rsi14", 50)
    atr = ind_4h.get("atr14", 0)

    direction = None
    # Лонг: EMA20 пересекла EMA50 снизу (было ниже, стало выше)
    if prev_ema20 < prev_ema50 and curr_ema20 > curr_ema50 and macd_hist > 0 and 40 <= rsi <= 65:
        direction = "long"
    # Шорт: EMA20 пересекла EMA50 сверху (было выше, стало ниже)
    elif prev_ema20 > prev_ema50 and curr_ema20 < curr_ema50 and macd_hist < 0 and 35 <= rsi <= 60:
        direction = "short"

    if direction:
        return {
            "strategy_name": "ema_crossover",
            "symbol": symbol,
            "direction": direction,
            "market_type": "futures",
            "leverage": 3,
            "timeframe": "240",
            "atr": atr,
            "params": {
                "ema20": curr_ema20,
                "ema50": curr_ema50,
                "prev_ema20": prev_ema20,
                "prev_ema50": prev_ema50,
                "macd_hist": macd_hist,
                "rsi": rsi,
            },
        }
    return None


def _strategy_funding_arbitrage(market_data: dict, symbol: str) -> Optional[dict]:
    """
    Funding Arbitrage — торговля против экстремального финансирования.
    funding > +0.15% → шорт (переплачивают лонги, будут закрываться)
    funding < -0.15% → лонг (переплачивают шорты)
    Leverage: 2x
    """
    if not _active_strategies.get("funding_arbitrage"):
        return None

    ticker = market_data.get(symbol, {}).get("ticker", {})
    funding_rate = ticker.get("funding_rate", 0)

    ind_1h = _get_ind(market_data, symbol, "60")
    atr = ind_1h.get("atr14", 0) if ind_1h else 0

    direction = None
    if funding_rate > 0.0015:      # > +0.15%
        direction = "short"
    elif funding_rate < -0.0015:   # < -0.15%
        direction = "long"

    if direction:
        return {
            "strategy_name": "funding_arbitrage",
            "symbol": symbol,
            "direction": direction,
            "market_type": "futures",
            "leverage": 2,
            "timeframe": "60",
            "atr": atr,
            "params": {"funding_rate": funding_rate},
        }
    return None


def _strategy_scalping_volume(market_data: dict, symbol: str) -> Optional[dict]:
    """
    Scalping Volume — скальпинг на всплеске объёма с пробоем уровня.
    Условия: объём 5M > 3x среднего + пробой локального max/min + RSI 20-80
    Leverage: max 5x
    """
    if not _active_strategies.get("scalping_volume"):
        return None

    ind_5m = _get_ind(market_data, symbol, "5")
    candles_5m = _get_last_candles(market_data, symbol, "5")
    if not ind_5m or len(candles_5m) < 21:
        return None

    vol_ratio = ind_5m.get("volume_ratio", 1)
    rsi = ind_5m.get("rsi14", 50)
    resistance = ind_5m.get("resistance", [])
    support = ind_5m.get("support", [])
    atr = ind_5m.get("atr14", 0)
    price = _get_current_price(market_data, symbol)

    if vol_ratio < 3.0 or not (20 <= rsi <= 80) or not price:
        return None

    # Пробой локального максимума — лонг
    direction = None
    if resistance and price > resistance[0]:
        direction = "long"
    # Пробой локального минимума — шорт
    elif support and price < support[0]:
        direction = "short"

    if direction:
        return {
            "strategy_name": "scalping_volume",
            "symbol": symbol,
            "direction": direction,
            "market_type": "futures",
            "leverage": 5,
            "timeframe": "5",
            "atr": atr,
            "params": {"vol_ratio": vol_ratio, "rsi": rsi},
        }
    return None


def _get_liquidation_clusters(symbol: str, price: float, threshold_usd: float = 5_000_000) -> list:
    """
    Извлекает кластеры ликвидаций из кэша Coinglass.
    Возвращает список уровней с суммой ликвидаций выше порога.
    """
    clusters = []
    cached = _liquidations_cache.get("data", [])
    if not cached:
        return clusters

    # Ticker в формате Coinglass (BTC, ETH и т.д.)
    ticker = symbol.replace("USDT", "")

    for item in cached:
        if item.get("symbol", "").upper() != ticker.upper():
            continue
        # Coinglass возвращает данные с полями liqPrice, longQty, shortQty
        liq_price = float(item.get("liqPrice", 0))
        long_amount = float(item.get("longQty", 0)) * liq_price
        short_amount = float(item.get("shortQty", 0)) * liq_price

        if long_amount >= threshold_usd:
            clusters.append({"price": liq_price, "side": "long", "amount": long_amount})
        if short_amount >= threshold_usd:
            clusters.append({"price": liq_price, "side": "short", "amount": short_amount})

    return clusters


def _strategy_liquidation_hunt(market_data: dict, symbol: str) -> Optional[dict]:
    """
    Liquidation Hunt — вход перед кластером ликвидаций.
    Условия: кластер > $5M в пределах 1.5% от текущей цены.
    Входим ДО кластера — цель отскок после принудительного закрытия.

    Если данные Coinglass недоступны — используем ближайшие уровни
    поддержки/сопротивления как приближение кластеров.
    """
    if not _active_strategies.get("liquidation_hunt"):
        return None

    price = _get_current_price(market_data, symbol)
    if not price:
        return None

    ind_4h = _get_ind(market_data, symbol, "240")
    if not ind_4h:
        return None

    atr = ind_4h.get("atr14", 0)

    # Пробуем реальные данные ликвидаций из Coinglass
    clusters = _get_liquidation_clusters(symbol, price)
    if clusters:
        for cluster in clusters:
            cluster_price = cluster["price"]
            distance_pct = abs(price - cluster_price) / price * 100

            if distance_pct > 1.5:
                continue

            # Кластер лонг-ликвидаций ниже цены → цена падает к ним → шорт перед кластером,
            # потом разворот вверх после ликвидации. Входим в лонг (отскок) ниже кластера.
            if cluster["side"] == "long" and cluster_price < price:
                return {
                    "strategy_name": "liquidation_hunt",
                    "symbol": symbol,
                    "direction": "long",
                    "market_type": "futures",
                    "leverage": 3,
                    "timeframe": "240",
                    "atr": atr,
                    "params": {
                        "cluster_price": cluster_price,
                        "cluster_amount_usd": cluster["amount"],
                        "distance_pct": distance_pct,
                        "source": "coinglass",
                    },
                }
            # Кластер шорт-ликвидаций выше цены → входим в шорт (отскок вниз)
            if cluster["side"] == "short" and cluster_price > price:
                return {
                    "strategy_name": "liquidation_hunt",
                    "symbol": symbol,
                    "direction": "short",
                    "market_type": "futures",
                    "leverage": 3,
                    "timeframe": "240",
                    "atr": atr,
                    "params": {
                        "cluster_price": cluster_price,
                        "cluster_amount_usd": cluster["amount"],
                        "distance_pct": distance_pct,
                        "source": "coinglass",
                    },
                }

    # Фолбэк: используем уровни поддержки/сопротивления как приближение
    support = ind_4h.get("support", [])
    resistance = ind_4h.get("resistance", [])

    for level in support:
        distance_pct = abs(price - level) / price * 100
        if distance_pct <= 1.5 and price > level:
            return {
                "strategy_name": "liquidation_hunt",
                "symbol": symbol,
                "direction": "long",
                "market_type": "futures",
                "leverage": 3,
                "timeframe": "240",
                "atr": atr,
                "params": {
                    "cluster_price": level,
                    "distance_pct": distance_pct,
                    "source": "support_level",
                },
            }

    for level in resistance:
        distance_pct = abs(price - level) / price * 100
        if distance_pct <= 1.5 and price < level:
            return {
                "strategy_name": "liquidation_hunt",
                "symbol": symbol,
                "direction": "short",
                "market_type": "futures",
                "leverage": 3,
                "timeframe": "240",
                "atr": atr,
                "params": {
                    "cluster_price": level,
                    "distance_pct": distance_pct,
                    "source": "resistance_level",
                },
            }
    return None


def scan_all(market_data: dict) -> list:
    """
    Сканирование всех пар всеми стратегиями.
    Возвращает дедуплицированный список сигналов (один сигнал на символ+направление).
    """
    signals = []
    # Ключи кроме служебных
    symbols = [k for k in market_data.keys() if k not in ("fear_greed",)]

    spot_strategies = [
        _strategy_dca_accumulation,
        _strategy_breakout_volume,
        _strategy_whale_accumulation,
    ]
    futures_strategies = [
        _strategy_ema_crossover,
        _strategy_funding_arbitrage,
        _strategy_scalping_volume,
        _strategy_liquidation_hunt,
    ]

    # Ключ дедупликации: (symbol, direction, market_type)
    seen: set = set()

    for symbol in symbols:
        for strategy_fn in spot_strategies + futures_strategies:
            try:
                signal = strategy_fn(market_data, symbol)
                if not signal:
                    continue

                dedup_key = (signal["symbol"], signal["direction"], signal["market_type"])
                if dedup_key in seen:
                    # Сигнал уже есть — добавляем стратегию в подтверждающие
                    for existing in signals:
                        if (existing["symbol"], existing["direction"], existing["market_type"]) == dedup_key:
                            existing.setdefault("confirming_strategies", []).append(signal["strategy_name"])
                    continue

                seen.add(dedup_key)
                signals.append(signal)
                logger.info(
                    f"Сигнал: {signal['strategy_name']} {symbol} {signal['direction']} "
                    f"({signal['market_type']})"
                )
            except Exception as e:
                logger.error(f"Ошибка стратегии {strategy_fn.__name__} {symbol}: {e}")

    return signals
