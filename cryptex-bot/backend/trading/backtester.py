"""Бэктестер — прогон стратегий на исторических данных без look-ahead bias"""
import aiohttp
import asyncio
import logging
from datetime import datetime, timedelta
from typing import Optional
from config import settings
from core.data_collector import _calculate_indicators
from core.strategy_engine import scan_all
from trading.risk_manager import check_all_rules, calc_sl_by_atr

logger = logging.getLogger(__name__)

# Хранилище задач
_backtest_tasks: dict = {}

# Начальный баланс для бэктеста
BACKTEST_START_BALANCE = 1000.0


async def fetch_historical_ohlcv(symbol: str, interval: str, days: int) -> list:
    """
    Загрузка исторических свечей с Bybit постранично.
    Возвращает отсортированный список свечей за указанный период.
    """
    url = "https://api.bybit.com/v5/market/kline"
    all_candles: list = []
    # Для дневного таймфрейма 1 бар = 1 день
    cutoff_ms = int((datetime.utcnow() - timedelta(days=days)).timestamp() * 1000)

    # Начинаем с текущего момента, идём назад
    end_ms: Optional[int] = None

    async with aiohttp.ClientSession() as session:
        for page in range(20):   # Максимум 20 страниц = 20 000 баров
            params = {
                "category": "linear",
                "symbol": symbol,
                "interval": interval,
                "limit": 1000,
            }
            if end_ms is not None:
                params["end"] = str(end_ms)

            try:
                async with session.get(url, params=params, timeout=aiohttp.ClientTimeout(total=20)) as resp:
                    data = await resp.json()
                    if data.get("retCode") != 0:
                        logger.warning(f"Bybit ошибка {symbol} {interval}: {data.get('retMsg')}")
                        break

                    raw = data["result"]["list"]
                    if not raw:
                        break

                    for row in raw:
                        ts = int(row[0])
                        if ts < cutoff_ms:
                            continue
                        all_candles.append({
                            "timestamp": ts,
                            "open": float(row[1]),
                            "high": float(row[2]),
                            "low": float(row[3]),
                            "close": float(row[4]),
                            "volume": float(row[5]),
                        })

                    # Oldest timestamp этой страницы
                    oldest_ts = int(raw[-1][0])
                    if oldest_ts <= cutoff_ms:
                        break   # Достигли нужной глубины

                    # Следующая страница — конец = oldest - 1ms
                    end_ms = oldest_ts - 1

            except Exception as e:
                logger.error(f"Ошибка загрузки истории {symbol} {interval}: {e}")
                break

    # Дедупликация и сортировка по времени (от старых к новым)
    seen = set()
    unique = []
    for c in all_candles:
        if c["timestamp"] not in seen:
            seen.add(c["timestamp"])
            unique.append(c)

    unique.sort(key=lambda x: x["timestamp"])
    return unique


def _simulate_trade(
    entry_price: float,
    stop_loss: float,
    take_profit: float,
    direction: str,
    candles: list,
    start_idx: int,
) -> dict:
    """
    Побарная симуляция одной сделки без look-ahead bias.
    Проверяет SL и TP в порядке: сначала SL (консервативно).
    """
    if start_idx >= len(candles):
        return {
            "result": "no_data",
            "exit_price": entry_price,
            "pnl_pct": 0,
            "close_idx": start_idx,
        }

    for i in range(start_idx, len(candles)):
        candle = candles[i]
        low, high = candle["low"], candle["high"]

        if direction == "long":
            # Сначала проверяем SL (pessimistic — в реальности порядок неизвестен)
            if low <= stop_loss:
                pnl_pct = (stop_loss - entry_price) / entry_price * 100
                return {"result": "stop_loss", "exit_price": stop_loss, "pnl_pct": pnl_pct, "close_idx": i}
            if high >= take_profit:
                pnl_pct = (take_profit - entry_price) / entry_price * 100
                return {"result": "take_profit", "exit_price": take_profit, "pnl_pct": pnl_pct, "close_idx": i}
        else:  # short
            if high >= stop_loss:
                pnl_pct = (entry_price - stop_loss) / entry_price * 100
                return {"result": "stop_loss", "exit_price": stop_loss, "pnl_pct": pnl_pct, "close_idx": i}
            if low <= take_profit:
                pnl_pct = (entry_price - take_profit) / entry_price * 100
                return {"result": "take_profit", "exit_price": take_profit, "pnl_pct": pnl_pct, "close_idx": i}

    # Позиция не закрыта — закрываем по последней цене
    last_price = candles[-1]["close"]
    if direction == "long":
        pnl_pct = (last_price - entry_price) / entry_price * 100
    else:
        pnl_pct = (entry_price - last_price) / entry_price * 100
    return {"result": "expired", "exit_price": last_price, "pnl_pct": pnl_pct, "close_idx": len(candles) - 1}


