import json
import sqlite3
from datetime import datetime
from pathlib import Path
from typing import Iterable, List, Optional

from .logger import get_logger
from .models import NewsItem, ScoredItem

logger = get_logger(__name__)

SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS news_raw (
    id TEXT PRIMARY KEY,
    source TEXT NOT NULL,
    title TEXT NOT NULL,
    summary TEXT,
    url TEXT NOT NULL,
    published_at TIMESTAMP NOT NULL,
    inserted_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS news_scored (
    id TEXT PRIMARY KEY,
    score INTEGER NOT NULL,
    include BOOLEAN NOT NULL,
    event_type TEXT NOT NULL,
    status TEXT NOT NULL,
    parties TEXT,
    company_type TEXT,
    asset TEXT,
    deal_terms TEXT,
    why_important TEXT,
    next_questions TEXT,
    confidence REAL,
    scored_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

CREATE INDEX IF NOT EXISTS idx_published_at ON news_raw(published_at);
CREATE INDEX IF NOT EXISTS idx_score ON news_scored(score);
CREATE INDEX IF NOT EXISTS idx_include ON news_scored(include);
CREATE INDEX IF NOT EXISTS idx_event_type ON news_scored(event_type);
"""


def _dt_to_str(dt: datetime) -> str:
    return dt.isoformat()


def _parse_json(value: Optional[str]):
    if not value:
        return None
    try:
        return json.loads(value)
    except json.JSONDecodeError:
        return None


class Database:
    def __init__(self, path: str, db_config: dict = None):
        self.path = path
        Path(self.path).parent.mkdir(parents=True, exist_ok=True)
        self.conn = sqlite3.connect(self.path, check_same_thread=False)
        self.conn.row_factory = sqlite3.Row
        # Применяем настройки из конфигурации
        config = db_config or {}
        if config.get("wal_mode", True):
            self.conn.execute("PRAGMA journal_mode=WAL;")
        journal_mode = config.get("journal_mode")
        if journal_mode and isinstance(journal_mode, str):
            self.conn.execute(f"PRAGMA journal_mode={journal_mode};")
        cache_size = config.get("cache_size")
        if cache_size is not None:
            self.conn.execute(f"PRAGMA cache_size={int(cache_size)};")
        synchronous = config.get("synchronous")
        if synchronous and isinstance(synchronous, str):
            self.conn.execute(f"PRAGMA synchronous={synchronous};")
        busy_timeout = config.get("busy_timeout")
        if busy_timeout is not None:
            self.conn.execute(f"PRAGMA busy_timeout={int(busy_timeout)};")

    def init_schema(self) -> None:
        self.conn.executescript(SCHEMA_SQL)
        self.conn.commit()

    def insert_raw_news(self, items: Iterable[NewsItem]) -> int:
        rows = [
            (
                item.id,
                item.source,
                item.title,
                item.summary,
                item.url,
                _dt_to_str(item.published_at),
            )
            for item in items
        ]
        if not rows:
            return 0
        before = self.conn.total_changes
        self.conn.executemany(
            """
            INSERT OR IGNORE INTO news_raw (id, source, title, summary, url, published_at)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            rows,
        )
        self.conn.commit()
        return self.conn.total_changes - before

    def fetch_raw_titles_in_window(self, start: datetime, end: datetime) -> List[str]:
        cursor = self.conn.execute(
            "SELECT title FROM news_raw WHERE published_at BETWEEN ? AND ?",
            (_dt_to_str(start), _dt_to_str(end)),
        )
        return [row["title"] for row in cursor.fetchall()]

    def fetch_raw_without_score(self, start: datetime, end: datetime) -> List[NewsItem]:
        cursor = self.conn.execute(
            """
            SELECT r.id, r.source, r.title, r.summary, r.url, r.published_at
            FROM news_raw r
            LEFT JOIN news_scored s ON s.id = r.id
            WHERE r.published_at BETWEEN ? AND ?
              AND s.id IS NULL
            ORDER BY r.published_at ASC
            """,
            (_dt_to_str(start), _dt_to_str(end)),
        )
        items: List[NewsItem] = []
        for row in cursor.fetchall():
            items.append(
                NewsItem(
                    id=row["id"],
                    source=row["source"],
                    title=row["title"],
                    summary=row["summary"] or "",
                    url=row["url"],
                    published_at=datetime.fromisoformat(row["published_at"]),
                )
            )
        return items

    def insert_scored_news(self, items: Iterable[ScoredItem]) -> int:
        rows = []
        for item in items:
            rows.append(
                (
                    item.id,
                    item.score,
                    int(item.include),
                    item.event_type,
                    item.status,
                    json.dumps(item.parties, ensure_ascii=False),
                    json.dumps(item.company_type, ensure_ascii=False),
                    json.dumps(item.asset, ensure_ascii=False),
                    json.dumps(item.deal_terms, ensure_ascii=False),
                    item.why_important,
                    json.dumps(item.next_questions, ensure_ascii=False),
                    float(item.confidence),
                )
            )
        if not rows:
            return 0
        before = self.conn.total_changes
        self.conn.executemany(
            """
            INSERT OR REPLACE INTO news_scored (
                id, score, include, event_type, status, parties, company_type,
                asset, deal_terms, why_important, next_questions, confidence
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            rows,
        )
        self.conn.commit()
        return self.conn.total_changes - before

    def fetch_scored_in_window(self, start: datetime, end: datetime) -> List[dict]:
        cursor = self.conn.execute(
            """
            SELECT r.id, r.source, r.title, r.summary, r.url, r.published_at,
                   s.score, s.include, s.event_type, s.status, s.parties,
                   s.company_type, s.asset, s.deal_terms, s.why_important,
                   s.next_questions, s.confidence
            FROM news_scored s
            JOIN news_raw r ON r.id = s.id
            WHERE r.published_at BETWEEN ? AND ?
            ORDER BY s.score DESC, r.published_at DESC
            """,
            (_dt_to_str(start), _dt_to_str(end)),
        )
        records = []
        for row in cursor.fetchall():
            records.append(
                {
                    "id": row["id"],
                    "source": row["source"],
                    "title": row["title"],
                    "summary": row["summary"],
                    "url": row["url"],
                    "published_at": row["published_at"],
                    "score": row["score"],
                    "include": bool(row["include"]),
                    "event_type": row["event_type"],
                    "status": row["status"],
                    "parties": _parse_json(row["parties"]) or {},
                    "company_type": _parse_json(row["company_type"]) or {},
                    "asset": _parse_json(row["asset"]) or {},
                    "deal_terms": _parse_json(row["deal_terms"]) or {},
                    "why_important": row["why_important"],
                    "next_questions": _parse_json(row["next_questions"]) or [],
                    "confidence": row["confidence"],
                }
            )
        return records
