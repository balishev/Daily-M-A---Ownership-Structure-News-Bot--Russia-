# Конфигурация проекта Daily M&A News Bot

Основной файл конфигурации – `config.json`. Этот документ описывает все доступные параметры, их назначение и рекомендуемые значения.

## Структура файла

Конфигурация представляет собой JSON-объект с несколькими секциями:

```json
{
  "rss_feeds": [...],
  "db": {...},
  "keywords_path": "...",
  "prefilter": {...},
  "gigachat": {...},
  "telegram": {...},
  "digest": {...},
  "http": {...},
  "logging": {...},
  "lock": {...},
  "retry": {...},
  "scheduler": {...},
  "healthcheck": {...},
  "backup": {...},
  "database": {...}
}
```

## Секция `rss_feeds`

Список RSS-лент для сбора новостей.

**Параметры:**
- `name` – название источника (для логирования).
- `url` – URL RSS-ленты.

**Пример:**
```json
"rss_feeds": [
  {"name": "RBC", "url": "https://rssexport.rbc.ru/rbcnews/news/30/full.rss"},
  {"name": "Kommersant", "url": "https://www.kommersant.ru/RSS/news.xml"}
]
```

**Рекомендации:**
- Поддерживаются любые RSS/Atom-ленты.
- Максимальное количество источников не ограничено.
- При добавлении новых лент убедитесь в их доступности и корректности формата.

## Секция `db`

Настройки базы данных SQLite.

**Параметры:**
- `path` – путь к файлу базы данных (относительно директории конфигурации или абсолютный).

**Пример:**
```json
"db": {
  "path": "data/ma_bot.sqlite3"
}
```

## Секция `keywords_path`

Путь к JSON-файлу с ключевыми словами и стоп-словами.

**Значение по умолчанию:** `"keywords.json"`

## Секция `prefilter`

Настройки предфильтрации новостей по ключевым словам.

**Параметры:**
- `enabled` – включить/выключить предфильтрацию (true/false).

**Пример:**
```json
"prefilter": {
  "enabled": true
}
```

## Секция `gigachat`

Параметры подключения к API GigaChat.

**Параметры:**
- `api_base` – базовый URL API GigaChat.
- `oauth_url` – URL для OAuth‑аутентификации.
- `model` – используемая модель (`GigaChat`, `GigaChat-Pro`, `GigaChat-Lite`).
- `temperature` – температура генерации (0.0–1.0, чем ниже, тем более детерминированный ответ).
- `max_tokens` – максимальное количество токенов в ответе модели.
- `timeout_sec` – таймаут HTTP-запроса к API в секундах.
- `max_items_per_request` – максимальное количество новостей в одном запросе к GigaChat (слишком большое значение может превысить лимит токенов).
- `verify_ssl` – проверять SSL-сертификаты (рекомендуется `false` для тестирования, в продакшене – `true`).

**Пример:**
```json
"gigachat": {
  "api_base": "https://gigachat.devices.sberbank.ru",
  "oauth_url": "https://ngw.devices.sberbank.ru:9443/api/v2/oauth",
  "model": "GigaChat",
  "temperature": 0.1,
  "max_tokens": 4000,
  "timeout_sec": 60,
  "max_items_per_request": 20,
  "verify_ssl": false
}
```

## Секция `telegram`

Настройки отправки сообщений в Telegram.

**Параметры:**
- `parse_mode` – режим форматирования (`Markdown` или `HTML`).
- `disable_preview` – отключать превью ссылок (true/false).
- `polling_timeout_sec` – таймаут long‑polling запросов к Telegram API.
- `polling_sleep_sec` – пауза между запросами при опросе.
- `offset_path` – путь к файлу хранения текущего offset (для избежания повторной обработки сообщений).

**Пример:**
```json
"telegram": {
  "parse_mode": "Markdown",
  "disable_preview": true,
  "polling_timeout_sec": 30,
  "polling_sleep_sec": 2,
  "offset_path": "data/telegram_offset.txt"
}
```

## Секция `digest`

Параметры формирования дайджеста.

**Параметры:**
- `min_score` – минимальный скоринг GigaChat для включения новости в дайджест (0–100).
- `high_score_threshold` – порог, выше которого новость отмечается как «высокий приоритет» (0–100).
- `include_early_signals` – включать ли в дайджест ранние сигналы (новости с низким скорингом, но высокой потенциальной значимостью).

**Пример:**
```json
"digest": {
  "min_score": 70,
  "high_score_threshold": 85,
  "include_early_signals": false
}
```

## Секция `http`

Общие настройки HTTP-клиента.

**Параметры:**
- `timeout_sec` – таймаут HTTP-запросов к RSS-лентам и внешним API.

**Пример:**
```json
"http": {
  "timeout_sec": 30
}
```

## Секция `logging`

Настройки логирования.

**Параметры:**
- `level` – уровень логирования (`DEBUG`, `INFO`, `WARNING`, `ERROR`, `CRITICAL`).
- `file` – путь к файлу лога.
- `max_bytes` – максимальный размер файла лога в байтах перед ротацией.
- `backup_count` – количество ротированных файлов для хранения.
- `json_format` – использовать JSON-формат для логов (true/false).

