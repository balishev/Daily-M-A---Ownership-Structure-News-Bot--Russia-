import argparse
import asyncio
import os
import sys
from contextlib import nullcontext
from datetime import timedelta

try:
    from dotenv import load_dotenv
except ImportError:  # pragma: no cover
    load_dotenv = None

from ma_bot.analyzer import analyze_items
from ma_bot.config import load_config
from ma_bot.db import Database
from ma_bot.dedupe import dedupe_items, make_id
from ma_bot.digest import build_digest
from ma_bot.gigachat import GigaChatClient
from ma_bot.logger import get_logger, setup_logging
from ma_bot.lock import LockAcquisitionError, global_lock
from ma_bot.prefilter import load_keywords, prefilter_items
from ma_bot.rss import collect_news
from ma_bot.scheduler import run_scheduler
from ma_bot.telegram import send_messages
from ma_bot.telegram_bot import run_bot
from ma_bot.time_utils import MSK, get_day_bounds, get_target_date

logger = get_logger(__name__)


def maybe_lock(config, command_name: str):
    """
    Контекстный менеджер для блокировки, если она включена в конфигурации.
    """
    lock_cfg = config.get("lock", {})
    if not lock_cfg.get("enabled", True):
        # Блокировка отключена – пустой контекст
        from contextlib import nullcontext
        return nullcontext()
    
    lock_path = lock_cfg.get("path", "data/ma_bot.lock")
    timeout = lock_cfg.get("timeout_sec", 0.0)
    logger.debug("Используем блокировку для команды %s: %s", command_name, lock_path)
    return global_lock(lock_path=lock_path, timeout=timeout, raise_on_failure=True)


def build_arg_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Daily M&A / Ownership Structure News Bot")
    parser.add_argument("--config", help="Path to config.json", default=None)

    subparsers = parser.add_subparsers(dest="command", required=True)

    collect_parser = subparsers.add_parser("collect", help="Collect and analyze RSS")
    collect_parser.add_argument("--date", help="Target date (YYYY-MM-DD)")
    collect_parser.add_argument("--no-llm", action="store_true", help="Skip GigaChat analysis")

    digest_parser = subparsers.add_parser("digest", help="Build and send digest")
    digest_parser.add_argument("--date", help="Target date (YYYY-MM-DD)")
    digest_parser.add_argument("--no-send", action="store_true", help="Do not send to Telegram")

    full_parser = subparsers.add_parser("full", help="Collect + analyze + digest")
    full_parser.add_argument("--date", help="Target date (YYYY-MM-DD)")
    full_parser.add_argument("--no-llm", action="store_true", help="Skip GigaChat analysis")
    full_parser.add_argument("--no-send", action="store_true", help="Do not send to Telegram")

    subparsers.add_parser("listen", help="Listen for /test Telegram command")
    
    subparsers.add_parser("scheduler", help="Run built-in scheduler for periodic tasks")

    return parser


async def run_collect(args: argparse.Namespace, skip_lock: bool = False) -> None:
    config = load_config(args.config)
    setup_logging(config.get("logging"))

    lock_context = maybe_lock(config, "collect") if not skip_lock else nullcontext()
    with lock_context:
        db = Database(config["db"]["path"], config.get("database", {}))
        db.init_schema()

        target_date = get_target_date(args.date, tz=MSK)
        start, end = get_day_bounds(target_date, tz=MSK)

        items = await collect_news(config["rss_feeds"], start, end, config["http"]["timeout_sec"])

        existing_titles = db.fetch_raw_titles_in_window(start - timedelta(hours=24), end + timedelta(hours=24))
        items = dedupe_items(items, existing_titles)

        for item in items:
            item.id = make_id(item.title, item.url, item.published_at)

        inserted = db.insert_raw_news(items)
        logger.info("Inserted %d raw news items", inserted)

        if args.no_llm:
            return

        keywords = load_keywords(config["keywords_path"])
        filtered = prefilter_items(items, keywords) if config["prefilter"].get("enabled", True) else items

        client = GigaChatClient(
            api_base=config["gigachat"]["api_base"],
            api_key=os.getenv("GIGACHAT_API_KEY"),
            auth_key=os.getenv("GIGACHAT_AUTH_KEY"),
            scope=os.getenv("GIGACHAT_SCOPE"),
            oauth_url=os.getenv("GIGACHAT_OAUTH_URL") or config["gigachat"].get("oauth_url"),
            model=config["gigachat"]["model"],
            temperature=config["gigachat"]["temperature"],
            max_tokens=config["gigachat"]["max_tokens"],
            timeout_sec=config["gigachat"]["timeout_sec"],
            verify_ssl=config["gigachat"].get("verify_ssl", True),
        )

        scored = await analyze_items(
            filtered,
            client,
            min_score=config["digest"]["min_score"],
            max_items_per_request=config["gigachat"]["max_items_per_request"],
            use_simplified=config["gigachat"].get("use_simplified", False),
        )

        inserted_scored = db.insert_scored_news(scored)
        logger.info("Inserted %d scored news items", inserted_scored)


async def run_digest(args: argparse.Namespace, skip_lock: bool = False) -> None:
    config = load_config(args.config)
    setup_logging(config.get("logging"))

    lock_context = maybe_lock(config, "digest") if not skip_lock else nullcontext()
    with lock_context:
        db = Database(config["db"]["path"], config.get("database", {}))
        db.init_schema()

        target_date = get_target_date(args.date, tz=MSK)
        start, end = get_day_bounds(target_date, tz=MSK)

        records = db.fetch_scored_in_window(start, end)
        records = [r for r in records if r.get("score", 0) >= 50]

        digest_messages = build_digest(
            records,
            target_date,
            min_score=config["digest"]["min_score"],
            high_score_threshold=config["digest"]["high_score_threshold"],
            include_early_signals=config["digest"]["include_early_signals"],
        )

        if args.no_send:
            for part in digest_messages:
                print(part)
            return

        token = os.getenv("TELEGRAM_BOT_TOKEN")
        chat_id = os.getenv("TELEGRAM_CHAT_ID")

        await send_messages(
            token=token,
            chat_id=chat_id,
            messages=digest_messages,
            parse_mode=config["telegram"]["parse_mode"],
            disable_preview=config["telegram"].get("disable_preview", True),
        )


async def run_full(args: argparse.Namespace) -> None:
    await run_collect(args)
    await run_digest(args)


def main() -> None:
    if load_dotenv:
        load_dotenv()
    parser = build_arg_parser()
    args = parser.parse_args()

    if args.command == "collect":
        asyncio.run(run_collect(args))
    elif args.command == "digest":
        asyncio.run(run_digest(args))
    elif args.command == "full":
        asyncio.run(run_full(args))
    elif args.command == "listen":
        asyncio.run(run_bot(args.config))
    elif args.command == "scheduler":
        run_scheduler(args.config)


if __name__ == "__main__":
    main()
