"""
Настройка логирования для production-среды.

Поддерживает:
- Ротацию лог-файлов (RotatingFileHandler)
- Опциональный JSON-формат для структурированных логов
- Консольный вывод с цветовой подсветкой (опционально)
- Конфигурацию через config.json
"""

import json
import logging
import logging.handlers
import os
import sys
from pathlib import Path
from typing import Any, Dict, Optional


class JSONFormatter(logging.Formatter):
    """Форматирует записи лога в виде JSON строк."""

    def format(self, record: logging.LogRecord) -> str:
        log_entry: Dict[str, Any] = {
            "timestamp": self.formatTime(record, self.datefmt),
            "level": record.levelname,
            "logger": record.name,
            "message": record.getMessage(),
        }
        if record.exc_info:
            log_entry["exception"] = self.formatException(record.exc_info)
        if hasattr(record, "extra"):
            log_entry.update(record.extra)
        return json.dumps(log_entry, ensure_ascii=False)


def setup_logging(config: Optional[Dict[str, Any]] = None) -> None:
    """
    Настраивает корневой логгер на основе конфигурации.

    :param config: словарь с секцией logging из конфигурации.
                   Если None, используется уровень INFO и вывод в консоль.
    """
    if config is None:
        config = {}

    level_name = config.get("level", "INFO")
    level = getattr(logging, level_name.upper(), logging.INFO)

    # Создаем корневой логгер и удаляем старые обработчики
    root_logger = logging.getLogger()
    root_logger.setLevel(level)
    for handler in root_logger.handlers[:]:
        root_logger.removeHandler(handler)

    handlers = []

    # Консольный вывод (всегда)
    console_handler = logging.StreamHandler(sys.stdout)
    console_formatter = logging.Formatter(
        fmt="%(asctime)s | %(levelname)s | %(name)s | %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
    )
    console_handler.setFormatter(console_formatter)
    handlers.append(console_handler)

    # Файловый вывод (если указан файл)
    log_file = config.get("file")
    if log_file:
        file_path = Path(log_file)
        file_path.parent.mkdir(parents=True, exist_ok=True)
        max_bytes = int(config.get("max_bytes", 10 * 1024 * 1024))  # по умолчанию 10 МБ
        backup_count = int(config.get("backup_count", 5))
        file_handler = logging.handlers.RotatingFileHandler(
            filename=file_path,
            maxBytes=max_bytes,
            backupCount=backup_count,
            encoding="utf-8",
        )
        if config.get("json_format", False):
            file_formatter = JSONFormatter()
        else:
            file_formatter = logging.Formatter(
                fmt="%(asctime)s | %(levelname)s | %(name)s | %(message)s",
                datefmt="%Y-%m-%d %H:%M:%S",
            )
        file_handler.setFormatter(file_formatter)
        handlers.append(file_handler)

    # Добавляем все обработчики
    for handler in handlers:
        root_logger.addHandler(handler)

    # Логируем начало работы
    root_logger.info("Логирование инициализировано (уровень: %s)", level_name)
    if log_file:
        root_logger.info("Логи сохраняются в файл: %s", log_file)


def get_logger(name: Optional[str] = None) -> logging.Logger:
    """
    Возвращает именованный логгер.

    :param name: имя логгера (обычно __name__ модуля). Если None, используется корневой логгер.
    """
    return logging.getLogger(name if name else __name__)


# Устаревшая функция для обратной совместимости (используется в текущем коде)
def setup_logging_legacy(level: str = "INFO") -> None:
    """Упрощённая настройка только по уровню (для обратной совместимости)."""
    setup_logging({"level": level})
