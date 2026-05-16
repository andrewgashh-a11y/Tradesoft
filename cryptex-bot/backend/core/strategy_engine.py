"""Движок стратегий — сканирует рынок и возвращает торговые сигналы"""
import logging
from typing import Optional
from core.whale_tracker import get_whale_pressure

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


# ─── СПОТ СТРАТЕГИИ ────────────────────────────────────────────────

def _strategy_dca_accumulation(market_data: dict, symbol: str) -> Optional[dict]:
    """DCA Accumulation — накопление при перепроданности"""
    if not _active_strategies.get("dca_accumulation"):
        return None

    ind_1d = _get_ind(market_data, symbol, "D")
    if not ind_1d:
        return None

    price = market_data.get(symbol, {}).get("ticker", {}).get("price", 0)
    rsi = ind_1d.get("rsi14", 50)
    ema200 = ind_1d.get("ema200", 0)
    vol_ratio = ind_1d.get("volume_ratio", 1)

    if rsi < 35 and ema200 > 0 and abs(price - ema200) / ema200 < 0.02 and vol_ratio > 1.3:
        return {
            "strategy_name": "dca_accumulation",
            "symbol": symbol,
            "direction": "long",
            "market_type": "spot",
            "timeframe": "D",
            "params": {"rsi": rsi, "ema200": ema200, "vol_ratio": vol_ratio},
        }
    return None


def _strategy_breakout_volume(market_data: dict, symbol: str) -> Optional[dict]:
    """Breakout Volume — пробой сопротивления с объёмом"""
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

    # Проверяем пробой ближайшего сопротивления
    broken_resistance = None
    for level in resistance_levels:
        if last_candle["close"] > level and last_candle["open"] < level:
            broken_resistance = level
            break

    if broken_resistance and vol_ratio > 2.0 and ema20 > ema50:
        return {
            "strategy_name": "breakout_volume",
            "symbol": symbol,
            "direction": "long",
            "market_type": "spot",
            "timeframe": "240",
            "params": {"broken_level": broken_resistance, "vol_ratio": vol_ratio, "ema20": ema20, "ema50": ema50},
        }
    return None


def _strategy_whale_accumulation(market_data: dict, symbol: str) -> Optional[dict]:
    """Whale Accumulation — следуем за китами"""
    if not _active_strategies.get("whale_accumulation"):
        return None

    ind_1d = _get_ind(market_data, symbol, "D")
    if not ind_1d:
        return None

    whale = get_whale_pressure(symbol, hours=2)
    if whale["buy_pressure"] <= 1_000_000:
        return None

    price = market_data.get(symbol, {}).get("ticker", {}).get("price", 0)
    ema50 = ind_1d.get("ema50", 0)
    ema20 = ind_1d.get("ema20", 0)
    ema200 = ind_1d.get("ema200", 0)

    if price > ema50 and ema20 > ema50 > ema200:
        return {
            "strategy_name": "whale_accumulation",
            "symbol": symbol,
            "direction": "long",
            "market_type": "spot",
            "timeframe": "D",
            "params": {"whale_buy": whale["buy_pressure"], "ema_trend": f"{ema20:.2f}>{ema50:.2f}>{ema200:.2f}"},
        }
    return None


# ─── ФЬЮЧЕРС СТРАТЕГИИ ─────────────────────────────────────────────

def _strategy_ema_crossover(market_data: dict, symbol: str) -> Optional[dict]:
    """EMA Crossover — пересечение EMA20 и EMA50 на 4H"""
    if not _active_strategies.get("ema_crossover"):
        return None

    candles_4h = _get_last_candles(market_data, symbol, "240")
    if len(candles_4h) < 52:
        return None

    # Текущий и предыдущий бар
    curr_closes = [c["close"] for c in candles_4h]
    prev_closes = curr_closes[:-1]

    from core.data_collector import _calc_ema, _calc_rsi
    curr_ema20 = _calc_ema(curr_closes, 20)
    curr_ema50 = _calc_ema(curr_closes, 50)
    prev_ema20 = _calc_ema(prev_closes, 20)
    prev_ema50 = _calc_ema(prev_closes, 50)

    ind_4h = _get_ind(market_data, symbol, "240")
    macd_hist = ind_4h.get("macd", {}).get("histogram", 0) if ind_4h else 0
    rsi = ind_4h.get("rsi14", 50) if ind_4h else 50

    direction = None
    # Лонг: EMA20 пересекла EMA50 снизу
    if prev_ema20 < prev_ema50 and curr_ema20 > curr_ema50 and macd_hist > 0 and 40 <= rsi <= 65:
        direction = "long"
    # Шорт: EMA20 пересекла EMA50 сверху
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
            "params": {"ema20": curr_ema20, "ema50": curr_ema50, "macd_hist": macd_hist, "rsi": rsi},
        }
    return None


