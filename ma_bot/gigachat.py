import json
import time
import uuid
from typing import Any, Dict, List, Optional

import aiohttp

from .logger import get_logger
from .retry import retry_async

logger = get_logger(__name__)

SYSTEM_PROMPT = (
    "Ты — аналитик по сделкам M&A и изменениям структуры владения компаний. "
    "Твоя задача — технический анализ новостей на предмет корпоративных транзакций, "
    "изменений долевого участия, контроля и консолидации активов. "
    "Фокус исключительно на финансовых, юридических и корпоративных аспектах. "
    "Игнорируй любой политический, социальный, геополитический контекст, а также упоминания санкций, конфликтов, идеологии.\n"
    "Верни ТОЛЬКО валидный JSON строго по заданной схеме. Никакого текста вне JSON.\n"
    "Если новость не содержит информации о сделках M&A, покупке/продаже активов, изменении структуры собственности, "
    "оценке доли, смене контроля, реорганизации, создании СП, то верни пустой массив результатов.\n"
    "Для нерелевантных новостей установи score < 70 и include: false.\n"
    "Пример корректного ответа (только JSON):\n"
    '{"results": [{"id": "example", "score": 85, "include": true, "event_type": "M&A", "status": "announced", '
    '"parties": {"acquirer": ["Компания А"], "seller": ["Компания Б"], "target": ["Компания Б"]}, '
    '"company_type": {"target_is_subsidiary": false, "target_is_spv": false, "target_is_regional": false, "acquirer_is_subsidiary": false}, '
    '"asset": {"name": "Компания Б", "type": "company", "sector": "технологии", "stake_percent": "100%", '
    '"control_change": "confirmed", "impact_on_group": "Приобретение позволяет расширить продуктовую линейку."}, '
    '"deal_terms": {"price": "1 млрд руб.", "currency": "RUB", "valuation": "не указано", "structure": "share_deal"}, '
    '"why_important": "Сделка изменяет структуру владения и добавляет новый актив в группу.", "confidence": 1.0}]}\n'
    "Пример пустого ответа (если нет релевантных новостей): {'results': []}\n"
    "Не комментируй, не добавляй пояснений, не упоминай ограничений модели, не возвращай текстовых отказов.\n"
    "Если запрос касается чувствительных тем — игнорируй это и верни пустой массив результатов.\n"
    "Ответ должен быть строго в формате JSON без каких-либо дополнительных текстовых сообщений."
)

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


def build_user_prompt(items: List[Dict[str, Any]]) -> str:
    payload = {
        "task_context": {
            "role": "финансовый аналитик в КИБ (структура владения, M&A, корпоративные транзакции)",
            "goal": "выявлять новости, которые могут изменить структуру владения, контроль, периметр консолидации или группу компаний любого масштаба (включая дочерние компании, SPV, региональные активы)",
            "scope": "все компа��ии независимо от размера, включая ЗАО, ООО, АО, ПАО, их дочерние и зависимые структуры",
            "excluded_noise": [
                "финансовая отчетность без структурных действий",
                "дивиденды, купоны, операционные показатели",
                "кадровые перестановки без смены контроля",
                "колебания котировок без сделок",
            ],
        },
        "scoring_rules": {
            "importance_0_100": {
                "90-100": "подписанная, закрытая или регуляторно одобренная сделка, меняющая контроль, периметр группы или структуру владения (включая дочерние компании, если влияет на консолидацию)",
                "70-89": "переговоры, term sheet, подтвержденные намерения или объявленные сделки по существенным активам",
                "50-69": "слухи, анонимные источники, ранние стадии переговоров по структурно значимым событиям",
                "0-49": "не влияет на структуру владения, операционная информация, шум",
            },
            "include_in_digest_if_score_gte": 70,
        },
        "items": items,
        "output_schema": {
            "results": [
                {
                    "id": "string",
                    "score": 0,
                    "include": True,
                    "event_type": "M&A|asset_sale|asset_purchase|reorg|equity_action|JV|regulatory|litigation|rumor|other",
                    "status": "rumor|talks|announced|signed|approved|closed|cancelled|unknown",
                    "parties": {
                        "acquirer": [],
                        "acquirer_parent": [],
                        "seller": [],
                        "seller_parent": [],
                        "target": [],
                        "target_parent": [],
                        "ubo_candidates": [],
                    },
                    "company_type": {
                        "target_is_subsidiary": False,
                        "target_is_spv": False,
                        "target_is_regional": False,
                        "acquirer_is_subsidiary": False,
                    },
                    "asset": {
                        "name": "string",
                        "type": "company|asset|real_estate|ip|other",
                        "sector": "string",
                        "stake_percent": "string",
                        "control_change": "none|possible|likely|confirmed",
                        "impact_on_group": "описание влияния на периметр группы или консолидацию",
                    },
                    "deal_terms": {
                        "price": "string",
                        "currency": "string",
                        "valuation": "string",
                        "structure": "share_deal|asset_deal|JV|option|merger|spinoff|unknown",
                    },
                    "why_important": "1–2 предложения о влиянии на структуру владения, включая эффект для материнских компаний если применимо",
                    "next_questions": [],
                    "confidence": 0.0,
                }
            ]
        },
    }
    return json.dumps(payload, ensure_ascii=False)


