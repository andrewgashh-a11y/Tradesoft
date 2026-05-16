"""Бэктестер — прогон стратегий на исторических данных"""
import aiohttp
import asyncio
import logging
from datetime import datetime, timedelta
from typing import Optional
from config import settings
from core.data_collector import _calculate_indicators
from core.strategy_engine import scan_all
from trading.risk_manager import check_all_rules

logger = logging.getLogger(__name__)

# Хранилище задач бэктеста
_backtest_tasks: dict = {}


async def fetch_historical_ohlcv(symbol: str, interval: str, days: int) -> list:
    """Загрузка исторических свечей с Bybit"""
    limit = min(days * 24 * 60 // int(interval) if interval.isdigit() else days, 1000)
    url = "https://api.bybit.com/v5/market/kline"
    all_candles = []
    end_time = None

    async with aiohttp.ClientSession() as session:
        for _ in range(10):  # Максимум 10 страниц
            params = {
                "category": "linear",
                "symbol": symbol,
                "interval": interval,
                "limit": 1000,
            }
            if end_time:
                params["end"] = end_time

            try:
                async with session.get(url, params=params, timeout=aiohttp.ClientTimeout(total=15)) as resp:
                    data = await resp.json()
                    if data.get("retCode") != 0:
                        break
                    candles = data["result"]["list"]
                    if not candles:
                        break

                    for row in candles:
                        all_candles.append({
                            "timestamp": int(row[0]),
                            "open": float(row[1]),
                            "high": float(row[2]),
                            "low": float(row[3]),
                            "close": float(row[4]),
                            "volume": float(row[5]),
                        })
                    end_time = candles[-1][0]

                    # Проверяем достигли ли нужной глубины
                    oldest = datetime.utcfromtimestamp(int(candles[-1][0]) / 1000)
                    if datetime.utcnow() - oldest >= timedelta(days=days):
                        break
            except Exception as e:
                logger.error(f"Ошибка загрузки истории {symbol}: {e}")
                break

    # Сортируем по времени
    all_candles.sort(key=lambda x: x["timestamp"])

    # Фильтруем по нужному периоду
    cutoff = int((datetime.utcnow() - timedelta(days=days)).timestamp() * 1000)
    return [c for c in all_candles if c["timestamp"] >= cutoff]


def _simulate_trade(entry_price: float, stop_loss: float, take_profit: float,
                    direction: str, candles: list, start_idx: int) -> dict:
    """Побарная симуляция сделки без look-ahead bias"""
    for i in range(start_idx, len(candles)):
        candle = candles[i]

        if direction == "long":
            # Проверка SL
            if candle["low"] <= stop_loss:
                pnl_pct = (stop_loss - entry_price) / entry_price * 100
                return {"result": "stop_loss", "exit_price": stop_loss,
                        "pnl_pct": pnl_pct, "close_idx": i}
            # Проверка TP
            if candle["high"] >= take_profit:
                pnl_pct = (take_profit - entry_price) / entry_price * 100
                return {"result": "take_profit", "exit_price": take_profit,
                        "pnl_pct": pnl_pct, "close_idx": i}
        else:  # short
            if candle["high"] >= stop_loss:
                pnl_pct = (entry_price - stop_loss) / entry_price * 100
                return {"result": "stop_loss", "exit_price": stop_loss,
                        "pnl_pct": pnl_pct, "close_idx": i}
            if candle["low"] <= take_profit:
                pnl_pct = (entry_price - take_profit) / entry_price * 100
                return {"result": "take_profit", "exit_price": take_profit,
                        "pnl_pct": pnl_pct, "close_idx": i}

    # Закрываем по последней цене
    last = candles[-1]["close"]
    if direction == "long":
        pnl_pct = (last - entry_price) / entry_price * 100
    else:
        pnl_pct = (entry_price - last) / entry_price * 100
    return {"result": "manual", "exit_price": last, "pnl_pct": pnl_pct, "close_idx": len(candles) - 1}


async def run_backtest(task_id: str, symbol: str, days: int, strategies: list):
    """Запуск бэктеста (вызывается в фоне)"""
    _backtest_tasks[task_id] = {"status": "running", "progress": 0}

    try:
        # Загружаем исторические данные для всех таймфреймов
        candles_4h = await fetch_historical_ohlcv(symbol, "240", days)
        candles_1d = await fetch_historical_ohlcv(symbol, "D", days)
        candles_1h = await fetch_historical_ohlcv(symbol, "60", days)
        candles_5m = await fetch_historical_ohlcv(symbol, "5", days)

        if not candles_4h:
            _backtest_tasks[task_id] = {"status": "error", "message": "Нет исторических данных"}
            return

        trades = []
        balance = 1000.0   # Начальный баланс для бэктеста
        equity_curve = [{"date": datetime.utcnow().isoformat(), "balance": balance}]

        warmup = 200   # Баров для прогрева индикаторов

        for i in range(warmup, len(candles_4h)):
            # Строим рыночный контекст для бара (без look-ahead)
            window = candles_4h[:i + 1]
            indicators = _calculate_indicators(window)

            market_data = {
                symbol: {
                    "ticker": {"price": candles_4h[i]["close"], "funding_rate": 0, "oi": 0},
                    "ohlcv": {
                        "240": window[-300:],
                        "D": candles_1d[:i // 6 + 1] if candles_1d else [],
                        "60": candles_1h[:i * 4 + 1] if candles_1h else [],
                        "5": candles_5m[:i * 48 + 1] if candles_5m else [],
                    },
                    "indicators": {"240": indicators},
                }
            }

            signals = scan_all(market_data)
            # Фильтруем по выбранным стратегиям
            if strategies:
                signals = [s for s in signals if s["strategy_name"] in strategies]

            if not signals:
                continue

            signal = signals[0]
            entry = candles_4h[i]["close"]

            # Простой SL/TP на основе ATR
            atr = indicators.get("atr14", entry * 0.02)
            if signal["direction"] == "long":
                sl = entry - atr * 1.5
                tp = entry + atr * 3.0
            else:
                sl = entry + atr * 1.5
                tp = entry - atr * 3.0

            signal["entry_price"] = entry
            signal["stop_loss"] = sl
            signal["take_profit"] = tp

            # Проверка risk_manager
            portfolio = {"balance": balance, "open_trades": [t for t in trades if t.get("status") == "open"]}
            risk = check_all_rules(signal, portfolio)
            if not risk["allowed"]:
                continue

            # Симуляция сделки
            trade_result = _simulate_trade(entry, sl, tp, signal["direction"], candles_4h, i + 1)
            pnl = risk["size_usdt"] * trade_result["pnl_pct"] / 100
            balance += pnl

            trades.append({
                "symbol": symbol,
                "strategy": signal["strategy_name"],
                "direction": signal["direction"],
                "entry": entry,
                "exit": trade_result["exit_price"],
                "pnl_pct": round(trade_result["pnl_pct"], 2),
                "pnl_usdt": round(pnl, 2),
                "result": trade_result["result"],
                "open_date": datetime.utcfromtimestamp(candles_4h[i]["timestamp"] / 1000).isoformat(),
                "close_date": datetime.utcfromtimestamp(candles_4h[trade_result["close_idx"]]["timestamp"] / 1000).isoformat(),
                "status": "closed",
            })
            equity_curve.append({
                "date": datetime.utcfromtimestamp(candles_4h[i]["timestamp"] / 1000).isoformat(),
                "balance": round(balance, 2),
            })

            _backtest_tasks[task_id]["progress"] = int(i / len(candles_4h) * 100)

        # Итоговая статистика
        total = len(trades)
        wins = sum(1 for t in trades if t["pnl_usdt"] > 0)
        win_rate = wins / total * 100 if total else 0
        total_gain = sum(t["pnl_usdt"] for t in trades if t["pnl_usdt"] > 0)
        total_loss = abs(sum(t["pnl_usdt"] for t in trades if t["pnl_usdt"] < 0))
        pf = total_gain / total_loss if total_loss > 0 else 0

        _backtest_tasks[task_id] = {
            "status": "completed",
            "progress": 100,
            "stats": {
                "total_trades": total,
                "win_rate": round(win_rate, 2),
                "profit_factor": round(pf, 2),
                "total_pnl": round(balance - 1000, 2),
                "total_pnl_pct": round((balance - 1000) / 10, 2),
                "max_drawdown": round(min((e["balance"] - 1000 for e in equity_curve), default=0), 2),
            },
            "trades": trades[-100:],   # Последние 100 сделок
            "equity_curve": equity_curve,
        }
        logger.info(f"Бэктест {task_id} завершён: {total} сделок, WR={win_rate:.1f}%")

    except Exception as e:
        logger.error(f"Ошибка бэктеста {task_id}: {e}")
        _backtest_tasks[task_id] = {"status": "error", "message": str(e)}


def get_task_status(task_id: str) -> Optional[dict]:
    """Статус задачи бэктеста"""
    return _backtest_tasks.get(task_id)


def get_all_results() -> list:
    """Все завершённые результаты"""
    return [
        {"task_id": tid, **data}
        for tid, data in _backtest_tasks.items()
        if data.get("status") == "completed"
    ]
