"""ИИ анализ рынка через OpenRouter DeepSeek R1"""
import aiohttp
import json
import re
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

Отвечай ТОЛЬКО валидным JSON без markdown и без пояснений:
{"decision":"long|short|no_trade","market_type":"spot|futures",
"symbol":"string","entry_price":0,"stop_loss":0,
"take_profit":0,"leverage":1,"size_percent":0,
"confidence":0,"strategy_name":"string",
"reasoning":"строка на русском 1-2 предложения",
"timeframe_confluence":"string","risk_reward_ratio":0}"""


def _extract_json(content: str) -> Optional[dict]:
    """
    Извлекает JSON из ответа модели.
    Обрабатывает случаи с markdown-блоками и текстом вокруг JSON.
    """
    content = content.strip()

    # Прямой парсинг если начинается с {
    if content.startswith("{"):
        try:
            return json.loads(content)
        except json.JSONDecodeError:
            pass

    # Ищем JSON через regex — первый блок {...}
    match = re.search(r"\{[^{}]*(?:\{[^{}]*\}[^{}]*)?\}", content, re.DOTALL)
    if match:
        try:
            return json.loads(match.group())
        except json.JSONDecodeError:
            pass

    # Пробуем вырезать из markdown-блока ```json ... ```
    code_match = re.search(r"```(?:json)?\s*(\{.*?\})\s*```", content, re.DOTALL)
    if code_match:
        try:
            return json.loads(code_match.group(1))
        except json.JSONDecodeError:
            pass

    return None


def _build_context(signals: list, market_data: dict, portfolio: dict) -> str:
    """Формирует контекстное сообщение для ИИ с полным контекстом рынка"""
    lines = []

    # ─── Сигналы стратегий ─────────────────────────────────────────
    lines.append("=== СИГНАЛЫ СТРАТЕГИЙ ===")
    for s in signals:
        confirming = s.get("confirming_strategies", [])
        confirm_str = f" [подтв: {', '.join(confirming)}]" if confirming else ""
        lines.append(
            f"- {s['strategy_name']}: {s['symbol']} {s['direction']} "
            f"({s['market_type']}, TF:{s['timeframe']}){confirm_str}"
        )

    # ─── Рыночные данные ───────────────────────────────────────────
    symbols_in_signals = list({s["symbol"] for s in signals})
    lines.append("\n=== РЫНОЧНЫЕ ДАННЫЕ ===")

    for symbol in symbols_in_signals:
        sym_data = market_data.get(symbol, {})
        ticker = sym_data.get("ticker", {})
        lines.append(
            f"\n{symbol}: цена={ticker.get('price')}, "
            f"OI={ticker.get('oi')}, funding={ticker.get('funding_rate')}, "
            f"bid={ticker.get('bid')}, ask={ticker.get('ask')}"
        )

        indicators = sym_data.get("indicators", {})
        for tf in ["5", "15", "60", "240", "D"]:
            ind = indicators.get(tf)
            if not ind:
                continue
            bb = ind.get("bollinger", {})
            support = ind.get("support", [])
            resistance = ind.get("resistance", [])
            patterns = ind.get("patterns", [])
            lines.append(
                f"  TF{tf}: EMA20={ind.get('ema20')}, EMA50={ind.get('ema50')}, "
                f"EMA200={ind.get('ema200')}, RSI={ind.get('rsi14')}, "
                f"MACD_h={ind.get('macd', {}).get('histogram')}, "
                f"ATR={ind.get('atr14')}, vol_ratio={ind.get('volume_ratio')}, "
                f"VWAP={ind.get('vwap')}"
            )
            if bb:
                lines.append(
                    f"    BB: upper={bb.get('upper')}, mid={bb.get('middle')}, lower={bb.get('lower')}"
                )
            if support:
                lines.append(f"    Поддержки: {[round(x, 2) for x in support]}")
            if resistance:
                lines.append(f"    Сопротивления: {[round(x, 2) for x in resistance]}")
            if patterns:
                lines.append(f"    Паттерны: {patterns}")

    # ─── Fear & Greed ─────────────────────────────────────────────
    fg = market_data.get("fear_greed", {})
    lines.append(f"\nFear&Greed: {fg.get('value')} ({fg.get('classification')})")

    # ─── Киты за последние 4 часа ──────────────────────────────────
    cutoff = datetime.utcnow() - timedelta(hours=4)
    whale_events = [
        e for e in get_cached_whale_events()
        if datetime.fromisoformat(e["timestamp"]) > cutoff
    ]
    lines.append(f"\n=== КИТЫ (последние 4ч) — {len(whale_events)} событий ===")
    for e in whale_events[:10]:
        lines.append(
            f"- {e['symbol']}: ${e['amount_usd']:,.0f} {e['direction']} "
            f"(impact={e['impact_score']}, {e.get('exchange_from','?')}→{e.get('exchange_to','?')})"
        )

    # ─── Новости ──────────────────────────────────────────────────
    news = get_recent_news(5)
    lines.append("\n=== НОВОСТИ (последние 5) ===")
    for n in news:
        symbols_str = ", ".join(n.get("symbols_affected", [])) or "рынок"
        lines.append(
            f"- [{n['sentiment'].upper()}|impact={n['impact_score']}] {n['title']} ({symbols_str})"
        )

    # ─── Портфель ─────────────────────────────────────────────────
    lines.append(f"\n=== ПОРТФЕЛЬ ===")
    lines.append(f"Баланс: ${portfolio.get('balance', 0):.2f}")
    open_positions = portfolio.get("open_trades", [])
    lines.append(f"Открытых позиций: {len(open_positions)}")
    for t in open_positions:
        lines.append(
            f"  {t.get('symbol')} {t.get('direction')} @ {t.get('entry_price')} "
            f"({t.get('market_type')})"
        )

    return "\n".join(lines)


async def analyze(signals: list, market_data: dict, portfolio: dict) -> Optional[dict]:
    """
    Отправляет запрос к OpenRouter DeepSeek R1 и возвращает торговое решение.
    Возвращает None при ошибке или если ИИ недоступен.
    """
    if not signals:
        logger.debug("Нет сигналов — ИИ не вызываем")
        return None

    if not settings.OPENROUTER_API_KEY:
        logger.warning("OPENROUTER_API_KEY не задан — ИИ пропускается")
        return None

    context = _build_context(signals, market_data, portfolio)

    payload = {
        "model": "deepseek/deepseek-r1:free",
        "messages": [
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": context},
        ],
        "max_tokens": 600,
        "temperature": 0.1,
    }
    headers = {
        "Authorization": f"Bearer {settings.OPENROUTER_API_KEY}",
        "Content-Type": "application/json",
        "HTTP-Referer": "https://cryptex-bot.local",
        "X-Title": "CRYPTEX Trading Bot",
    }

    raw_content = ""
    try:
        async with aiohttp.ClientSession() as session:
            async with session.post(
                settings.OPENROUTER_URL,
                json=payload,
                headers=headers,
                timeout=aiohttp.ClientTimeout(total=60),
            ) as resp:
                if resp.status != 200:
                    error_text = await resp.text()
                    logger.error(f"OpenRouter HTTP {resp.status}: {error_text[:200]}")
                    return None

                data = await resp.json()

                # Проверяем наличие ответа
                choices = data.get("choices", [])
                if not choices:
                    logger.error(f"OpenRouter вернул пустой choices: {data}")
                    return None

                raw_content = choices[0]["message"]["content"].strip()
                result = _extract_json(raw_content)

                if result is None:
                    logger.error(f"Не удалось извлечь JSON из ответа ИИ: {raw_content[:300]}")
                    await _log_analysis(
                        signals, context,
                        {"decision": "no_trade", "confidence": 0, "reasoning": "Ошибка парсинга JSON"},
                    )
                    return None

                # Валидация обязательных полей
                if "decision" not in result:
                    logger.error(f"В ответе ИИ нет поля 'decision': {result}")
                    return None

                await _log_analysis(signals, context, result)

                logger.info(
                    f"ИИ решение: {result.get('decision')} {result.get('symbol')} "
                    f"confidence={result.get('confidence')} RR={result.get('risk_reward_ratio')}"
                )
                return result

    except json.JSONDecodeError as e:
        logger.error(f"Ошибка парсинга JSON от ИИ: {e}. Контент: {raw_content[:300]}")
        await _log_analysis(
            signals, context,
            {"decision": "no_trade", "confidence": 0, "reasoning": f"Ошибка парсинга: {e}"},
        )
        return None
    except Exception as e:
        logger.error(f"Ошибка запроса к OpenRouter: {e}")
        return None


async def _log_analysis(signals: list, context: str, result: dict):
    """Сохраняет результат анализа в БД"""
    session = await get_session()
    try:
        symbols = list({s["symbol"] for s in signals})
        log = AIAnalysisLog(
            symbol=",".join(symbols),
            timeframe_data=context[:3000],
            whale_data="",
            news_data="",
            decision=result.get("decision", "no_trade"),
            confidence=float(result.get("confidence", 0)),
            reasoning=result.get("reasoning", ""),
        )
        session.add(log)
        await session.commit()
    except Exception as e:
        logger.error(f"Ошибка логирования анализа ИИ: {e}")
        await session.rollback()
    finally:
        await session.close()