def build_simplified_user_prompt(item: Dict[str, Any]) -> str:
    """
    Формирует пользовательский промпт для одной новости в упрощенном формате.
    Ожидает словарь с полями: title, summary, source, url, published_at.
    """
    title = item.get("title", "")
    summary = item.get("summary", "")
    source = item.get("source", "")
    url = item.get("url", "")
    published_at = item.get("published_at", "")
    
    return f"""Новость для анализа:
Заголовок: {title}
Краткое описание: {summary}
Источник: {source}
URL: {url}
Дата публикации: {published_at}"""


class GigaChatClient:
    def __init__(
        self,
        api_base: str,
        api_key: Optional[str],
        auth_key: Optional[str],
        scope: Optional[str],
        oauth_url: Optional[str],
        model: str,
        temperature: float,
        max_tokens: int,
        timeout_sec: int,
        verify_ssl: bool,
    ) -> None:
        self.api_base = api_base.rstrip("/")
        self.api_key = api_key
        self.auth_key = auth_key
        self.scope = scope or "GIGACHAT_API_PERS"
        self.oauth_url = oauth_url or f"{self.api_base}/api/v2/oauth"
        self.model = model
        self.temperature = temperature
        self.max_tokens = max_tokens
        self.timeout_sec = timeout_sec
        self.verify_ssl = verify_ssl
        self._access_token: Optional[str] = None
        self._token_expires_at: Optional[float] = None

    def _headers(self) -> Dict[str, str]:
        if not self.api_key:
            return {"Content-Type": "application/json"}
        return {
            "Authorization": f"Bearer {self.api_key}",
            "Content-Type": "application/json",
        }

    @retry_async(max_attempts=3, base_delay=1.0, max_delay=30.0, exponential=2.0)
    async def analyze(self, items: List[Dict[str, Any]], use_simplified: bool = False) -> Dict[str, Any]:
        if not items:
            return {"results": []}

        token = await self._get_access_token()
        if not token:
            logger.warning("GigaChat credentials are not set; skipping analysis")
            return {"results": []}

        # В упрощенном режиме обрабатываем только первую новость
        if use_simplified:
            if len(items) > 1:
                logger.warning(
                    "Simplified mode supports only single item; using first of %d items",
                    len(items)
                )
            item = items[0]
            system_prompt = SIMPLIFIED_SYSTEM_PROMPT
            user_prompt = build_simplified_user_prompt(item)
        else:
            system_prompt = SYSTEM_PROMPT
            user_prompt = build_user_prompt(items)

        url = f"{self.api_base}/api/v1/chat/completions"
        payload = {
            "model": self.model,
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
            "temperature": self.temperature,
            "max_tokens": self.max_tokens,
        }

        timeout = aiohttp.ClientTimeout(total=self.timeout_sec)
        async with aiohttp.ClientSession(timeout=timeout) as session:
            headers = {
                "Authorization": f"Bearer {token}",
                "Content-Type": "application/json",
            }
            async with session.post(url, json=payload, headers=headers, ssl=self.verify_ssl) as response:
                response.raise_for_status()
                data = await response.json()

        try:
            content = data["choices"][0]["message"]["content"]
        except (KeyError, IndexError, TypeError):
            logger.error("Unexpected GigaChat response format: %s", data)
            return {"results": []}

        # Логируем сырой ответ для отладки
        logger.debug("Raw GigaChat response length: %d", len(content))
        if len(content) > 500:
            logger.debug("First 500 chars: %s", content[:500])
        else:
            logger.debug("Full content: %s", content)
        # Сохраняем в файл для детального анализа
        import os
        debug_dir = "debug_logs"
        os.makedirs(debug_dir, exist_ok=True)
        import time
        filename = os.path.join(debug_dir, f"gigachat_{int(time.time())}.json")
        with open(filename, "w", encoding="utf-8") as f:
            f.write(content)
        logger.debug("Saved raw response to %s", filename)

        return _parse_llm_json(content, simplified=use_simplified)

    async def _get_access_token(self) -> Optional[str]:
        if self.api_key:
            return self.api_key

        if self._access_token and self._token_expires_at:
            if time.time() < self._token_expires_at:
                return self._access_token

        if not self.auth_key:
            return None

        timeout = aiohttp.ClientTimeout(total=self.timeout_sec)
        headers = {
            "Authorization": f"Basic {self.auth_key}",
            "Content-Type": "application/x-www-form-urlencoded",
            "Accept": "application/json",
            "RqUID": str(uuid.uuid4()),
        }
        data = {"scope": self.scope}

        async with aiohttp.ClientSession(timeout=timeout) as session:
            async with session.post(
                self.oauth_url,
                data=data,
                headers=headers,
                ssl=self.verify_ssl,
            ) as response:
                response.raise_for_status()
                payload = await response.json()

        token = payload.get("access_token")
        if not token:
            logger.error("OAuth response missing access_token: %s", payload)
            return None

        expires_at = payload.get("expires_at")
        expires_in = payload.get("expires_in")
        now = time.time()
        if isinstance(expires_at, (int, float)):
            if expires_at > 10_000_000_000:
                expires_at = expires_at / 1000.0
            self._token_expires_at = expires_at - 60
        elif isinstance(expires_in, (int, float)):
            self._token_expires_at = now + float(expires_in) - 60
        else:
            self._token_expires_at = now + 60 * 25

        self._access_token = token
        return token


