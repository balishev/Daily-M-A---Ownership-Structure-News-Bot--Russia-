"""
Конфигурация pytest для тестов MA-бота.
"""
import asyncio
import tempfile
from pathlib import Path

import pytest


@pytest.fixture
def temp_db_path():
    """Временный файл базы данных SQLite."""
    with tempfile.NamedTemporaryFile(suffix=".sqlite3", delete=False) as f:
        db_path = f.name
    yield db_path
    Path(db_path).unlink(missing_ok=True)


@pytest.fixture
def temp_lock_path():
    """Временный файл блокировки."""
    with tempfile.NamedTemporaryFile(suffix=".lock", delete=False) as f:
        lock_path = f.name
    yield lock_path
    Path(lock_path).unlink(missing_ok=True)


@pytest.fixture
def temp_dir():
    """Временная директория для файлов."""
    with tempfile.TemporaryDirectory() as td:
        yield Path(td)


@pytest.fixture(scope="session")
def event_loop():
    """Фикстура цикла событий для асинхронных тестов."""
    loop = asyncio.get_event_loop_policy().new_event_loop()
    yield loop
    loop.close()


@pytest.fixture
def sample_news_items():
    """Пример новостных записей для тестов."""
    from ma_bot.models import NewsItem
    from datetime import datetime
    return [
        NewsItem(
            id="test1",
            source="RBC",
            title="Компания А продала долю в Компании Б",
            summary="Крупная сделка на российском рынке",
            url="https://example.com/1",
            published_at=datetime(2025, 2, 9, 10, 0, 0),
        ),
        NewsItem(
            id="test2",
            source="Kommersant",
            title="Слияние двух металлургических гигантов",
            summary="Объединение активов",
            url="https://example.com/2",
            published_at=datetime(2025, 2, 9, 11, 0, 0),
        ),
    ]


@pytest.fixture
def sample_scored_items():
    """Пример оценённых записей для тестов."""
    from ma_bot.models import ScoredItem
    return [
        ScoredItem(
            id="test1",
            score=85,
            include=True,
            event_type="M&A",
            status="Завершено",
            parties={"покупатель": "Компания А", "продавец": "Компания Б"},
            company_type={"тип": "частная"},
            asset={"актив": "доля 20%"},
            deal_terms={"сумма": "10 млн руб"},
            why_important="Крупная сделка на рынке",
            next_questions=["Какие регуляторные одобрения нужны?"],
            confidence=0.9,
        ),
        ScoredItem(
            id="test2",
            score=45,
            include=False,
            event_type="Реструктуризация",
            status="Планируется",
            parties={},
            company_type={},
            asset={},
            deal_terms={},
            why_important="",
            next_questions=[],
            confidence=0.6,
        ),
    ]