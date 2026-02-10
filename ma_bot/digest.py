from datetime import date
import re
from typing import Any, Dict, List, Optional, Tuple

from .telegram import escape_markdown, split_message
from .logger import get_logger

logger = get_logger(__name__)


def _primary_party(parties: Dict[str, List[str]]) -> str:
    for key in ("acquirer", "target", "seller"):
        value = parties.get(key)
        if value:
            return ", ".join(value)
    for key in ("acquirer_parent", "target_parent", "seller_parent"):
        value = parties.get(key)
        if value:
            return ", ".join(value)
    return "Не указано"


def _extract_info_from_reason(reason: str, title: str = "") -> Dict[str, str]:
    """
    Извлекает структурированную информацию из текста reason.
    Возвращает словарь с полями: buyer, target, asset, event_type_hint, status_hint.
    """
    result = {
        "buyer": "",
        "target": "",
        "asset": "",
        "event_type_hint": "",
        "status_hint": "",
    }
    text = reason.lower()
    # Поиск названий компаний в кавычках или после ключевых слов
    # Упрощенный подход: ищем паттерны типа "компания X" или "банк Y"
    # Пока оставим пустым, можно улучшить позже
    return result


def _format_event_type(event_type: str) -> str:
    """Преобразует внутренний event_type в читаемое название."""
    mapping = {
        "M&A": "Сделка M&A",
        "asset_sale": "Продажа актива",
        "asset_purchase": "Покупка актива",
        "reorg": "Реорганизация",
        "equity_action": "Изменение доли",
        "JV": "Совместное предприятие",
        "regulatory": "Регуляторные изменения",
        "litigation": "Судебные разбирательства",
        "rumor": "Слухи",
        "other": "Другое",
    }
    return mapping.get(event_type, event_type)


def _format_status(status: str) -> str:
    """Преобразует внутренний status в читаемое название."""
    mapping = {
        "rumor": "слухи",
        "talks": "переговоры",
        "announced": "объявлено",
        "signed": "подписано",
        "approved": "одобрено",
        "closed": "завершено",
        "cancelled": "отменено",
        "unknown": "статус неизвестен",
    }
    return mapping.get(status, status)


def _target_label(parties: Dict[str, List[str]], company_type: Dict[str, bool]) -> str:
    target = parties.get("target") or []
    name = ", ".join(target) if target else "Не указано"
    labels = []
    if company_type.get("target_is_subsidiary"):
        labels.append("дочерняя")
    if company_type.get("target_is_spv"):
        labels.append("SPV")
    if company_type.get("target_is_regional"):
        labels.append("региональная")
    if labels:
        return f"{name} ({', '.join(labels)})"
    return name


def _asset_line(asset: Dict[str, str]) -> str:
    parts = []
    if asset.get("name"):
        parts.append(asset.get("name"))
    if asset.get("type"):
        parts.append(asset.get("type"))
    if asset.get("stake_percent"):
        parts.append(f"доля {asset.get('stake_percent')}")
    return ", ".join(parts)


def _is_empty_parties(parties: Dict[str, List[str]]) -> bool:
    """Проверяет, являются ли parties пустыми или содержат только 'Не указано'."""
    if not parties:
        return True
    for key in ("acquirer", "target", "seller", "acquirer_parent", "target_parent", "seller_parent"):
        val = parties.get(key)
        if val and any(v.strip() for v in val if v != "Не указано"):
            return False
    return True


def _smart_header(item: Dict[str, Any]) -> str:
    """
    Формирует читаемый заголовок для элемента дайджеста.
    """
    parties = item.get("parties", {})
    event_type = item.get("event_type", "other")
    status = item.get("status", "unknown")
    title = item.get("title", "")

    # Определить основную сторону
    primary = _primary_party(parties)
    if primary == "Не указано" and title:
        primary = escape_markdown(title)
    else:
        primary = escape_markdown(primary)

    event_str = _format_event_type(event_type)
    status_str = _format_status(status)

    return f"• **{primary}** → {escape_markdown(event_str)} ({escape_markdown(status_str)})"


def _smart_target(item: Dict[str, Any]) -> str:
    """
    Возвращает описание цели или актива.
    """
    parties = item.get("parties", {})
    company_type = item.get("company_type", {})
    asset = item.get("asset", {})
    why = item.get("why_important", "")

    target = _target_label(parties, company_type)
    if target != "Не указано":
        return target

    # Попробуем извлечь из why_important или reason
    if why:
        # Упрощённая эвристика: найти упоминание компании после слова "компания", "банк"
        # Пока возвращаем пустую строку
        pass

    # Если есть asset, показать его
    asset_line = _asset_line(asset)
    if asset_line:
        return asset_line

    return "Не указано"


def _smart_why(item: Dict[str, Any]) -> str:
    """Возвращает обоснование важности, если есть."""
    why = item.get("why_important", "")
    if why:
        return why
    # Можно попробовать извлечь из reason (но reason уже лежит в why_important в упрощенном режиме)
    return ""


