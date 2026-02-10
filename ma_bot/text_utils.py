import html
import re
from typing import Iterable


TAG_RE = re.compile(r"<[^>]+>")
NON_WORD_RE = re.compile(r"[^0-9a-zA-Zа-яА-ЯёЁ]+")


def strip_html(text: str) -> str:
    if not text:
        return ""
    cleaned = TAG_RE.sub(" ", text)
    cleaned = html.unescape(cleaned)
    cleaned = re.sub(r"\s+", " ", cleaned).strip()
    return cleaned


def normalize_text(text: str) -> str:
    text = text.lower().replace("ё", "е")
    return text


def squash_text(text: str) -> str:
    return NON_WORD_RE.sub(" ", text.lower().replace("ё", "е"))


def truncate(text: str, limit: int) -> str:
    if len(text) <= limit:
        return text
    return text[: max(0, limit - 1)].rstrip() + "…"


def contains_any(text: str, phrases: Iterable[str]) -> bool:
    for phrase in phrases:
        if phrase and phrase in text:
            return True
    return False
