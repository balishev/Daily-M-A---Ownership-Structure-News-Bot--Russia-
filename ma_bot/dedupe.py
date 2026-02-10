import hashlib
from datetime import datetime
from typing import Iterable, List, Tuple

from .models import NewsItem
from .text_utils import normalize_text, squash_text
from .logger import get_logger

logger = get_logger(__name__)

CORP_TOKENS = {
    "ооо",
    "зао",
    "оао",
    "пао",
    "ао",
    "ип",
    "ltd",
    "llc",
}

MONTH_TOKENS = {
    "январ",
    "феврал",
    "март",
    "апрел",
    "ма",
    "июн",
    "июл",
    "август",
    "сентябр",
    "октябр",
    "ноябр",
    "декабр",
}


def make_id(title: str, url: str, published_at: datetime) -> str:
    base = f"{title}|{url}|{published_at.isoformat()}"
    return hashlib.sha256(base.encode("utf-8")).hexdigest()[:16]


def tokenize(title: str) -> Tuple[str, set[str]]:
    norm = normalize_text(title)
    norm = squash_text(norm)
    tokens = [t for t in norm.split() if len(t) > 2]
    tokens = [t for t in tokens if t not in CORP_TOKENS]
    tokens = [t for t in tokens if not any(t.startswith(m) for m in MONTH_TOKENS)]
    return " ".join(tokens), set(tokens)


def is_similar(tokens_a: set[str], tokens_b: set[str], threshold: float = 0.8) -> bool:
    if not tokens_a or not tokens_b:
        return False
    intersection = tokens_a & tokens_b
    union = tokens_a | tokens_b
    return len(intersection) / len(union) >= threshold


def dedupe_items(
    items: Iterable[NewsItem],
    existing_titles: Iterable[str],
) -> List[NewsItem]:
    existing_norms = []
    for title in existing_titles:
        _, tokens = tokenize(title)
        existing_norms.append(tokens)

    deduped: List[NewsItem] = []
    batch_norms: List[set[str]] = []

    for item in items:
        _, tokens = tokenize(item.title)
        is_dup = False
        for other in existing_norms:
            if is_similar(tokens, other):
                is_dup = True
                break
        if not is_dup:
            for other in batch_norms:
                if is_similar(tokens, other):
                    is_dup = True
                    break
        if is_dup:
            logger.info("Deduped by title similarity: %s", item.title)
            continue
        batch_norms.append(tokens)
        deduped.append(item)

    return deduped