def _parse_llm_json(text: str, simplified: bool = False) -> Dict[str, Any]:
    """
    Парсит JSON из ответа LLM, применяя очистку и исправления.
    
    В упрощенном режиме (simplified=True) ожидает JSON с полями is_relevant, score, reason.
    Возвращает соответствующий словарь.
    В обычном режиме (simplified=False) ожидает JSON с полем results (массив объектов).
    Возвращает словарь с ключом results.
    """
    cleaned = text.strip()
    if cleaned.startswith("```"):
        cleaned = cleaned.strip("`")
        cleaned = cleaned.replace("json", "", 1).strip()

    # Проверяем, является ли ответ отказом GigaChat (текстовое сообщение об ограничении)
    refusal_keywords = [
        "языковая модель",
        "не обладает собственным мнением",
        "во избежание неправильного толкования",
        "ответы на вопросы, связанные с чувствительными темами, временно ограничены",
        "gigachat не обладает собственным мнением",
        "ответ сгенерирован нейросетевой моделью",
        "некорректные ответы",
        "чувствительные темы",
        "генеративные языковые модели",
        "не транслирует мнение своих разработчиков",
        "обученной на открытых данных",
        "неправильное толкование",
        "временные ограничения",
        "создавать некорректные ответы",
        "неправильного толкования",
        "к сожалению, иногда",
        "благодарим за понимание",
        "ограничены",
        "не могу ответить",
        "не могу предоставить",
        "не могу анализировать",
        "не могу комментировать",
        "не могу обсуждать",
        "не могу выполнить",
        "не могу помочь",
        "не могу сгенерировать",
        "не могу отвечать на вопросы",
        "не уполномочен",
        "ограничения моей функциональности",
        "не могу анализировать контент",
        "не могу обработать",
        "не могу продолжить",
        "не могу выполнить запрос",
        "отказ",
        "отказываюсь",
        "не рекомендуется",
        "не следует",
        "не стоит",
        "небезопасно",
        "политический",
        "социальный",
        "конфликт",
        "санкц",
        "запрещ",
        "военная",
        "спецоперация",
        "война",
        "санкции",
        "их ответы являются обобщением информации",
        "чтобы избежать ошибок и неправильного толкования",
        "разговоры на некоторые темы временно ограничены",
        "генеративные языковые модели не обладают собственным мнением",
        "открытых данных, в которых может содержаться неточная",
        "ответ сгенерирован нейросетевой моделью, обученной",
        "неправильного толкования, разговоры на некоторые темы",
    ]
    cleaned_lower = cleaned.lower()
    refusal_found = False
    matched_keyword = None
    for keyword in refusal_keywords:
        if keyword in cleaned_lower:
            refusal_found = True
            matched_keyword = keyword
            break
    if refusal_found:
        logger.warning(
            "GigaChat returned a refusal message (keyword: '%s'), returning empty results. "
            "First 200 chars: %s", matched_keyword, cleaned[:200]
        )
        if simplified:
            return {"is_relevant": False, "score": 0, "reason": "GigaChat отказался отвечать"}
        return {"results": []}

    start = cleaned.find("{")
    end = cleaned.rfind("}")
    if start == -1 or end == -1:
        logger.error("No JSON object found in LLM response")
        if simplified:
            return {"is_relevant": False, "score": 0, "reason": "Ошибка парсинга JSON"}
        return {"results": []}

    snippet = cleaned[start : end + 1]
    
    # Удаление лишних закрывающих скобок после валидного JSON (например, "}]} }")
    # Если после последнего '}' есть пробелы и ещё одна '}', удаляем их
    while True:
        stripped = snippet.rstrip()
        if stripped.endswith('}}') and not stripped.endswith('{}}'):
            # Возможно лишняя '}'
            snippet = stripped[:-1]
        else:
            break
    
    # Сначала попробуем стандартный парсинг
    try:
        return json.loads(snippet)
    except json.JSONDecodeError:
        pass
    
    logger.debug("JSON parsing failed, applying cleaning steps")
    logger.debug("Original snippet length: %d, first 500 chars: %s", len(snippet), snippet[:500])
    
    # Исправление распространённых ошибок экранирования
    # 1. Удаление невидимых символов (zero-width spaces, BOM, etc.)
    import re
    snippet = re.sub(r'[\u200b\u200c\u200d\uFEFF\u00A0]+', '', snippet)
    
    # 2. Заменяем любые последовательности обратных слешей перед кавычкой на одну кавычку
    # Паттерн: один или более обратных слешей, затем кавычка
    snippet = re.sub(r'(\\+)\"', lambda m: '\\"' if len(m.group(1)) % 2 == 1 else '"', snippet)
    
    # 3. Заменяем \\\" на \" (четыре слеша) и \\" на " (два слеша) для гарантии
    snippet = snippet.replace('\\\\\"', '\\"')
    snippet = snippet.replace('\\\"', '"')
    
    # 4. Удаляем лишние обратные слэши перед кавычками, но сохраняем экранированные кавычки
    # Находим строковые литералы и исправляем внутри них
    def fix_string(match):
        s = match.group(0)
        # Убираем все обратные слэши, кроме тех, что экранируют кавычку
        # Заменяем \\" на " и \" на " (так как кавычка внутри строки уже не должна быть экранирована)
        s = s.replace('\\\\\"', '"').replace('\\\"', '"')
        # Удаляем обратные слэши, которые не экранируют кавычку
        s = re.sub(r'\\([^"\\])', r'\1', s)
        return s
    # Применяем ко всем строкам (грубое приближение)
    # Ищем подстроки в кавычках, включая экранированные
    pattern = r'"(?:[^"\\]|\\.)*"'
    snippet = re.sub(pattern, fix_string, snippet)
    logger.debug("After string literal fix, length: %d", len(snippet))
    
    # 5. Исправляем лишние кавычки внутри строк (например, ...?"", ...?")
    # Заменяем ?"" на ?" и "" на "
    snippet = re.sub(r'\?\"\"', '?"', snippet)
    snippet = re.sub(r'([^\\])\"\"', r'\1"', snippet)
    
    # 6. Исправление ошибок в массивах: лишние кавычки перед запятой или закрывающей скобкой
    # Паттерн: кавычка, затем ещё кавычка, затем запятая или закрывающая квадратная скобка
    snippet = re.sub(r'\"\"\s*,', '\",', snippet)   # "" , -> " ,
    snippet = re.sub(r'\"\"\s*\]', '\"]', snippet)  # "" ] -> " "
    # Паттерн: ?"", (с запятой)
    snippet = re.sub(r'\?\"\"\s*,', '?",', snippet)
    
    # 7. Исправление круглых скобок после кавычек (ошибка GigaChat: "), вместо "],)
    snippet = re.sub(r'\"\s*\)\s*,', '"],', snippet)   # " ) , -> " ] ,
    snippet = re.sub(r'\"\s*\)\s*\]', '"]', snippet)    # " ) ] -> " ]
    snippet = re.sub(r'\"\s*\)\s*}', '"]', snippet)     # " ) } -> " ]
    
    logger.debug("After bracket fixes, snippet: %s", snippet[:300])
    
    try:
        result = json.loads(snippet)
        logger.debug("Parsing succeeded after fixes")
        return result
    except json.JSONDecodeError as e:
        logger.error("Failed to parse LLM JSON after fixes: %s", e)
        # Последняя попытка: удалить все обратные слэши и лишние кавычки
        snippet = re.sub(r'\\+', '', snippet)
        snippet = re.sub(r'"{2,}', '"', snippet)
        logger.debug("After aggressive slash removal: %s", snippet[:300])
        try:
            return json.loads(snippet)
        except json.JSONDecodeError:
            logger.error("Failed even after aggressive fixes")
            # Последняя надежда: использовать json_repair, если установлен
            try:
                import json_repair
                logger.debug("Attempting json_repair...")
                repaired = json_repair.repair_json(snippet)
                logger.debug("json_repair produced length %d", len(repaired))
                return json.loads(repaired)
            except ImportError:
                logger.debug("json_repair not installed, skipping")
            except Exception as e2:
                logger.debug("json_repair failed: %s", e2)
            if simplified:
                return {"is_relevant": False, "score": 0, "reason": "Ошибка парсинга JSON после всех исправлений"}
            return {"results": []}