async def run_backtest(task_id: str, symbol: str, days: int, strategies: list):
    """Запуск бэктеста (вызывается в фоне через BackgroundTasks)"""
    _backtest_tasks[task_id] = {"status": "running", "progress": 0}

    try:
        logger.info(f"Бэктест {task_id}: {symbol} {days}д стратегии={strategies}")

        # Загружаем исторические данные параллельно
        candles_4h, candles_1d, candles_1h, candles_5m = await asyncio.gather(
            fetch_historical_ohlcv(symbol, "240", days + 60),  # +60 дней для прогрева
            fetch_historical_ohlcv(symbol, "D", days + 60),
            fetch_historical_ohlcv(symbol, "60", days + 30),
            fetch_historical_ohlcv(symbol, "5", days + 7),
        )

        if len(candles_4h) < 50:
            _backtest_tasks[task_id] = {
                "status": "error",
                "message": f"Недостаточно данных: {len(candles_4h)} баров 4H",
            }
            return

        trades: list = []
        balance = BACKTEST_START_BALANCE
        peak_balance = balance
        max_drawdown_usdt = 0.0
        equity_curve = [{"date": datetime.utcfromtimestamp(candles_4h[0]["timestamp"] / 1000).isoformat(), "balance": balance}]

        # Прогрев — нужно минимум 200 баров для индикаторов
        warmup = min(200, len(candles_4h) // 3)

        # Индексы для выравнивания таймфреймов
        bars_4h_total = len(candles_4h)

        for i in range(warmup, bars_4h_total):
            bar_ts = candles_4h[i]["timestamp"]
            bar_date = datetime.utcfromtimestamp(bar_ts / 1000)

            # Только свечи до текущего момента (no look-ahead bias)
            window_4h = candles_4h[:i + 1]
            indicators_4h = _calculate_indicators(window_4h)

            # Выравниваем другие таймфреймы по времени
            window_1d = [c for c in candles_1d if c["timestamp"] <= bar_ts]
            window_1h = [c for c in candles_1h if c["timestamp"] <= bar_ts][-200:]
            window_5m = [c for c in candles_5m if c["timestamp"] <= bar_ts][-200:]

            # Рассчитываем индикаторы только если достаточно баров
            indicators_1d = _calculate_indicators(window_1d) if len(window_1d) >= 20 else {}
            indicators_1h = _calculate_indicators(window_1h) if len(window_1h) >= 20 else {}
            indicators_5m = _calculate_indicators(window_5m) if len(window_5m) >= 20 else {}

            market_data = {
                symbol: {
                    "ticker": {
                        "price": candles_4h[i]["close"],
                        "funding_rate": 0,
                        "oi": 0,
                        "bid": candles_4h[i]["close"] * 0.9999,
                        "ask": candles_4h[i]["close"] * 1.0001,
                    },
                    "ohlcv": {
                        "240": window_4h[-300:],
                        "D": window_1d[-200:],
                        "60": window_1h,
                        "5": window_5m,
                    },
                    "indicators": {
                        "240": indicators_4h,
                        "D": indicators_1d,
                        "60": indicators_1h,
                        "5": indicators_5m,
                    },
                }
            }

            all_signals = scan_all(market_data)
            # Фильтруем по выбранным стратегиям
            if strategies:
                all_signals = [s for s in all_signals if s["strategy_name"] in strategies]

            if not all_signals:
                continue

            # Берём первый сигнал (дедупликация уже в scan_all)
            signal = all_signals[0]
            entry = candles_4h[i]["close"]
            if entry <= 0:
                continue

            atr = indicators_4h.get("atr14", entry * 0.02)
            timeframe = signal.get("timeframe", "240")

            # SL/TP по ATR из спецификации risk_manager
            sl = calc_sl_by_atr(entry, atr, signal["direction"], timeframe)
            # RR минимум 1:2 → TP на 3x ATR
            multiplier_map = {"1": 1.0, "5": 1.0, "60": 1.5, "240": 1.5, "D": 2.0}
            atr_mult = multiplier_map.get(timeframe, 1.5)
            if signal["direction"] == "long":
                tp = entry + atr * atr_mult * 2.0   # RR 1:2
            else:
                tp = entry - atr * atr_mult * 2.0

            # Проверяем корректность SL/TP
            if (signal["direction"] == "long" and (sl >= entry or tp <= entry)):
                continue
            if (signal["direction"] == "short" and (sl <= entry or tp >= entry)):
                continue

            signal["entry_price"] = entry
            signal["stop_loss"] = sl
            signal["take_profit"] = tp

            # Учёт открытых позиций для risk_manager
            open_sim_trades = [t for t in trades if t.get("sim_status") == "open"]
            portfolio = {
                "balance": balance,
                "open_trades": [
                    {
                        "symbol": t["symbol"],
                        "direction": t["direction"],
                        "market_type": t.get("market_type", "futures"),
                        "entry_price": t["entry"],
                        "status": "open",
                    }
                    for t in open_sim_trades
                ],
                "recent_closed": [],
            }

            risk = check_all_rules(signal, portfolio)
            if not risk["allowed"]:
                continue

            # Симулируем сделку на последующих барах
            trade_result = _simulate_trade(entry, sl, tp, signal["direction"], candles_4h, i + 1)

            # PnL с учётом плеча
            leverage = risk.get("leverage", 1)
            pnl_usdt = risk["size_usdt"] * trade_result["pnl_pct"] / 100 * leverage
            balance += pnl_usdt

            # Обновляем просадку
            peak_balance = max(peak_balance, balance)
            drawdown = (peak_balance - balance) / peak_balance * 100
            max_drawdown_usdt = max(max_drawdown_usdt, drawdown)

            close_ts = candles_4h[trade_result["close_idx"]]["timestamp"]

            trade_record = {
                "symbol": symbol,
                "strategy": signal["strategy_name"],
                "direction": signal["direction"],
                "market_type": signal.get("market_type", "futures"),
                "entry": round(entry, 6),
                "exit": round(trade_result["exit_price"], 6),
                "stop_loss": round(sl, 6),
                "take_profit": round(tp, 6),
                "leverage": leverage,
                "pnl_pct": round(trade_result["pnl_pct"] * leverage, 2),
                "pnl_usdt": round(pnl_usdt, 2),
                "result": trade_result["result"],
                "open_date": bar_date.isoformat(),
                "close_date": datetime.utcfromtimestamp(close_ts / 1000).isoformat(),
                "status": "closed",
                "sim_status": "closed",   # Для portfolio tracking внутри бэктеста
            }
            trades.append(trade_record)

            equity_curve.append({
                "date": bar_date.isoformat(),
                "balance": round(balance, 2),
            })

            # Прогресс
            _backtest_tasks[task_id]["progress"] = int(i / bars_4h_total * 100)

        # ─── Итоговая статистика ────────────────────────────────────
        total = len(trades)
        wins = sum(1 for t in trades if t["pnl_usdt"] > 0)
        win_rate = wins / total * 100 if total else 0.0
        total_gain = sum(t["pnl_usdt"] for t in trades if t["pnl_usdt"] > 0)
        total_loss = abs(sum(t["pnl_usdt"] for t in trades if t["pnl_usdt"] < 0))
        pf = round(total_gain / total_loss, 2) if total_loss > 0 else 0.0

        avg_win = total_gain / wins if wins else 0.0
        avg_loss = total_loss / (total - wins) if (total - wins) > 0 else 0.0

        _backtest_tasks[task_id] = {
            "status": "completed",
            "progress": 100,
            "symbol": symbol,
            "days": days,
            "stats": {
                "total_trades": total,
                "win_rate": round(win_rate, 2),
                "profit_factor": pf,
                "total_pnl": round(balance - BACKTEST_START_BALANCE, 2),
                "total_pnl_pct": round((balance - BACKTEST_START_BALANCE) / BACKTEST_START_BALANCE * 100, 2),
                "max_drawdown": round(max_drawdown_usdt, 2),
                "avg_win": round(avg_win, 2),
                "avg_loss": round(avg_loss, 2),
                "final_balance": round(balance, 2),
            },
            "trades": trades[-100:],
            "equity_curve": equity_curve,
        }
        logger.info(
            f"Бэктест {task_id} завершён: {total} сделок, "
            f"WR={win_rate:.1f}%, PF={pf:.2f}, PnL={balance - BACKTEST_START_BALANCE:+.2f}$"
        )

    except Exception as e:
        logger.error(f"Ошибка бэктеста {task_id}: {e}", exc_info=True)
        _backtest_tasks[task_id] = {"status": "error", "message": str(e)}


def get_task_status(task_id: str) -> Optional[dict]:
    """Статус задачи по task_id"""
    return _backtest_tasks.get(task_id)


def get_all_results() -> list:
    """Все завершённые результаты бэктестов"""
    return [
        {"task_id": tid, **data}
        for tid, data in _backtest_tasks.items()
        if data.get("status") == "completed"
    ]
