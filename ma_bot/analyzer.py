from typing import Any, Dict, Iterable, List, Optional

from .gigachat import GigaChatClient
from .logger import get_logger
from .models import NewsItem, ScoredItem

logger = get_logger(__name__)

SIMPLIFIED_SYSTEM_PROMPT = '''
Ты — финансовый аналитик, специализирующийся на сделках M&A и изменениях структуры владения компаний.

Твоя задача: определить, содержит ли новость информацию о:
1. Сделках M&A (слияния, поглощения)
2. Покупке/продаже активов
3. Изменении структуры собственности (доли, контроля)
4. Реорганизации, создании СП
5. Существенных корпоративных транзакциях

Игнорируй политический, социальный, геополитический контекст.

Верни ТОЛЬКО JSON в формате:
{"is_relevant": true/false, "score": 0-100, "reason": "краткое обоснование на русском"}

Где:
- is_relevant: true если новость касается M&A/структуры владения
- score: 0-100 (100 = закрытая сделка, меняющая контроль; 0 = нерелевантно)
- reason: 1-2 предложения, почему это важно для структуры владения
'''

ALLOWED_EVENT_TYPES = {
    "M&A",
    "asset_sale",
    "asset_purchase",
    "reorg",
    "equity_action",
    "JV",
    "regulatory",
    "litigation",
    "rumor",
    "other",
}

ALLOWED_STATUS = {
    "rumor",
    "talks",
    "announced",
    "signed",
    "approved",
    "closed",
    "cancelled",
    "unknown",
}


def chunk_items(items: List[NewsItem], size: int) -> List[List[NewsItem]]:
    if size <= 0:
        return [items]
    return [items[i : i + size] for i in range(0, len(items), size)]


def _item_payload(item: NewsItem) -> Dict[str, Any]:
    return {
        "id": item.id,
        "source": item.source,
        "title": item.title,
        "summary": item.summary,
        "url": item.url,
        "published_at": item.published_at.isoformat(),
    }


def _build_simplified_user_prompt(item: NewsItem) -> str:
    return f"""Проанализируй новость:

Источник: {item.source}
Заголовок: {item.title}
Текст: {item.summary}
Ссылка: {item.url}
Дата публикации: {item.published_at.isoformat()}

Верни ТОЛЬКО JSON в формате:
{{"is_relevant": true/false, "score": 0-100, "reason": "краткое обоснование на русском"}}"""


def _parse_simplified_response(text: str, item_id: str, min_score: int) -> Optional[ScoredItem]:
    """
    Парсит упрощенный JSON ответ вида {"is_relevant": bool, "score": int, "reason": str}
    и преобразует в ScoredItem с совместимыми полями.
    """
    import json
    cleaned = text.strip()
    # Убрать маркеры кода
    if cleaned.startswith("```"):
        cleaned = cleaned.strip("`")
        if cleaned.startswith("json"):
            cleaned = cleaned[4:].strip()
    start = cleaned.find("{")
    end = cleaned.rfind("}")
    if start == -1 or end == -1:
        logger.warning("No JSON object found in simplified response for item %s", item_id)
        return None
    snippet = cleaned[start:end+1]
    try:
        data = json.loads(snippet)
    except json.JSONDecodeError as e:
        logger.warning("Failed to parse simplified JSON for item %s: %s", item_id, e)
        # Попробуем исправить распространенные ошибки
        import re
        # Удалить лишние экранирования кавычек
        snippet = re.sub(r'\\"', '"', snippet)
        snippet = re.sub(r'\\\\', '\\', snippet)
        try:
            data = json.loads(snippet)
        except json.JSONDecodeError:
            logger.error("Simplified JSON parsing failed after cleaning for item %s", item_id)
            return None

    is_relevant = data.get("is_relevant", False)
    score = int(data.get("score", 0))
    reason = data.get("reason", "")

    # Маппинг на поля ScoredItem
    include = is_relevant and score >= min_score
    # Определим event_type на основе reason или оставим "other"
    event_type = "other"
    if "M&A" in reason or "слияние" in reason.lower() or "поглощение" in reason.lower():
        event_type = "M&A"
    elif "актив" in reason.lower() or "продажа" in reason.lower() or "покупка" in reason.lower():
        event_type = "asset_sale" if "продажа" in reason.lower() else "asset_purchase"
    elif "доля" in reason.lower() or "контроль" in reason.lower():
        event_type = "equity_action"
    elif "реорганизация" in reason.lower() or "СП" in reason.lower():
        event_type = "reorg"

    status = "unknown"
    if "закрыт" in reason.lower() or "завершен" in reason.lower():
        status = "closed"
    elif "подписан" in reason.lower():
        status = "signed"
    elif "объявлен" in reason.lower():
        status = "announced"
    elif "переговоры" in reason.lower():
        status = "talks"
    elif "слух" in reason.lower():
        status = "rumor"

    return ScoredItem(
        id=item_id,
        score=score,
        include=include,
        event_type=event_type,
        status=status,
        parties={},
        company_type={},
        asset={},
        deal_terms={},
        why_important=reason,
        next_questions=[],
        confidence=1.0 if is_relevant else 0.0,
    )


