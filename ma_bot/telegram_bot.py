import asyncio
import json
import os
from dataclasses import dataclass
from datetime import timedelta
from typing import Any, Dict, Optional

import aiohttp

from .analyzer import analyze_items
from .config import load_config
from .db import Database
from .dedupe import dedupe_items, make_id
from .digest import build_digest
from .gigachat import GigaChatClient
from .logger import get_logger, setup_logging
from .prefilter import load_keywords, prefilter_items
from .rss import collect_news
from .telegram import send_messages
from .time_utils import MSK, get_day_bounds, get_target_date

logger = get_logger(__name__)


@dataclass
class BotConfig:
    token: str
    allowed_chat_id: Optional[str]
    polling_timeout_sec: int
    polling_sleep_sec: int
    offset_path: str


def _load_offset(path: str) -> int:
    try:
        with open(path, "r", encoding="utf-8") as handle:
            return int(handle.read().strip() or 0)
    except (FileNotFoundError, ValueError):
        return 0


def _save_offset(path: str, offset: int) -> None:
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    with open(path, "w", encoding="utf-8") as handle:
        handle.write(str(offset))


def _extract_command(text: str) -> Optional[str]:
    if not text:
        return None
    token = text.strip().split()[0]
    if not token.startswith("/"):
        return None
    command = token[1:]
    if "@" in command:
        command = command.split("@", 1)[0]
    return command


