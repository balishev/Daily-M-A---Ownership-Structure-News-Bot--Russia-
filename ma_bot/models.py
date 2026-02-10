from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Dict, List


@dataclass
class NewsItem:
    source: str
    title: str
    summary: str
    url: str
    published_at: datetime
    id: str | None = None


@dataclass
class ScoredItem:
    id: str
    score: int
    include: bool
    event_type: str
    status: str
    parties: Dict[str, List[str]]
    company_type: Dict[str, bool]
    asset: Dict[str, Any]
    deal_terms: Dict[str, Any]
    why_important: str
    next_questions: List[str]
    confidence: float
