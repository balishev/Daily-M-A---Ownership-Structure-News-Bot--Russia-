"""
Декораторы для повторных попыток (retry) с экспоненциальным backoff.

Предназначены для асинхронных функций, взаимодействующих с внешними API (RSS, GigaChat, Telegram).
"""

import asyncio
import logging
from functools import wraps
from typing import Any, Callable, Optional, Type, TypeVar

import aiohttp

T = TypeVar("T")

logger = logging.getLogger(__name__)

# Исключения, которые можно безопасно повторять
TRANSIENT_EXCEPTIONS = (
    ConnectionError,
    TimeoutError,
    asyncio.TimeoutError,
    aiohttp.ClientError,
    aiohttp.ClientConnectorError,
    aiohttp.ServerTimeoutError,
    aiohttp.ClientOSError,
)


def retry_async(
    max_attempts: int = 3,
    base_delay: float = 1.0,
    max_delay: float = 30.0,
    exponential: float = 2.0,
    exceptions: tuple[Type[Exception], ...] = TRANSIENT_EXCEPTIONS,
    log_level: int = logging.WARNING,
):
    """
    Декоратор для повторных попыток асинхронных функций.

    :param max_attempts: максимальное количество попыток (включая первую)
    :param base_delay: начальная задержка в секундах перед повторной попыткой
    :param max_delay: максимальная задержка в секундах
    :param exponential: множитель задержки при каждой неудаче
    :param exceptions: кортеж исключений, которые следует обрабатывать как транзиентные
    :param log_level: уровень логирования при неудачной попытке
    """
    def decorator(func: Callable[..., Any]) -> Callable[..., Any]:
        @wraps(func)
        async def wrapper(*args, **kwargs) -> Any:
            last_exception: Optional[Exception] = None
            for attempt in range(1, max_attempts + 1):
                try:
                    if attempt > 1:
                        logger.log(
                            log_level,
                            "Повторная попытка %d/%d для %s",
                            attempt, max_attempts, func.__name__,
                        )
                    return await func(*args, **kwargs)
                except exceptions as exc:
                    last_exception = exc
                    if attempt == max_attempts:
                        logger.error(
                            "Все %d попыток для %s завершились неудачей. Последнее исключение: %s",
                            max_attempts, func.__name__, exc,
                        )
                        raise
                    delay = min(base_delay * (exponential ** (attempt - 1)), max_delay)
                    logger.log(
                        log_level,
                        "Ошибка в %s (попытка %d/%d): %s. Повтор через %.1f с.",
                        func.__name__, attempt, max_attempts, exc, delay,
                    )
                    await asyncio.sleep(delay)
                except Exception as exc:
                    # Не транзиентное исключение – не повторяем
                    logger.error(
                        "Непредвиденное исключение в %s (попытка %d/%d): %s",
                        func.__name__, attempt, max_attempts, exc,
                    )
                    raise
            # Должно быть недостижимо, но на всякий случай
            raise RuntimeError("Все попытки исчерпаны") from last_exception
        return wrapper
    return decorator


def retry_sync(
    max_attempts: int = 3,
    base_delay: float = 1.0,
    max_delay: float = 30.0,
    exponential: float = 2.0,
    exceptions: tuple[Type[Exception], ...] = TRANSIENT_EXCEPTIONS,
    log_level: int = logging.WARNING,
):
    """
    Декоратор для повторных попыток синхронных функций.
    """
    import time

    def decorator(func: Callable[..., Any]) -> Callable[..., Any]:
        @wraps(func)
        def wrapper(*args, **kwargs) -> Any:
            last_exception: Optional[Exception] = None
            for attempt in range(1, max_attempts + 1):
                try:
                    if attempt > 1:
                        logger.log(
                            log_level,
                            "Повторная попытка %d/%d для %s",
                            attempt, max_attempts, func.__name__,
                        )
                    return func(*args, **kwargs)
                except exceptions as exc:
                    last_exception = exc
                    if attempt == max_attempts:
                        logger.error(
                            "Все %d попыток для %s завершились неудачей. Последнее исключение: %s",
                            max_attempts, func.__name__, exc,
                        )
                        raise
                    delay = min(base_delay * (exponential ** (attempt - 1)), max_delay)
                    logger.log(
                        log_level,
                        "Ошибка в %s (попытка %d/%d): %s. Повтор через %.1f с.",
                        func.__name__, attempt, max_attempts, exc, delay,
                    )
                    time.sleep(delay)
                except Exception as exc:
                    logger.error(
                        "Непредвиденное исключение в %s (попытка %d/%d): %s",
                        func.__name__, attempt, max_attempts, exc,
                    )
                    raise
            raise RuntimeError("Все попытки исчерпаны") from last_exception
        return wrapper
    return decorator