def _sanitize_result(result: Dict[str, Any], min_score: int) -> ScoredItem | None:
    item_id = result.get("id")
    if not item_id:
        return None

    score = int(result.get("score", 0))
    include = bool(result.get("include", score >= min_score))

    event_type = result.get("event_type", "other")
    if event_type not in ALLOWED_EVENT_TYPES:
        event_type = "other"

    status = result.get("status", "unknown")
    if status not in ALLOWED_STATUS:
        status = "unknown"

    return ScoredItem(
        id=item_id,
        score=score,
        include=include,
        event_type=event_type,
        status=status,
        parties=result.get("parties") or {},
        company_type=result.get("company_type") or {},
        asset=result.get("asset") or {},
        deal_terms=result.get("deal_terms") or {},
        why_important=result.get("why_important", ""),
        next_questions=result.get("next_questions") or [],
        confidence=float(result.get("confidence", 0.0)),
    )


async def analyze_item_single(
    item: NewsItem,
    client: GigaChatClient,
    min_score: int,
    use_simplified: bool = True,
) -> Optional[ScoredItem]:
    """
    Анализирует одну новость с использованием упрощенного промпта (по умолчанию)
    или стандартного пакетного метода.
    """
    if not item.id:
        logger.warning("Item missing ID, skipping")
        return None

    if use_simplified:
        # Упрощенный режим: отправляем один запрос с упрощенным промптом
        payload = [_item_payload(item)]
        try:
            response = await client.analyze(payload, use_simplified=True)
        except Exception as e:
            logger.error("GigaChat error for item %s: %s", item.id, e)
            return None
        # response должен быть словарем с полями is_relevant, score, reason
        # (как возвращает _parse_llm_json в упрощенном режиме)
        if not isinstance(response, dict):
            logger.warning("Unexpected response type for simplified mode: %s", type(response))
            return None
        # Проверим, содержит ли response ключи упрощенного формата
        if "is_relevant" in response:
            is_relevant = response.get("is_relevant", False)
            score = int(response.get("score", 0))
            reason = response.get("reason", "")
            include = is_relevant and score >= min_score
            # Определим event_type и status на основе reason (как в _parse_simplified_response)
            event_type = "other"
            if "M&A" in reason or "слияние" in reason.lower() or "поглощение" in reason.lower():
                event_type = "M&A"
            elif "актив" in reason.lower() or "продажа" in reason.lower() or "покупка" in reason.lower():
                event_type = "asset_sale" if "продажа" in reason.lower() else "asset_purchase"
            elif "доля" in reason.lower() or "контроль" in reason.lower():
                event_type = "equity_action"
            elif "реорганизация" in reason.lower() or "СП" in reason.lower():
                event_type = "reorg"
            status = "unknown"
            if "закрыт" in reason.lower() or "завершен" in reason.lower():
                status = "closed"
            elif "подписан" in reason.lower():
                status = "signed"
            elif "объявлен" in reason.lower():
                status = "announced"
            elif "переговоры" in reason.lower():
                status = "talks"
            elif "слух" in reason.lower():
                status = "rumor"
            return ScoredItem(
                id=item.id,
                score=score,
                include=include,
                event_type=event_type,
                status=status,
                parties={},
                company_type={},
                asset={},
                deal_terms={},
                why_important=reason,
                next_questions=[],
                confidence=1.0 if is_relevant else 0.0,
            )
        else:
            # Возможно, response содержит results (старый формат) или пустой
            logger.warning("Simplified response missing is_relevant, falling back to empty")
            return None
    else:
        # Используем стандартный пакетный метод (старый)
        payload = [_item_payload(item)]
        response = await client.analyze(payload)
        results = response.get("results") if isinstance(response, dict) else None
        if not isinstance(results, list) or len(results) == 0:
            logger.warning("GigaChat returned empty results for item %s", item.id)
            return None
        return _sanitize_result(results[0], min_score)


async def analyze_items(
    items: Iterable[NewsItem],
    client: GigaChatClient,
    min_score: int,
    max_items_per_request: int,
    use_simplified: bool = False,
) -> List[ScoredItem]:
    """
    Анализирует новости поштучно (если use_simplified=True) или пакетами (старый способ).
    """
    items_list = [item for item in items if item.id]
    if not items_list:
        return []

    if use_simplified:
        # Поштучная обработка с ограничением параллелизма через max_items_per_request
        scored: List[ScoredItem] = []
        # Пока используем последовательную обработку для простоты
        for item in items_list:
            try:
                scored_item = await analyze_item_single(item, client, min_score, use_simplified=True)
                if scored_item:
                    scored.append(scored_item)
            except Exception as e:
                logger.error("Error analyzing item %s: %s", item.id, e)
                continue
        logger.info("GigaChat scored %d items (simplified)", len(scored))
        return scored
    else:
        # Старый пакетный режим
        chunks = chunk_items(items_list, max_items_per_request)
        scored: List[ScoredItem] = []

        for chunk in chunks:
            payload = [_item_payload(item) for item in chunk]
            response = await client.analyze(payload)
            results = response.get("results") if isinstance(response, dict) else None
            if not isinstance(results, list):
                logger.warning("GigaChat returned unexpected results structure")
                continue

            for result in results:
                item = _sanitize_result(result, min_score)
                if not item:
                    continue
                scored.append(item)

        logger.info("GigaChat scored %d items", len(scored))
        return scored