class TelegramCommandBot:
    def __init__(self, bot_config: BotConfig, db_path: str, config_path: Optional[str] = None) -> None:
        self.bot_config = bot_config
        self.config = load_config(config_path)
        self.db = Database(db_path, self.config.get("database", {}))
        self.db.init_schema()

    async def run(self) -> None:
        if not self.bot_config.token:
            logger.error("TELEGRAM_BOT_TOKEN is not set; cannot start bot")
            return

        offset = _load_offset(self.bot_config.offset_path)
        logger.info("Starting Telegram long poll with offset %s", offset)

        url = f"https://api.telegram.org/bot{self.bot_config.token}/getUpdates"

        async with aiohttp.ClientSession() as session:
            while True:
                try:
                    params = {
                        "timeout": self.bot_config.polling_timeout_sec,
                        "offset": offset,
                        "allowed_updates": json.dumps(["message", "edited_message"]),
                    }
                    async with session.get(url, params=params, timeout=self.bot_config.polling_timeout_sec + 5) as response:
                        response.raise_for_status()
                        payload = await response.json()

                    for update in payload.get("result", []):
                        update_id = update.get("update_id")
                        if update_id is None:
                            continue
                        offset = update_id + 1
                        await self._handle_update(update)

                    _save_offset(self.bot_config.offset_path, offset)
                except asyncio.CancelledError:
                    raise
                except Exception as exc:
                    logger.warning("Telegram polling error: %s", exc)

                await asyncio.sleep(self.bot_config.polling_sleep_sec)

    async def _handle_update(self, update: Dict[str, Any]) -> None:
        message = update.get("message") or update.get("edited_message")
        if not message:
            return

        text = message.get("text") or ""
        command = _extract_command(text)
        if command not in {"test", "test_yesterday", "test_month"}:
            return

        chat = message.get("chat") or {}
        chat_id = str(chat.get("id", ""))
        if not chat_id:
            return

        if self.bot_config.allowed_chat_id and chat_id != self.bot_config.allowed_chat_id:
            logger.info("Ignored /test from unauthorized chat %s", chat_id)
            return

        if command == "test_month":
            await self._run_month_pipeline(chat_id)
            logger.info("/test_month digest sent to chat %s", chat_id)
        else:
            target_date = get_target_date(None, tz=MSK)
            await self._run_pipeline_and_send(chat_id, target_date)
            logger.info("/test digest sent to chat %s", chat_id)

    async def _run_pipeline_and_send(self, chat_id: str, target_date) -> None:
        start, end = get_day_bounds(target_date, tz=MSK)
        await self._run_range_pipeline_and_send(chat_id, start, end, target_date=target_date)

    async def _run_month_pipeline(self, chat_id: str) -> None:
        today = get_target_date(None, tz=MSK) + timedelta(days=1)
        end_date = today - timedelta(days=1)
        start_date = end_date - timedelta(days=29)
        start = get_day_bounds(start_date, tz=MSK)[0]
        end = get_day_bounds(end_date, tz=MSK)[1]
        title = f"📊 M&A / Структура владения — сводка за 30 дней ({start_date.strftime('%d.%m.%Y')}–{end_date.strftime('%d.%m.%Y')})"
        await self._run_range_pipeline_and_send(chat_id, start, end, title_override=title, target_date=end_date)

    async def _run_range_pipeline_and_send(
        self,
        chat_id: str,
        start,
        end,
        target_date,
        title_override: Optional[str] = None,
    ) -> None:
        items = await collect_news(self.config["rss_feeds"], start, end, self.config["http"]["timeout_sec"])

        existing_titles = self.db.fetch_raw_titles_in_window(start - timedelta(hours=24), end + timedelta(hours=24))
        items = dedupe_items(items, existing_titles)

        for item in items:
            item.id = make_id(item.title, item.url, item.published_at)

        inserted = self.db.insert_raw_news(items)
        logger.info("Inserted %d raw news items", inserted)

        to_score = self.db.fetch_raw_without_score(start, end)
        keywords = load_keywords(self.config["keywords_path"])
        filtered = (
            prefilter_items(to_score, keywords)
            if self.config["prefilter"].get("enabled", True)
            else to_score
        )

        client = GigaChatClient(
            api_base=self.config["gigachat"]["api_base"],
            api_key=os.getenv("GIGACHAT_API_KEY"),
            auth_key=os.getenv("GIGACHAT_AUTH_KEY"),
            scope=os.getenv("GIGACHAT_SCOPE"),
            oauth_url=os.getenv("GIGACHAT_OAUTH_URL") or self.config["gigachat"].get("oauth_url"),
            model=self.config["gigachat"]["model"],
            temperature=self.config["gigachat"]["temperature"],
            max_tokens=self.config["gigachat"]["max_tokens"],
            timeout_sec=self.config["gigachat"]["timeout_sec"],
            verify_ssl=self.config["gigachat"].get("verify_ssl", True),
        )

        scored = await analyze_items(
            filtered,
            client,
            min_score=self.config["digest"]["min_score"],
            max_items_per_request=self.config["gigachat"]["max_items_per_request"],
            use_simplified=self.config["gigachat"].get("use_simplified", True),
        )

        inserted_scored = self.db.insert_scored_news(scored)
        logger.info("Inserted %d scored news items", inserted_scored)

        records = self.db.fetch_scored_in_window(start, end)
        records = [r for r in records if r.get("score", 0) >= 50]

        digest_messages = build_digest(
            records,
            target_date,
            min_score=self.config["digest"]["min_score"],
            high_score_threshold=self.config["digest"]["high_score_threshold"],
            include_early_signals=self.config["digest"].get("include_early_signals", False),
            title_override=title_override,
        )

        await send_messages(
            token=self.bot_config.token,
            chat_id=chat_id,
            messages=digest_messages,
            parse_mode=self.config["telegram"]["parse_mode"],
            disable_preview=self.config["telegram"].get("disable_preview", True),
        )


def build_bot_config(config: Dict[str, Any]) -> BotConfig:
    return BotConfig(
        token=os.getenv("TELEGRAM_BOT_TOKEN", ""),
        allowed_chat_id=os.getenv("TELEGRAM_CHAT_ID"),
        polling_timeout_sec=int(config.get("telegram", {}).get("polling_timeout_sec", 30)),
        polling_sleep_sec=int(config.get("telegram", {}).get("polling_sleep_sec", 2)),
        offset_path=config.get("telegram", {}).get("offset_path", "data/telegram_offset.txt"),
    )


async def run_bot(config_path: Optional[str] = None) -> None:
    config = load_config(config_path)
    setup_logging(config.get("logging", {}))
    bot_config = build_bot_config(config)
    bot = TelegramCommandBot(bot_config, config["db"]["path"], config_path=config_path)
    await bot.run()
