"""ИИ анализ рынка через OpenRouter DeepSeek R1"""
import aiohttp
import json
import logging
from datetime import datetime, timedelta
from typing import Optional
from config import settings
from core.whale_tracker import get_cached_whale_events
from core.news_monitor import get_recent_news
from database.db import get_session
from database.models import AIAnalysisLog

logger = logging.getLogger(__name__)

SYSTEM_PROMPT = """Ты профессиональный криптотрейдер (10 лет опыта).
Анализируй данные рынка, сигналы стратегий, китов, новости.
Найди точку входа или верни no_trade.

Правила:
- Минимум 2 таймфрейма подтверждают направление
- Киты не противоречат направлению
- Негативные новости impact>7 блокируют лонги
- Уверенность <65% = no_trade
- Фьючерсы: плечо макс x5, риск 1% депозита
- Спот: макс 15% депозита
- Минимум RR 1:2

Отвечай ТОЛЬКО валидным JSON без markdown:
{"decision":"long|short|no_trade","market_type":"spot|futures",
"symbol":"string","entry_price":0,"stop_loss":0,
"take_profit":0,"leverage":1,"size_percent":0,
"confidence":0,"strategy_name":"string",
"reasoning":"строка на русском 1-2 предложения",
"timeframe_confluence":"string","risk_reward_ratio":0}"""


def _build_context(signals: list, market_data: dict, portfolio: dict) -> str:
    """Формирует контекстное сообщение для ИИ"""
    lines = []

    # Сигналы стратегий
    lines.append("=== СИГНАЛЫ СТРАТЕГИЙ ===")
    for s in signals:
        lines.append(
            f"- {s['strategy_name']}: {s['symbol']} {s['direction']} "
            f"({s['market_type']}, TF:{s['timeframe']})"
        )

    # Рыночные данные по символам из сигналов
    symbols_in_signals = list({s["symbol"] for s in signals})
    lines.append("\n=== РЫНОЧНЫЕ ДАННЫЕ ===")
    for symbol in symbols_in_signals:
        sym_data = market_data.get(symbol, {})
        ticker = sym_data.get("ticker", {})
        lines.append(f"\n{symbol}: цена={ticker.get('price')}, "
                     f"OI={ticker.get('oi')}, "
                     f"funding={ticker.get('funding_rate')}")

        indicators = sym_data.get("indicators", {})
        for tf in ["5", "15", "60", "240", "D"]:
            ind = indicators.get(tf)
            if not ind:
                continue
            lines.append(
                f"  TF{tf}: EMA20={ind.get('ema20')}, EMA50={ind.get('ema50')}, "
                f"RSI={ind.get('rsi14')}, MACD_h={ind.get('macd', {}).get('histogram')}, "
                f"vol_ratio={ind.get('volume_ratio')}"
            )

    # Fear & Greed
    fg = market_data.get("fear_greed", {})
    lines.append(f"\nFear&Greed: {fg.get('value')} ({fg.get('classification')})")

    # События китов за 4 часа
    cutoff = datetime.utcnow() - timedelta(hours=4)
    whale_events = [e for e in get_cached_whale_events()
                    if datetime.fromisoformat(e["timestamp"]) > cutoff]
    lines.append(f"\n=== КИТЫ (последние 4ч) — {len(whale_events)} событий ===")
    for e in whale_events[:10]:
        lines.append(f"- {e['symbol']}: ${e['amount_usd']:,.0f} {e['direction']} (impact={e['impact_score']})")

    # Последние новости
    news = get_recent_news(5)
    lines.append("\n=== НОВОСТИ (последние 5) ===")
    for n in news:
        lines.append(f"- [{n['sentiment']}|{n['impact_score']}] {n['title']}")

    # Портфель
    lines.append(f"\n=== ПОРТФЕЛЬ ===")
    lines.append(f"Баланс: ${portfolio.get('balance', 0):.2f}")
    lines.append(f"Открытых позиций: {len(portfolio.get('open_trades', []))}")
    for t in portfolio.get("open_trades", []):
        lines.append(f"  {t.get('symbol')} {t.get('direction')} @ {t.get('entry_price')}")

    return "\n".join(lines)


async def analyze(signals: list, market_data: dict, portfolio: dict) -> Optional[dict]:
    """Отправляет запрос к OpenRouter и возвращает решение"""
    if not signals:
        logger.debug("Нет сигналов — ИИ не вызываем")
        return None

    if not settings.OPENROUTER_API_KEY:
        logger.warning("OPENROUTER_API_KEY не задан")
        return None

    context = _build_context(signals, market_data, portfolio)

    payload = {
        "model": "deepseek/deepseek-r1:free",
        "messages": [
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": context},
        ],
        "max_tokens": 500,
        "temperature": 0.1,
    }
    headers = {
        "Authorization": f"Bearer {settings.OPENROUTER_API_KEY}",
        "Content-Type": "application/json",
        "HTTP-Referer": "https://cryptex-bot.local",
    }

    try:
        async with aiohttp.ClientSession() as session:
            async with session.post(
                settings.OPENROUTER_URL,
                json=payload,
                headers=headers,
                timeout=aiohttp.ClientTimeout(total=60),
            ) as resp:
                data = await resp.json()
                content = data["choices"][0]["message"]["content"].strip()

                # Очищаем от markdown-обёртки
                if "```" in content:
                    content = content.split("```")[1]
                    if content.startswith("json"):
                        content = content[4:]

                result = json.loads(content)

                # Логируем запрос в БД
                await _log_analysis(signals, context, result)

                logger.info(f"ИИ решение: {result.get('decision')} {result.get('symbol')} "
                            f"confidence={result.get('confidence')}")
                return result

    except json.JSONDecodeError as e:
        logger.error(f"Ошибка парсинга JSON от ИИ: {e}")
        await _log_analysis(signals, context, {"decision": "no_trade", "confidence": 0, "reasoning": "Ошибка парсинга"})
        return None
    except Exception as e:
        logger.error(f"Ошибка запроса к ИИ: {e}")
        return None


async def _log_analysis(signals: list, context: str, result: dict):
    """Сохраняет результат анализа в БД"""
    session = await get_session()
    try:
        symbols = [s["symbol"] for s in signals]
        log = AIAnalysisLog(
            symbol=",".join(symbols),
            timeframe_data=context[:2000],   # Ограничиваем размер
            whale_data="",
            news_data="",
            decision=result.get("decision", "no_trade"),
            confidence=float(result.get("confidence", 0)),
            reasoning=result.get("reasoning", ""),
        )
        session.add(log)
        await session.commit()
    except Exception as e:
        logger.error(f"Ошибка логирования ИИ: {e}")
        await session.rollback()
    finally:
        await session.close()
