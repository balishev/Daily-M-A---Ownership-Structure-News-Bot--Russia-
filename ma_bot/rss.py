import asyncio
import hashlib
from datetime import datetime
from typing import Dict, List

import aiohttp
import feedparser

from .models import NewsItem
from .text_utils import strip_html, truncate
from .time_utils import MSK, parse_struct_time
from .logger import get_logger
from .retry import retry_async

logger = get_logger(__name__)


@retry_async(max_attempts=3, base_delay=1.0, max_delay=30.0, exponential=2.0)
async def fetch_feed(session: aiohttp.ClientSession, url: str, timeout: int) -> feedparser.FeedParserDict:
    headers = {"User-Agent": "ma-bot/1.0"}
    async with session.get(url, timeout=timeout, headers=headers) as response:
        response.raise_for_status()
        text = await response.text()
    return await asyncio.to_thread(feedparser.parse, text)


def _entry_published(entry) -> datetime | None:
    if getattr(entry, "published_parsed", None):
        return parse_struct_time(entry.published_parsed)
    if getattr(entry, "updated_parsed", None):
        return parse_struct_time(entry.updated_parsed)
    return None


def _entry_summary(entry) -> str:
    summary = entry.get("summary") or entry.get("description") or ""
    summary = strip_html(summary)
    return truncate(summary, 500)


def _entry_title(entry) -> str:
    return strip_html(entry.get("title", "").strip())


def _entry_url(entry) -> str:
    return entry.get("link", "").strip()


def _in_window(dt: datetime, start: datetime, end: datetime) -> bool:
    return start <= dt <= end


def _generate_id(title: str, url: str, published_at: datetime) -> str:
    """Генерирует уникальный ID на основе хэша SHA256."""
    base = f"{title}|{url}|{published_at.isoformat()}"
    return hashlib.sha256(base.encode("utf-8")).hexdigest()[:16]


async def collect_news(
    feeds: List[Dict[str, str]],
    start: datetime,
    end: datetime,
    timeout: int,
) -> List[NewsItem]:
    items: List[NewsItem] = []
    async with aiohttp.ClientSession() as session:
        tasks = [fetch_feed(session, feed["url"], timeout) for feed in feeds]
        results = await asyncio.gather(*tasks, return_exceptions=True)

    for feed, result in zip(feeds, results, strict=False):
        if isinstance(result, Exception):
            logger.warning("Failed to fetch %s: %s", feed["name"], result)
            continue
        for entry in result.entries:
            published = _entry_published(entry)
            if not published:
                continue
            published_msk = published.astimezone(MSK)
            if not _in_window(published_msk, start, end):
                continue
            title = _entry_title(entry)
            url = _entry_url(entry)
            if not title or not url:
                continue
            summary = _entry_summary(entry)
            items.append(
                NewsItem(
                    source=feed["name"],
                    title=title,
                    summary=summary,
                    url=url,
                    published_at=published_msk,
                    id=_generate_id(title, url, published_msk),
                )
            )
    logger.info("Collected %d news items from RSS", len(items))
    return items