def _format_high(item: Dict[str, Any]) -> List[str]:
    """Форматирование ключевых событий с улучшенным заголовком и целевой информацией."""
    # Определяем, используем ли упрощенный формат (пустые parties)
    parties = item.get("parties", {})
    use_smart = _is_empty_parties(parties)

    if use_smart:
        # Упрощенный режим: используем заголовок новости и reason
        header = _smart_header(item)
        lines = [header]

        target = _smart_target(item)
        if target and target != "Не указано":
            lines.append(f"  Цель: {escape_markdown(target)}")

        why = _smart_why(item)
        if why:
            lines.append(f"  Почему важно: {escape_markdown(why)}")
    else:
        # Полный режим: оригинальный формат
        header = f"• **{escape_markdown(_primary_party(parties))}** → {escape_markdown(_format_event_type(item.get('event_type', 'other')))} ({escape_markdown(_format_status(item.get('status', 'unknown')))})"
        lines = [header]

        target = _target_label(parties, item.get("company_type", {}))
        lines.append(f"  Цель: {escape_markdown(target)}")

        asset_line = _asset_line(item.get("asset", {}))
        if asset_line:
            lines.append(f"  Актив: {escape_markdown(asset_line)}")

        why = item.get("why_important") or ""
        if why:
            lines.append(f"  Почему важно: {escape_markdown(why)}")

    url = item.get("url") or ""
    if url:
        lines.append(f"  → [Подробнее]({url})")

    return lines


def _format_mid(item: Dict[str, Any]) -> List[str]:
    """Форматирование событий средней важности."""
    parties = item.get("parties", {})
    use_smart = _is_empty_parties(parties)

    if use_smart:
        header = _smart_header(item)
        lines = [header]

        target = _smart_target(item)
        if target and target != "Не указано":
            lines.append(f"  Краткое описание: {escape_markdown(target)}")

        questions = item.get("next_questions") or []
        if questions:
            lines.append(f"  Открытые вопросы: {escape_markdown('; '.join(questions))}")
    else:
        header = f"• **{escape_markdown(_primary_party(parties))}** → {escape_markdown(_format_event_type(item.get('event_type', 'other')))} ({escape_markdown(_format_status(item.get('status', 'unknown')))})"
        lines = [header]

        target = _target_label(parties, item.get("company_type", {}))
        lines.append(f"  Краткое описание: {escape_markdown(target)}")

        questions = item.get("next_questions") or []
        if questions:
            lines.append(f"  Открытые вопросы: {escape_markdown('; '.join(questions))}")

    url = item.get("url") or ""
    if url:
        lines.append(f"  → [Подробнее]({url})")

    return lines


def _format_low(item: Dict[str, Any]) -> str:
    """Форматирование ранних сигналов одной строкой."""
    parties = item.get("parties", {})
    use_smart = _is_empty_parties(parties)

    if use_smart:
        # Используем заголовок новости как primary
        title = item.get("title", "")
        if title:
            primary = escape_markdown(title)
        else:
            primary = "Не указано"
        event_str = _format_event_type(item.get("event_type", "other"))
        status_str = _format_status(item.get("status", "unknown"))
        return f"• {primary} → {escape_markdown(event_str)} ({escape_markdown(status_str)})"
    else:
        primary = escape_markdown(_primary_party(parties))
        event_str = escape_markdown(item.get("event_type", "other"))
        status_str = escape_markdown(item.get("status", "unknown"))
        return f"• {primary} → {event_str} ({status_str})"


def build_digest(
    records: List[Dict[str, Any]],
    target_date: date,
    min_score: int,
    high_score_threshold: int,
    include_early_signals: bool,
    title_override: str | None = None,
) -> List[str]:
    header = title_override or f"📊 M&A / Структура владения — сводка за {target_date.strftime('%d.%m.%Y')}"
    lines: List[str] = [header, ""]

    high = [r for r in records if r.get("score", 0) >= high_score_threshold]
    mid = [r for r in records if min_score <= r.get("score", 0) < high_score_threshold]
    low = [r for r in records if 50 <= r.get("score", 0) < min_score]

    lines.append("🔴 **Ключевые события (score 85+)**")
    lines.append("─────────────────────────────")
    if high:
        for item in high:
            lines.extend(_format_high(item))
    else:
        lines.append("• Нет событий")
    lines.append("")

    lines.append("🟡 **В работе (score 70-84)**")
    lines.append("─────────────────────────────")
    if mid:
        for item in mid:
            lines.extend(_format_mid(item))
    else:
        lines.append("• Нет событий")

    if include_early_signals:
        lines.append("")
        lines.append("⚪ **Ранние сигналы (score 50-69)**")
        lines.append("─────────────────────────────")
        if low:
            for item in low:
                lines.append(_format_low(item))
        else:
            lines.append("• Нет событий")

    digest_text = "\n".join(lines).strip()
    messages = split_message(digest_text)
    logger.info("Built digest with %d message parts", len(messages))
    return messages
