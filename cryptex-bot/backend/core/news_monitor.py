"""Мониторинг новостей через CryptoPanic и анализ тональности через OpenRouter"""
import aiohttp
import json
import logging
from datetime import datetime
from typing import Optional
from config import settings
from database.db import get_session
from database.models import NewsEvent

logger = logging.getLogger(__name__)

# Кэш последних новостей
_news_cache: list = []
_processed_urls: set = set()


async def fetch_cryptopanic_news() -> list:
    """Загрузка новостей с CryptoPanic API"""
    if not settings.CRYPTOPANIC_API_KEY:
        logger.warning("CRYPTOPANIC_API_KEY не задан")
        return []

    url = "https://cryptopanic.com/api/v1/posts/"
    params = {
        "auth_token": settings.CRYPTOPANIC_API_KEY,
        "kind": "news",
        "public": "true",
        "filter": "important",
        "currencies": "BTC,ETH,SOL,BNB",
    }
    try:
        async with aiohttp.ClientSession() as session:
            async with session.get(url, params=params, timeout=aiohttp.ClientTimeout(total=15)) as resp:
                data = await resp.json()
                return data.get("results", [])
    except Exception as e:
        logger.error(f"Ошибка CryptoPanic: {e}")
        return []


async def fetch_rss_news() -> list:
    """Загрузка новостей из RSS CoinDesk и Decrypt"""
    feeds = [
        "https://www.coindesk.com/arc/outboundfeeds/rss/",
        "https://decrypt.co/feed",
    ]
    news_items = []
    try:
        async with aiohttp.ClientSession() as session:
            for feed_url in feeds:
                try:
                    async with session.get(feed_url, timeout=aiohttp.ClientTimeout(total=10)) as resp:
                        text = await resp.text()
                        # Простой парсинг RSS без lxml
                        import re
                        titles = re.findall(r"<title><!\[CDATA\[(.*?)\]\]></title>", text)
                        links = re.findall(r"<link>(https?://.*?)</link>", text)
                        for title, link in zip(titles[1:], links[1:]):  # skip feed title
                            news_items.append({"title": title, "url": link, "source": feed_url})
                except Exception as e:
                    logger.warning(f"Ошибка RSS {feed_url}: {e}")
    except Exception as e:
        logger.error(f"Ошибка загрузки RSS: {e}")
    return news_items


async def analyze_news_sentiment(title: str) -> dict:
    """Анализ тональности новости через OpenRouter DeepSeek V3"""
    if not settings.OPENROUTER_API_KEY:
        return {"sentiment": "neutral", "impact_score": 1, "symbols_affected": [], "summary": title}

    prompt = (
        f'Оцени новость для крипторынка. Верни только JSON без markdown:\n'
        f'{{"sentiment":"bullish|bearish|neutral","impact_score":1-10,'
        f'"symbols_affected":["тикеры"],"summary":"строка"}}\n\nНовость: {title}'
    )

    payload = {
        "model": "deepseek/deepseek-chat:free",
        "messages": [{"role": "user", "content": prompt}],
        "max_tokens": 200,
        "temperature": 0.1,
    }
    headers = {
        "Authorization": f"Bearer {settings.OPENROUTER_API_KEY}",
        "Content-Type": "application/json",
    }

    try:
        async with aiohttp.ClientSession() as session:
            async with session.post(
                settings.OPENROUTER_URL,
                json=payload,
                headers=headers,
                timeout=aiohttp.ClientTimeout(total=30),
            ) as resp:
                data = await resp.json()
                content = data["choices"][0]["message"]["content"].strip()
                # Убираем возможные markdown-обёртки
                if content.startswith("```"):
                    content = content.split("```")[1]
                    if content.startswith("json"):
                        content = content[4:]
                result = json.loads(content)
                return result
    except Exception as e:
        logger.error(f"Ошибка анализа новости: {e}")
        return {"sentiment": "neutral", "impact_score": 1, "symbols_affected": [], "summary": title}


async def process_new_news():
    """Обрабатывает новые новости и сохраняет в БД"""
    global _news_cache

    # Загружаем из обоих источников
    cp_news = await fetch_cryptopanic_news()
    rss_news = await fetch_rss_news()

    all_news = []
    for item in cp_news:
        url = item.get("url", "")
        title = item.get("title", "")
        source = item.get("source", {}).get("title", "CryptoPanic")
        if url and url not in _processed_urls:
            all_news.append({"title": title, "url": url, "source": source})

    for item in rss_news:
        url = item.get("url", "")
        if url and url not in _processed_urls:
            all_news.append(item)

    if not all_news:
        logger.info("Новых новостей нет")
        return

    session = await get_session()
    try:
        for news_item in all_news[:20]:  # Ограничиваем количество за раз
            title = news_item["title"]
            url = news_item.get("url", "")
            source = news_item.get("source", "")

            # Анализ тональности
            sentiment_data = await analyze_news_sentiment(title)

            event = NewsEvent(
                title=title,
                source=source,
                sentiment=sentiment_data.get("sentiment", "neutral"),
                impact_score=float(sentiment_data.get("impact_score", 1)),
                symbols_affected=json.dumps(sentiment_data.get("symbols_affected", [])),
                url=url,
                processed=True,
            )
            session.add(event)
            _processed_urls.add(url)

            # Обновляем кэш
            _news_cache.append({
                "timestamp": datetime.utcnow().isoformat(),
                "title": title,
                "source": source,
                "sentiment": sentiment_data.get("sentiment", "neutral"),
                "impact_score": float(sentiment_data.get("impact_score", 1)),
                "symbols_affected": sentiment_data.get("symbols_affected", []),
                "summary": sentiment_data.get("summary", ""),
            })

        await session.commit()
        # Оставляем последние 100 новостей в кэше
        _news_cache = _news_cache[-100:]
        logger.info(f"Обработано новостей: {len(all_news)}")
    except Exception as e:
        await session.rollback()
        logger.error(f"Ошибка сохранения новостей: {e}")
    finally:
        await session.close()


def get_recent_news(limit: int = 10) -> list:
    """Возвращает последние новости из кэша"""
    return _news_cache[-limit:]


def get_news_sentiment_for_symbol(symbol: str) -> dict:
    """Суммарный сентимент по символу из последних новостей"""
    recent = _news_cache[-20:]
    ticker = symbol.replace("USDT", "")
    scores = {"bullish": 0, "bearish": 0, "neutral": 0}
    max_impact = 0

    for news in recent:
        affected = news.get("symbols_affected", [])
        if ticker in affected or not affected:
            s = news.get("sentiment", "neutral")
            scores[s] = scores.get(s, 0) + 1
            max_impact = max(max_impact, news.get("impact_score", 0))

    total = sum(scores.values()) or 1
    dominant = max(scores, key=scores.get)
    return {"sentiment": dominant, "max_impact": max_impact, "distribution": scores}
