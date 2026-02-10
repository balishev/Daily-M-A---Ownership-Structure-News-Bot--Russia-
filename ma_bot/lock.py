"""
Механизм гарантии единственного экземпляра (file lock).

Использует fcntl.flock для блокировки файла, что предотвращает параллельный запуск
команд collect, digest, full и scheduler на одном экземпляре файловой системы.
Блокировка настраивается через конфигурацию (раздел lock). По умолчанию включена.

В случае недоступности блокировки (например, другой процесс уже держит её)
генерируется исключение LockAcquisitionError с понятным сообщением.

Пример использования через контекстный менеджер:
```
with global_lock(lock_path="data/ma_bot.lock", timeout=30.0) as lock:
    if lock is not None:
        # выполняем работу под защитой блокировки
        pass
```

Пример использования FileLock напрямую:
```
lock = FileLock("data/ma_bot.lock", timeout=5.0)
lock.acquire()
try:
    # защищённый код
finally:
    lock.release()
```
"""

import fcntl
import os
import time
from contextlib import contextmanager
from pathlib import Path
from typing import Optional

from .logger import get_logger

logger = get_logger(__name__)


class LockAcquisitionError(Exception):
    """Исключение при невозможности захватить блокировку."""


class FileLock:
    """Файловая блокировка на основе flock."""

    def __init__(self, lock_path: str, timeout: float = 0.0):
        """
        :param lock_path: путь к файлу блокировки
        :param timeout: максимальное время ожидания блокировки в секундах.
                        0 – не ждать, сразу вернуть ошибку.
        """
        self.lock_path = lock_path
        self.timeout = timeout
        self._fd = None

    def acquire(self) -> None:
        """Захватить блокировку, возможно с ожиданием."""
        Path(self.lock_path).parent.mkdir(parents=True, exist_ok=True)
        self._fd = os.open(self.lock_path, os.O_RDWR | os.O_CREAT, 0o644)
        start = time.monotonic()
        while True:
            try:
                fcntl.flock(self._fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
                logger.debug("Блокировка захвачена: %s", self.lock_path)
                return
            except (OSError, IOError):
                if self.timeout <= 0:
                    os.close(self._fd)
                    self._fd = None
                    raise LockAcquisitionError(
                        f"Невозможно захватить блокировку {self.lock_path}. "
                        "Возможно, другой процесс уже выполняется."
                    )
                elapsed = time.monotonic() - start
                if elapsed >= self.timeout:
                    os.close(self._fd)
                    self._fd = None
                    raise LockAcquisitionError(
                        f"Таймаут ожидания блокировки ({self.timeout} с) истёк."
                    )
                time.sleep(0.1)

    def release(self) -> None:
        """Освободить блокировку."""
        if self._fd is not None:
            try:
                fcntl.flock(self._fd, fcntl.LOCK_UN)
                logger.debug("Блокировка освобождена: %s", self.lock_path)
            except (OSError, IOError):
                pass
            finally:
                os.close(self._fd)
                self._fd = None

    def __enter__(self):
        self.acquire()
        return self

    def __exit__(self, exc_type, exc_val, exc_tb):
        self.release()


@contextmanager
def global_lock(
    lock_path: Optional[str] = None,
    timeout: float = 0.0,
    raise_on_failure: bool = True,
):
    """
    Контекстный менеджер для глобальной блокировки процесса.

    :param lock_path: путь к файлу блокировки. Если None, используется
                      значение из конфигурации или data/ma_bot.lock.
    :param timeout: таймаут ожидания блокировки в секундах.
    :param raise_on_failure: если True, при невозможности захватить блокировку
                             генерируется исключение; иначе – просто логируется
                             и выполнение продолжается без блокировки.
    :yield: объект блокировки или None.
    """
    if lock_path is None:
        lock_path = "data/ma_bot.lock"

    lock = FileLock(lock_path, timeout=timeout)
    try:
        lock.acquire()
        yield lock
    except LockAcquisitionError as e:
        if raise_on_failure:
            raise
        logger.warning("Не удалось захватить блокировку, продолжаем без неё: %s", e)
        yield None
    finally:
        lock.release()


def is_locked(lock_path: str) -> bool:
    """Проверяет, захвачена ли блокировка другим процессом."""
    try:
        fd = os.open(lock_path, os.O_RDWR | os.O_CREAT, 0o644)
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            fcntl.flock(fd, fcntl.LOCK_UN)
            return False
        except (OSError, IOError):
            return True
        finally:
            os.close(fd)
    except FileNotFoundError:
        return False