**Пример:**
```json
"logging": {
  "level": "INFO",
  "file": "logs/ma_bot.log",
  "max_bytes": 10485760,
  "backup_count": 5,
  "json_format": false
}
```

**Рекомендации:**
- В продакшене используйте уровень `INFO` или `WARNING`.
- JSON-формат полезен при интеграции с системами централизованного логирования (ELK, Loki).

## Секция `lock`

Настройки файловой блокировки (предотвращение параллельного запуска).

**Параметры:**
- `path` – путь к файлу блокировки.
- `timeout_sec` – таймаут захвата блокировки (0 – бесконечно).
- `enabled` – включить/выключить блокировку.

**Пример:**
```json
"lock": {
  "path": "data/ma_bot.lock",
  "timeout_sec": 0.0,
  "enabled": true
}
```

## Секция `retry`

Настройки повторных попыток при сбоях.

**Параметры:**
- `enabled` – включить retry-логику.
- `max_attempts` – максимальное количество попыток.
- `base_delay` – базовая задержка между попытками в секундах.
- `max_delay` – максимальная задержка в секундах.
- `exponential` – экспоненциальный множитель (задержка = base_delay * (exponential ^ attempt)).

**Пример:**
```json
"retry": {
  "enabled": true,
  "max_attempts": 3,
  "base_delay": 1.0,
  "max_delay": 30.0,
  "exponential": 2.0
}
```

## Секция `scheduler`

Настройки встроенного планировщика задач (используется при запуске через `ma_bot.py scheduler`).

**Параметры:**
- `enabled` – включить планировщик (true/false).
- `collect_interval_hours` – интервал сбора новостей в часах.
- `digest_interval_hours` – интервал отправки дайджеста в часах.
- `timezone` – часовой пояс для расписания.

**Пример:**
```json
"scheduler": {
  "enabled": false,
  "collect_interval_hours": 6,
  "digest_interval_hours": 24,
  "timezone": "Europe/Moscow"
}
```

## Секция `healthcheck`

Настройки HTTP-сервера для health-check эндпоинтов.

**Параметры:**
- `enabled` – включить health-check сервер.
- `port` – порт, на котором будет работать сервер.
- `path` – путь к эндпоинту здоровья (по умолчанию `/health`).
- `bind_address` – адрес биндинга (`0.0.0.0` – все интерфейсы).

**Пример:**
```json
"healthcheck": {
  "enabled": false,
  "port": 8080,
  "path": "/health",
  "bind_address": "0.0.0.0"
}
```

## Секция `backup`

Настройки автоматического резервного копирования базы данных.

**Параметры:**
- `enabled` – включить автоматическое резервное копирование.
- `dir` – директория для хранения бекапов.
- `cron` – cron-выражение для расписания (например, `0 2 * * *` – каждый день в 2:00).
- `retention_days` – срок хранения бекапов в днях.
- `compress` – сжимать бекапы в ZIP (true/false).

**Пример:**
```json
"backup": {
  "enabled": false,
  "dir": "data/backups",
  "cron": "0 2 * * *",
  "retention_days": 30,
  "compress": true
}
```

## Секция `database`

Дополнительные настройки SQLite для повышения производительности и надёжности.

**Параметры:**
- `wal_mode` – включить режим Write‑Ahead Logging (рекомендуется true).
- `journal_mode` – режим журнала (`WAL`, `DELETE`, `TRUNCATE`, `PERSIST`).
- `cache_size` – размер кэша в страницах (отрицательные значения – килобайты).
- `synchronous` – уровень синхронности (`OFF`, `NORMAL`, `FULL`).
- `busy_timeout` – таймаут busy-состояния в миллисекундах.

**Пример:**
```json
"database": {
  "wal_mode": true,
  "journal_mode": "WAL",
  "cache_size": -2000,
  "synchronous": "NORMAL",
  "busy_timeout": 5000
}
```

## Переопределение переменными окружения

Большинство параметров могут быть переопределены через переменные окружения. Соответствие переменных и путей в конфигурации определено в `ma_bot/config.py` (см. `ENV_OVERRIDES`). Например:

- `DB_PATH` → `db.path`
- `GIGACHAT_MODEL` → `gigachat.model`
- `LOG_LEVEL` → `logging.level`

Полный список переменных см. в [.env.example](.env.example).

## Приоритеты загрузки конфигурации

1. Значения по умолчанию (определены в `ma_bot/config.py`).
2. Значения из файла `config.json` (если существует).
3. Переменные окружения (имеют наивысший приоритет).

## Проверка конфигурации

Для проверки корректности конфигурации можно использовать скрипт:

```bash
python -c "from ma_bot.config import load_config; cfg = load_config(); print('Config loaded successfully')"
```

Или запустить бот с флагом `--dry-run` (если поддерживается).

---

*Последнее обновление: 2025-02-09*