import json
from pathlib import Path
from typing import Dict, Iterable, List, Tuple

from .models import NewsItem
from .text_utils import normalize_text, squash_text
from .logger import get_logger

logger = get_logger(__name__)


def load_keywords(path: str) -> Dict[str, List[str]]:
    with Path(path).open("r", encoding="utf-8") as handle:
        data = json.load(handle)
    return {
        "include": [normalize_text(item) for item in data.get("include", [])],
        "exclude": [normalize_text(item) for item in data.get("exclude", [])],
        "stop_word_exceptions": {
            normalize_text(k): [normalize_text(v) for v in vals]
            for k, vals in data.get("stop_word_exceptions", {}).items()
        },
    }


def _prepare_phrases(phrases: Iterable[str]) -> List[Tuple[str, str]]:
    prepared = []
    for phrase in phrases:
        raw = normalize_text(phrase)
        prepared.append((raw, squash_text(raw)))
    return prepared


def _matches(text_raw: str, text_norm: str, phrases: List[Tuple[str, str]]) -> bool:
    for raw, norm in phrases:
        if raw and raw in text_raw:
            return True
        if norm and norm in text_norm:
            return True
    return False


def prefilter_items(items: Iterable[NewsItem], keywords: Dict[str, List[str]]) -> List[NewsItem]:
    items_list = list(items)
    include_phrases = _prepare_phrases(keywords.get("include", []))
    exclude_phrases = _prepare_phrases(keywords.get("exclude", []))
    exceptions = {
        key: _prepare_phrases(values)
        for key, values in keywords.get("stop_word_exceptions", {}).items()
    }

    filtered: List[NewsItem] = []
    for item in items_list:
        text_raw = normalize_text(f"{item.title} {item.summary}")
        text_norm = squash_text(text_raw)

        if not _matches(text_raw, text_norm, include_phrases):
            continue

        excluded = False
        for raw, norm in exclude_phrases:
            matched = (raw and raw in text_raw) or (norm and norm in text_norm)
            if not matched:
                continue
            exception_phrases = exceptions.get(raw, [])
            if exception_phrases and _matches(text_raw, text_norm, exception_phrases):
                continue
            excluded = True
            break

        if excluded:
            continue

        filtered.append(item)

    logger.info("Prefilter kept %d of %d items", len(filtered), len(items_list))
    return filtered
