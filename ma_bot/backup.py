"""
Резервное копирование базы данных SQLite.

Поддерживает сжатие в ZIP, ротацию по времени, удаление старых бэкапов.
"""
import gzip
import logging
import shutil
import sqlite3
import zipfile
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any, Dict, Optional

from .logger import get_logger

logger = get_logger(__name__)


class BackupManager:
    """Управляет резервным копированием базы данных."""

    def __init__(
        self,
        db_path: str,
        backup_dir: str,
        compress: bool = True,
        retention_days: int = 30,
    ) -> None:
        self.db_path = Path(db_path).resolve()
        self.backup_dir = Path(backup_dir).resolve()
        self.compress = compress
        self.retention_days = retention_days
        self._ensure_backup_dir()

    def _ensure_backup_dir(self) -> None:
        """Создаёт директорию для бэкапов, если её нет."""
        self.backup_dir.mkdir(parents=True, exist_ok=True)

    def _generate_backup_filename(self) -> str:
        """Генерирует имя файла бэкапа на основе текущей даты и времени."""
        now = datetime.now().strftime("%Y%m%d_%H%M%S")
        base = self.db_path.stem
        ext = ".sqlite3"
        if self.compress:
            ext += ".zip"
        return f"{base}_{now}{ext}"

    def _is_valid_sqlite(self, path: Path) -> bool:
        """Проверяет, является ли файл валидной SQLite базой."""
        if not path.exists():
            return False
        try:
            conn = sqlite3.connect(str(path))
            conn.execute("SELECT 1")
            conn.close()
            return True
        except sqlite3.Error:
            return False

    def perform_backup(self) -> Optional[Path]:
        """Выполняет резервное копирование базы данных.

        Возвращает путь к созданному бэкапу или None в случае ошибки.
        """
        if not self._is_valid_sqlite(self.db_path):
            logger.error("Database file '%s' is not a valid SQLite database", self.db_path)
            return None

        backup_name = self._generate_backup_filename()
        backup_path = self.backup_dir / backup_name

        try:
            if self.compress:
                # Создаём ZIP-архив с одним файлом внутри
                with zipfile.ZipFile(backup_path, "w", zipfile.ZIP_DEFLATED) as zipf:
                    zipf.write(self.db_path, arcname=self.db_path.name)
                logger.info("Database backed up (compressed) to %s", backup_path)
            else:
                # Простое копирование файла
                shutil.copy2(self.db_path, backup_path)
                logger.info("Database backed up (plain copy) to %s", backup_path)

            # Очистка старых бэкапов
            self._cleanup_old_backups()

            return backup_path
        except Exception as e:
            logger.error("Backup failed: %s", e, exc_info=True)
            return None

    def _cleanup_old_backups(self) -> int:
        """Удаляет бэкапы старше retention_days дней.

        Возвращает количество удалённых файлов.
        """
        if self.retention_days <= 0:
            return 0

        cutoff = datetime.now() - timedelta(days=self.retention_days)
        deleted = 0

        for path in self.backup_dir.iterdir():
            if not path.is_file():
                continue
            # Имя файла содержит дату в формате YYYYMMDD_HHMMSS
            # Попробуем извлечь дату из имени файла
            try:
                # Пример: ma_bot_20250209_093042.sqlite3.zip
                stem = path.stem  # ma_bot_20250209_093042.sqlite3
                if stem.endswith(".sqlite3"):
                    stem = stem[:-8]  # убираем .sqlite3
                # остаётся ma_bot_20250209_093042
                # извлекаем часть после последнего '_'
                date_part = stem.split("_")[-2]  # 20250209
                file_date = datetime.strptime(date_part, "%Y%m%d")
            except (ValueError, IndexError):
                # Если не удалось распарсить, используем время модификации файла
                file_date = datetime.fromtimestamp(path.stat().st_mtime)

            if file_date < cutoff:
                try:
                    path.unlink()
                    logger.debug("Deleted old backup: %s", path)
                    deleted += 1
                except Exception as e:
                    logger.warning("Failed to delete old backup %s: %s", path, e)

        if deleted:
            logger.info("Cleaned up %d old backup(s)", deleted)
        return deleted

    def list_backups(self) -> list[Path]:
        """Возвращает список файлов бэкапов в директории, отсортированный по дате."""
        files = []
        for path in self.backup_dir.iterdir():
            if path.is_file():
                files.append(path)
        # Сортировка по времени модификации (новые сверху)
        files.sort(key=lambda p: p.stat().st_mtime, reverse=True)
        return files


def run_backup_from_config(config: Dict[str, Any]) -> Optional[Path]:
    """Запускает резервное копирование на основе конфигурации.

    Конфигурация ожидается в разделе "backup", например:
    {
        "enabled": true,
        "dir": "data/backups",
        "cron": "0 2 * * *",
        "retention_days": 30,
        "compress": true
    }
    """
    backup_config = config.get("backup", {})
    if not backup_config.get("enabled", False):
        logger.debug("Backup disabled in config")
        return None

    db_path = config.get("db", {}).get("path", "data/ma_bot.sqlite3")
    backup_dir = backup_config.get("dir", "data/backups")
    compress = backup_config.get("compress", True)
    retention_days = backup_config.get("retention_days", 30)

    manager = BackupManager(
        db_path=db_path,
        backup_dir=backup_dir,
        compress=compress,
        retention_days=retention_days,
    )
    return manager.perform_backup()


if __name__ == "__main__":
    # Для тестирования модуля
    import sys
    from ma_bot.config import load_config

    cfg = load_config(sys.argv[1] if len(sys.argv) > 1 else None)
    result = run_backup_from_config(cfg)
    if result:
        print(f"Backup created: {result}")
    else:
        print("Backup failed")