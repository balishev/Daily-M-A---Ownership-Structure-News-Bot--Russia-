from __future__ import annotations

import aiohttp
from typing import List

from .logger import get_logger
from .retry import retry_async

logger = get_logger(__name__)

MD_SPECIAL = "\\_*[]()"


def escape_markdown(text: str) -> str:
    escaped = []
    for ch in text:
        if ch in MD_SPECIAL:
            escaped.append("\\" + ch)
        else:
            escaped.append(ch)
    return "".join(escaped)


def split_message(text: str, limit: int = 4096) -> List[str]:
    if len(text) <= limit:
        return [text]

    parts: List[str] = []
    current: List[str] = []
    current_len = 0

    for line in text.splitlines(keepends=True):
        if current_len + len(line) > limit and current:
            parts.append("".join(current))
            current = [line]
            current_len = len(line)
        else:
            current.append(line)
            current_len += len(line)

    if current:
        parts.append("".join(current))

    return parts


@retry_async(max_attempts=3, base_delay=1.0, max_delay=30.0, exponential=2.0)
async def send_messages(
    token: str,
    chat_id: str,
    messages: List[str],
    parse_mode: str = "Markdown",
    disable_preview: bool = True,
) -> None:
    if not token or not chat_id:
        logger.warning("Telegram credentials are missing; skipping send")
        return

    url = f"https://api.telegram.org/bot{token}/sendMessage"
    async with aiohttp.ClientSession() as session:
        for message in messages:
            payload = {
                "chat_id": chat_id,
                "text": message,
                "parse_mode": parse_mode,
                "disable_web_page_preview": disable_preview,
            }
            async with session.post(url, json=payload) as response:
                if response.status >= 400:
                    body = await response.text()
                    logger.error("Telegram send failed: %s", body)
                    response.raise_for_status()
