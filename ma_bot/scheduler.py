"""
Встроенный планировщик для периодического выполнения сбора новостей и отправки дайджеста.

Использует APScheduler для запуска задач по расписанию, указанному в конфигурации.
"""
import asyncio
import logging
import signal
import sys
from datetime import datetime, timedelta
from typing import Any, Dict

from apscheduler.schedulers.asyncio import AsyncIOScheduler
from apscheduler.triggers.cron import CronTrigger
from apscheduler.triggers.interval import IntervalTrigger

from .config import load_config
from .health import start_healthcheck
from .logger import get_logger
from .lock import global_lock
from .time_utils import now_moscow
from .backup import run_backup_from_config

logger = get_logger(__name__)


class Scheduler:
    """Планировщик задач для сбора новостей и отправки дайджеста."""

    def __init__(self, config_path: str = None) -> None:
        self.config = load_config(config_path)
        self.scheduler = AsyncIOScheduler(
            job_defaults={"coalesce": True, "max_instances": 1},
            timezone=self.config.get("scheduler", {}).get("timezone", "Europe/Moscow"),
        )
        self._lock_enabled = self.config.get("lock", {}).get("enabled", True)

    def _create_lock_context(self, command_name: str):
        """Создаёт контекст блокировки (или nullcontext)."""
        if self._lock_enabled:
            return global_lock(
                self.config.get("lock", {}).get("path", "data/ma_bot.lock"),
                timeout_sec=self.config.get("lock", {}).get("timeout_sec", 0.0),
                command_name=command_name,
            )
        from contextlib import nullcontext

        return nullcontext()

    async def _run_collect(self) -> None:
        """Выполняет сбор новостей."""
        from . import ma_bot

        logger.info("Scheduled collect started")
        try:
            with self._create_lock_context("collect"):
                # Имитируем вызов run_collect без аргументов
                import argparse

                parser = argparse.ArgumentParser()
                parser.add_argument("--config", default=None)
                args = parser.parse_args([])
                if self.config:
                    args.config = None  # конфиг уже загружен
                await ma_bot.run_collect(args, skip_lock=True)
                logger.info("Scheduled collect completed")
        except Exception as e:
            logger.error("Scheduled collect failed: %s", e, exc_info=True)

    async def _run_digest(self) -> None:
        """Выполняет отправку дайджеста."""
        from . import ma_bot

        logger.info("Scheduled digest started")
        try:
            with self._create_lock_context("digest"):
                import argparse

                parser = argparse.ArgumentParser()
                parser.add_argument("--config", default=None)
                args = parser.parse_args([])
                await ma_bot.run_digest(args, skip_lock=True)
                logger.info("Scheduled digest completed")
        except Exception as e:
            logger.error("Scheduled digest failed: %s", e, exc_info=True)

    async def _run_backup(self) -> None:
        """Выполняет резервное копирование базы данных."""
        logger.info("Scheduled backup started")
        try:
            with self._create_lock_context("backup"):
                # run_backup_from_config - синхронная функция
                import asyncio
                from .backup import run_backup_from_config
                # Запускаем в отдельном потоке, чтобы не блокировать event loop
                result = await asyncio.to_thread(run_backup_from_config, self.config)
                if result:
                    logger.info("Scheduled backup completed: %s", result)
                else:
                    logger.warning("Scheduled backup produced no backup (maybe disabled)")
        except Exception as e:
            logger.error("Scheduled backup failed: %s", e, exc_info=True)

    def add_jobs(self) -> None:
        """Добавляет задачи в планировщик на основе конфигурации."""
        scheduler_config = self.config.get("scheduler", {})
        if not scheduler_config.get("enabled", False):
            logger.warning("Scheduler is disabled in config, no jobs will be added")
            return

        # Сбор новостей
        collect_interval = scheduler_config.get("collect_interval_hours", 6)
        if collect_interval > 0:
            trigger = IntervalTrigger(hours=collect_interval)
            self.scheduler.add_job(
                self._run_collect,
                trigger,
                id="collect",
                name="Collect news",
                replace_existing=True,
                misfire_grace_time=300,
            )
            logger.info(
                "Added collect job every %d hours (interval trigger)", collect_interval
            )
        else:
            logger.warning("Collect interval is zero or negative, job not added")

        # Дайджест
        digest_interval = scheduler_config.get("digest_interval_hours", 24)
        if digest_interval > 0:
            trigger = IntervalTrigger(hours=digest_interval)
            self.scheduler.add_job(
                self._run_digest,
                trigger,
                id="digest",
                name="Send digest",
                replace_existing=True,
                misfire_grace_time=300,
            )
            logger.info(
                "Added digest job every %d hours (interval trigger)", digest_interval
            )
        else:
            logger.warning("Digest interval is zero or negative, job not added")

        # Также можно добавить CRON-задачи, если указаны в конфиге
        cron_collect = scheduler_config.get("cron_collect")
        if cron_collect:
            try:
                trigger = CronTrigger.from_crontab(cron_collect)
                self.scheduler.add_job(
                    self._run_collect,
                    trigger,
                    id="collect_cron",
                    name="Collect news (cron)",
                    replace_existing=True,
                )
                logger.info("Added collect cron job: %s", cron_collect)
            except Exception as e:
                logger.error("Failed to parse cron_collect '%s': %s", cron_collect, e)

        cron_digest = scheduler_config.get("cron_digest")
        if cron_digest:
            try:
                trigger = CronTrigger.from_crontab(cron_digest)
                self.scheduler.add_job(
                    self._run_digest,
                    trigger,
                    id="digest_cron",
                    name="Send digest (cron)",
                    replace_existing=True,
                )
                logger.info("Added digest cron job: %s", cron_digest)
            except Exception as e:
                logger.error("Failed to parse cron_digest '%s': %s", cron_digest, e)

        # Резервное копирование базы данных (CRON-задача)
        backup_config = self.config.get("backup", {})
        if backup_config.get("enabled", False):
            cron_expr = backup_config.get("cron")
            if cron_expr:
                try:
                    trigger = CronTrigger.from_crontab(cron_expr)
                    self.scheduler.add_job(
                        self._run_backup,
                        trigger,
                        id="backup",
                        name="Database backup",
                        replace_existing=True,
                        misfire_grace_time=600,
                    )
                    logger.info("Added backup cron job: %s", cron_expr)
                except Exception as e:
                    logger.error("Failed to parse backup cron '%s': %s", cron_expr, e)
            else:
                logger.warning("Backup enabled but no cron expression provided")
        else:
            logger.debug("Backup disabled in config, skipping job")

    def start(self) -> None:
        """Запускает планировщик и блокирует поток."""
        # Запуск health-check сервера, если включено в конфигурации
        health_server = start_healthcheck(self.config)
        
        if not self.scheduler.get_jobs():
            logger.warning("No jobs scheduled; scheduler will do nothing")
        self.scheduler.start()
        logger.info("Scheduler started with %d job(s)", len(self.scheduler.get_jobs()))

        # Регистрация обработчиков остановки
        def shutdown(signum, frame):
            logger.info("Received signal %d, shutting down scheduler", signum)
            self.scheduler.shutdown()
            if health_server:
                health_server.stop()
            sys.exit(0)

        signal.signal(signal.SIGINT, shutdown)
        signal.signal(signal.SIGTERM, shutdown)

        try:
            # Бесконечный цикл, пока планировщик работает
            asyncio.get_event_loop().run_forever()
        except (KeyboardInterrupt, SystemExit):
            logger.info("Scheduler stopped by user")
            self.scheduler.shutdown()
            if health_server:
                health_server.stop()


def run_scheduler(config_path: str = None) -> None:
    """Точка входа для запуска планировщика."""
    scheduler = Scheduler(config_path)
    scheduler.add_jobs()
    scheduler.start()


if __name__ == "__main__":
    # Для прямого запуска: python -m ma_bot.scheduler
    run_scheduler()