def _strategy_funding_arbitrage(market_data: dict, symbol: str) -> Optional[dict]:
    """Funding Arbitrage — торговля против экстремального финдинга"""
    if not _active_strategies.get("funding_arbitrage"):
        return None

    ticker = market_data.get(symbol, {}).get("ticker", {})
    funding_rate = ticker.get("funding_rate", 0)

    direction = None
    if funding_rate > 0.0015:    # > +0.15%
        direction = "short"
    elif funding_rate < -0.0015:  # < -0.15%
        direction = "long"

    if direction:
        return {
            "strategy_name": "funding_arbitrage",
            "symbol": symbol,
            "direction": direction,
            "market_type": "futures",
            "leverage": 2,
            "timeframe": "60",
            "params": {"funding_rate": funding_rate},
        }
    return None


def _strategy_scalping_volume(market_data: dict, symbol: str) -> Optional[dict]:
    """Scalping Volume — скальпинг на всплеске объёма"""
    if not _active_strategies.get("scalping_volume"):
        return None

    ind_5m = _get_ind(market_data, symbol, "5")
    candles_5m = _get_last_candles(market_data, symbol, "5")
    if not ind_5m or len(candles_5m) < 3:
        return None

    vol_ratio = ind_5m.get("volume_ratio", 1)
    rsi = ind_5m.get("rsi14", 50)
    resistance = ind_5m.get("resistance", [])
    support = ind_5m.get("support", [])
    price = market_data.get(symbol, {}).get("ticker", {}).get("price", 0)

    if vol_ratio < 3.0 or not (20 <= rsi <= 80):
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
            "params": {"vol_ratio": vol_ratio, "rsi": rsi},
        }
    return None


def _strategy_liquidation_hunt(market_data: dict, symbol: str) -> Optional[dict]:
    """Liquidation Hunt — вход перед кластером ликвидаций"""
    if not _active_strategies.get("liquidation_hunt"):
        return None

    # Базовая реализация (данные ликвидаций из кэша data_collector)
    ind_4h = _get_ind(market_data, symbol, "240")
    if not ind_4h:
        return None

    price = market_data.get(symbol, {}).get("ticker", {}).get("price", 0)
    support = ind_4h.get("support", [])
    resistance = ind_4h.get("resistance", [])

    # Ищем ближайший кластер в пределах 1.5%
    for level in support:
        if abs(price - level) / price < 0.015 and price > level:
            return {
                "strategy_name": "liquidation_hunt",
                "symbol": symbol,
                "direction": "long",
                "market_type": "futures",
                "leverage": 3,
                "timeframe": "240",
                "params": {"cluster_level": level, "distance_pct": abs(price - level) / price * 100},
            }
    for level in resistance:
        if abs(price - level) / price < 0.015 and price < level:
            return {
                "strategy_name": "liquidation_hunt",
                "symbol": symbol,
                "direction": "short",
                "market_type": "futures",
                "leverage": 3,
                "timeframe": "240",
                "params": {"cluster_level": level, "distance_pct": abs(price - level) / price * 100},
            }
    return None


def scan_all(market_data: dict) -> list:
    """Сканирование всех пар всеми стратегиями — возвращает список сигналов"""
    signals = []
    symbols = [k for k in market_data.keys() if k != "fear_greed"]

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

    for symbol in symbols:
        for strategy_fn in spot_strategies + futures_strategies:
            try:
                signal = strategy_fn(market_data, symbol)
                if signal:
                    signals.append(signal)
                    logger.info(f"Сигнал: {signal['strategy_name']} {symbol} {signal['direction']}")
            except Exception as e:
                logger.error(f"Ошибка стратегии {strategy_fn.__name__} {symbol}: {e}")

    return signals
