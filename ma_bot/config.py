import json
import os
from copy import deepcopy
from pathlib import Path
from typing import Any, Dict

DEFAULT_CONFIG: Dict[str, Any] = {
    "rss_feeds": [
        {"name": "RBC", "url": "https://rssexport.rbc.ru/rbcnews/news/30/full.rss"},
        {"name": "Kommersant", "url": "https://www.kommersant.ru/RSS/news.xml"},
        {"name": "Interfax", "url": "https://www.interfax.ru/rss.asp"},
    ],
    "db": {
        "path": "data/ma_bot.sqlite3",
    },
    "keywords_path": "keywords.json",
    "prefilter": {
        "enabled": True,
    },
    "gigachat": {
        "api_base": "https://gigachat.devices.sberbank.ru",
        "oauth_url": "https://ngw.devices.sberbank.ru:9443/api/v2/oauth",
        "model": "GigaChat",
        "temperature": 0.1,
        "max_tokens": 4000,
        "timeout_sec": 60,
        "max_items_per_request": 20,
        "verify_ssl": False,
        "use_simplified": True,
    },
    "telegram": {
        "parse_mode": "Markdown",
        "disable_preview": True,
        "polling_timeout_sec": 30,
        "polling_sleep_sec": 2,
        "offset_path": "data/telegram_offset.txt",
    },
    "digest": {
        "min_score": 70,
        "high_score_threshold": 85,
        "include_early_signals": False,
    },
    "http": {
        "timeout_sec": 30,
    },
    "logging": {
        "level": "INFO",
    },
    "lock": {
        "path": "data/ma_bot.lock",
        "timeout_sec": 0.0,
        "enabled": True,
    },
    "retry": {
        "enabled": True,
        "max_attempts": 3,
        "base_delay": 1.0,
        "max_delay": 30.0,
        "exponential": 2.0,
    },
    "scheduler": {
        "enabled": False,
        "collect_interval_hours": 6,
        "digest_interval_hours": 24,
        "timezone": "Europe/Moscow",
    },
    "healthcheck": {
        "enabled": False,
        "port": 8080,
        "path": "/health",
        "bind_address": "0.0.0.0",
    },
    "backup": {
        "enabled": False,
        "dir": "data/backups",
        "cron": "0 2 * * *",
        "retention_days": 30,
        "compress": True,
    },
    "database": {
        "wal_mode": True,
        "journal_mode": "WAL",
        "cache_size": -2000,
        "synchronous": "NORMAL",
        "busy_timeout": 5000,
    },
}


ENV_OVERRIDES = {
    "DB_PATH": ("db", "path"),
    "KEYWORDS_PATH": ("keywords_path",),
    "MIN_SCORE_FOR_DIGEST": ("digest", "min_score"),
    "HIGH_SCORE_THRESHOLD": ("digest", "high_score_threshold"),
    "GIGACHAT_API_BASE": ("gigachat", "api_base"),
    "GIGACHAT_OAUTH_URL": ("gigachat", "oauth_url"),
    "GIGACHAT_MODEL": ("gigachat", "model"),
    "GIGACHAT_TEMPERATURE": ("gigachat", "temperature"),
    "GIGACHAT_MAX_TOKENS": ("gigachat", "max_tokens"),
    "GIGACHAT_TIMEOUT_SEC": ("gigachat", "timeout_sec"),
    "GIGACHAT_MAX_ITEMS_PER_REQUEST": ("gigachat", "max_items_per_request"),
    "GIGACHAT_VERIFY_SSL": ("gigachat", "verify_ssl"),
    "GIGACHAT_USE_SIMPLIFIED": ("gigachat", "use_simplified"),
    "TELEGRAM_PARSE_MODE": ("telegram", "parse_mode"),
    "TELEGRAM_DISABLE_PREVIEW": ("telegram", "disable_preview"),
    "LOG_LEVEL": ("logging", "level"),
    "LOCK_PATH": ("lock", "path"),
    "LOCK_TIMEOUT_SEC": ("lock", "timeout_sec"),
    "LOCK_ENABLED": ("lock", "enabled"),
    "RETRY_ENABLED": ("retry", "enabled"),
    "RETRY_MAX_ATTEMPTS": ("retry", "max_attempts"),
    "RETRY_BASE_DELAY": ("retry", "base_delay"),
    "RETRY_MAX_DELAY": ("retry", "max_delay"),
    "RETRY_EXPONENTIAL": ("retry", "exponential"),
    "SCHEDULER_ENABLED": ("scheduler", "enabled"),
    "SCHEDULER_COLLECT_INTERVAL_HOURS": ("scheduler", "collect_interval_hours"),
    "SCHEDULER_DIGEST_INTERVAL_HOURS": ("scheduler", "digest_interval_hours"),
    "SCHEDULER_TIMEZONE": ("scheduler", "timezone"),
    "HEALTHCHECK_ENABLED": ("healthcheck", "enabled"),
    "HEALTHCHECK_PORT": ("healthcheck", "port"),
    "HEALTHCHECK_PATH": ("healthcheck", "path"),
    "HEALTHCHECK_BIND_ADDRESS": ("healthcheck", "bind_address"),
    "BACKUP_ENABLED": ("backup", "enabled"),
    "BACKUP_DIR": ("backup", "dir"),
    "BACKUP_CRON": ("backup", "cron"),
    "BACKUP_RETENTION_DAYS": ("backup", "retention_days"),
    "BACKUP_COMPRESS": ("backup", "compress"),
    "DATABASE_WAL_MODE": ("database", "wal_mode"),
    "DATABASE_JOURNAL_MODE": ("database", "journal_mode"),
    "DATABASE_CACHE_SIZE": ("database", "cache_size"),
    "DATABASE_SYNCHRONOUS": ("database", "synchronous"),
    "DATABASE_BUSY_TIMEOUT": ("database", "busy_timeout"),
}


def deep_update(dst: Dict[str, Any], src: Dict[str, Any]) -> Dict[str, Any]:
    for key, value in src.items():
        if isinstance(value, dict) and isinstance(dst.get(key), dict):
            deep_update(dst[key], value)
        else:
            dst[key] = value
    return dst


def _coerce_value(value: str, target: Any) -> Any:
    if isinstance(target, bool):
        return value.strip().lower() in {"1", "true", "yes", "y", "on"}
    if isinstance(target, int):
        return int(value)
    if isinstance(target, float):
        return float(value)
    return value


def load_config(config_path: str | None = None) -> Dict[str, Any]:
    config = deepcopy(DEFAULT_CONFIG)
    path = Path(config_path) if config_path else Path(os.getenv("MA_BOT_CONFIG", "config.json"))

    if path.exists():
        with path.open("r", encoding="utf-8") as handle:
            file_config = json.load(handle)
        deep_update(config, file_config)

    for env_key, path_parts in ENV_OVERRIDES.items():
        if env_key not in os.environ:
            continue
        target = config
        for part in path_parts[:-1]:
            target = target[part]
        last = path_parts[-1]
        current = target.get(last)
        target[last] = _coerce_value(os.environ[env_key], current)

    config_dir = path.parent if path else Path.cwd()

    if "keywords_path" in config:
        config["keywords_path"] = str(_resolve_path(config["keywords_path"], config_dir))

    config["db"]["path"] = str(_resolve_path(config["db"]["path"], config_dir))

    return config


def _resolve_path(value: str, base_dir: Path) -> Path:
    path = Path(value)
    if path.is_absolute():
        return path
    return (base_dir / path).resolve()
