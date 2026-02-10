# Развертывание в production

Документация по развертыванию и эксплуатации Telegram-бота для сбора, обработки и отправки новостей об изменениях в структуре собственности и сделках M&A на российском рынке.

## Требования

- **ОС**: Linux (Ubuntu 22.04+, Debian 12+, RHEL 8+), macOS, Windows (WSL2)
- **Python**: 3.11 или выше
- **База данных**: SQLite3 (встроена)
- **Внешние сервисы**:
  - Telegram Bot API (токен бота и ID чата)
  - GigaChat API (OAuth или API Key)
  - RSS-ленты новостей (публичные)

## Подготовка среды

### 1. Клонирование репозитория

```bash
git clone <repository-url>
cd "Daily M&A : Ownership Structure News Bot (Russia)"
```

### 2. Установка зависимостей

```bash
pip install -r requirements.txt
```

Или с использованием Poetry (если используется):

```bash
poetry install
```

### 3. Переменные окружения

Создайте файл `.env` в корне проекта (можно скопировать из `.env.example`, если он есть) и задайте необходимые переменные:

```bash
# Telegram
TELEGRAM_BOT_TOKEN=ваш_токен_бота
TELEGRAM_CHAT_ID=ваш_id_чата

# GigaChat (OAuth)
GIGACHAT_AUTH_KEY=ваш_auth_key
GIGACHAT_SCOPE=GIGACHAT_API_PERS

# Или GigaChat API Key (если используется API Key вместо OAuth)
# GIGACHAT_API_KEY=ваш_api_key

# Пути и настройки (опционально)
MA_BOT_CONFIG=config.json
LOG_LEVEL=INFO
LOCK_ENABLED=true
```

### 4. Конфигурационные файлы

Основной конфигурационный файл `config.json` уже содержит настройки по умолчанию. Проверьте и при необходимости отредактируйте:

- **RSS-ленты** (`rss_feeds`) – список источников новостей.
- **GigaChat** (`gigachat`) – параметры подключения к API, модель, таймауты.
- **Telegram** (`telegram`) – настройки отправки сообщений.
- **Блокировка** (`lock`) – путь к файлу блокировки и таймаут.
- **Retry-логика** (`retry`) – параметры повторных попыток.
- **Логирование** (`logging`) – уровень, файл, ротация, JSON-формат.

Пример полного `config.json` можно найти в корне проекта.

## Запуск без Docker

### Запуск сбора новостей (collect)

```bash
python ma_bot.py collect --date 2025-02-09 --no-llm
```

Опции:
- `--date` – целевая дата в формате ГГГГ-ММ-ДД. Если не указана, используется сегодняшняя дата.
- `--no-llm` – пропустить анализ через GigaChat (только сбор и префильтрация).

### Запуск формирования и отправки дайджеста (digest)

```bash
python ma_bot.py digest --date 2025-02-09 --no-send
```

Опции:
- `--date` – целевая дата.
- `--no-send` – не отправлять в Telegram, вывести дайджест в консоль.

### Полный цикл (collect + analyze + digest)

```bash
python ma_bot.py full --date 2025-02-09
```

### Запуск Telegram-бота для команд /test и /test_month

```bash
python ma_bot.py listen
```

Бот будет работать в режиме long‑polling и обрабатывать команды.

## Запуск с Docker

### Сборка образа

```bash
docker build -t ma-bot .
```

### Запуск контейнера с переменными окружения

```bash
docker run --rm -v $(pwd)/data:/app/data \
  -v $(pwd)/logs:/app/logs \
  -v $(pwd)/config.json:/app/config.json \
  -v $(pwd)/keywords.json:/app/keywords.json \
  --env-file .env \
  ma-bot python ma_bot.py collect --date 2025-02-09 --no-llm
```

### Использование docker-compose

Создайте `docker-compose.override.yml` (если требуется) и запустите:

```bash
docker-compose up -d
```

По умолчанию `docker-compose.yml` запускает службу `cron`, которая ежедневно в 08:00 по московскому времени выполняет полный цикл (collect + digest).

## Развёртывание на сервере (Systemd)

### 1. Создание пользователя и директорий

```bash
sudo useradd -r -s /bin/false ma-bot
sudo mkdir -p /opt/ma-bot
sudo chown -R ma-bot:ma-bot /opt/ma-bot
```

### 2. Копирование проекта

```bash
sudo cp -r . /opt/ma-bot/
```

### 3. Файл сервиса Systemd

Создайте `/etc/systemd/system/ma-bot.service`:

```ini
[Unit]
Description=Daily M&A News Bot
After=network.target

[Service]
Type=simple
User=ma-bot
Group=ma-bot
WorkingDirectory=/opt/ma-bot
EnvironmentFile=/opt/ma-bot/.env
ExecStart=/opt/ma-bot/.venv/bin/python ma_bot.py listen
Restart=on-failure
RestartSec=10
StandardOutput=syslog
StandardError=syslog
SyslogIdentifier=ma-bot

[Install]
WantedBy=multi-user.target
```

### 4. Запуск и включение

```bash
sudo systemctl daemon-reload
sudo systemctl enable ma-bot
sudo systemctl start ma-bot
sudo systemctl status ma-bot
```

### 5. Просмотр логов

```bash
sudo journalctl -u ma-bot -f
```

## Обратный прокси (Nginx) для health-check

Если включён health-check эндпоинт (порт 8080), рекомендуется настроить Nginx для проксирования и ограничения доступа.

### Конфигурация Nginx

Создайте `/etc/nginx/sites-available/ma-bot`:

```nginx
server {
    listen 80;
    server_name your-domain.com;

    location /health {
        proxy_pass http://localhost:8080;
        proxy_set_header Host $host;
        proxy_set_header X-Real-IP $remote_addr;
        proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
        proxy_set_header X-Forwarded-Proto $scheme;
        allow 127.0.0.1;
        allow 10.0.0.0/8;
        deny all;
    }

    # Дополнительные эндпоинты, если есть
    location /metrics {
        proxy_pass http://localhost:8080;
        allow 127.0.0.1;
        deny all;
    }
}
```

Включите конфигурацию:

```bash
sudo ln -s /etc/nginx/sites-available/ma-bot /etc/nginx/sites-enabled/
sudo nginx -t
sudo systemctl reload nginx
```

Теперь health-check доступен по `http://your-domain.com/health` только с разрешённых IP.

## Планирование задач (cron)

Для автоматического ежедневного запуска добавьте в crontab:

```cron
# Ежедневно в 08:00 по московскому времени
0 5 * * * cd /path/to/project && python ma_bot.py full --date $(date +\%Y-\%m-\%d) >> /var/log/ma_bot.log 2>&1
```

Или используйте встроенный планировщик (рекомендуется в Docker):

```yaml
# docker-compose.yml
services:
  cron:
    build: .
    command: python -c "from apscheduler.schedulers.blocking import BlockingScheduler; ..."
```

## Мониторинг и логирование

### Логи

- Логи по умолчанию пишутся в `logs/ma_bot.log` с ротацией (10 МБ, 5 файлов).
- Можно включить JSON-формат (опция `json_format: true` в конфигурации).
- Уровень логирования задаётся переменной `LOG_LEVEL` или в `config.json`.

### Метрики и алерты

Рекомендуется настроить сбор метрик через Prometheus и алерты в Grafana или аналогичной системе.

**Ключевые метрики для мониторинга:**

1. **Количество новостей за день** – резкое падение может указывать на проблемы с RSS.
2. **Время ответа GigaChat API** – рост latency сигнализирует о проблемах с API.
3. **Ошибки HTTP-запросов** (4xx, 5xx).
4. **Размер базы данных** – предупреждение о переполнении.
5. **Статус блокировки** – длительное удержание блокировки может означать зависший процесс.

**Пример конфигурации Prometheus:**

```yaml
scrape_configs:
  - job_name: 'ma-bot'
    static_configs:
      - targets: ['localhost:8080']
```

### Health-check эндпоинты

Если настроен HTTP-сервер для health-check, можно проверять:

```bash
curl http://localhost:8080/health
```

Ответ `{"status": "ok"}` указывает на работоспособность.

### Проверка работоспособности

1. **Проверка соединения с Telegram**:

   ```bash
   curl -s "https://api.telegram.org/bot${TELEGRAM_BOT_TOKEN}/getMe"
   ```

2. **Проверка соединения с GigaChat**:

   Запустите тестовый скрипт:
   ```bash
   python scripts/smoke_test.py
   ```

3. **Проверка базы данных**:

   ```bash
   sqlite3 data/ma_bot.sqlite3 "SELECT COUNT(*) FROM raw_news;"
   ```

## Резервное копирование базы данных

Рекомендуется настроить регулярное копирование файла `data/ma_bot.sqlite3`. Пример скрипта:

```bash
#!/bin/bash
BACKUP_DIR="/backups/ma_bot"
mkdir -p $BACKUP_DIR
cp /path/to/project/data/ma_bot.sqlite3 $BACKUP_DIR/ma_bot_$(date +\%Y\%m\%d).sqlite3
# Удаление старых бекапов (старше 30 дней)
find $BACKUP_DIR -name "*.sqlite3" -mtime +30 -delete
```

Добавьте скрипт в cron.

### Автоматическое резервное копирование с уведомлением

Можно расширить скрипт для отправки уведомлений в Telegram об успешном/неуспешном бекапе. Пример в `scripts/backup.sh`.

## Автоматическое обновление

Для поддержки актуальной версии рекомендуется настроить автоматическое обновление через CI/CD (GitHub Actions, GitLab CI) или простой скрипт.

### Скрипт обновления `scripts/update.sh`

```bash
#!/bin/bash
set -e

cd /opt/ma-bot
git fetch origin
git reset --hard origin/main
pip install -r requirements.txt
sudo systemctl restart ma-bot
```

Разрешите выполнение и добавьте в cron (например, раз в неделю).

## Устранение неполадок

### 1. Бот не запускается: «Lock acquisition failed»

Файл блокировки уже занят другим процессом. Убедитесь, что предыдущий запуск завершён, или удалите файл `data/ma_bot.lock`.

### 2. Ошибки подключения к GigaChat

- Проверьте переменные окружения `GIGACHAT_AUTH_KEY` или `GIGACHAT_API_KEY`.
- Убедитесь, что OAuth-токен не истёк (автоматическое обновление реализовано).
- В конфигурации `config.json` установите `verify_ssl: false`, если возникают проблемы с SSL.

### 3. Новости не собираются

- Проверьте доступность RSS-лент (можно открыть URL в браузере).
- Увеличьте таймаут HTTP-запросов в `config.json` (раздел `http`).
- Проверьте фильтрацию по ключевым словам (`keywords.json`).

### 4. Telegram-бот не отвечает на команды

- Убедитесь, что токен бота корректен и бот активирован.
- Проверьте, что `TELEGRAM_CHAT_ID` соответствует ID чата, в котором бот состоит.
- Убедитесь, что offset‑файл (`data/telegram_offset.txt`) доступен для записи.

### 5. Высокая загрузка CPU/памяти

- Ограничьте количество одновременно обрабатываемых новостей через `max_items_per_request`.
- Настройте ротацию логов, чтобы избежать разрастания файлов.
- Рассмотрите использование более мощного сервера.

## Обновление

1. Остановите работающие процессы бота.
2. Выполните pull обновлений:

   ```bash
   git pull origin main
   ```

3. Обновите зависимости:

   ```bash
   pip install -r requirements.txt
   ```

4. При необходимости примените миграции базы данных (если схема изменилась).
5. Перезапустите сервисы.

## Контакты и поддержка

- Архитектурный план: `plans/production_architecture_plan.md`
- Исходный код: `ma_bot/`
- Вопросы и предложения: обратитесь к разработчику.

---

*Последнее обновление: 2025-02-09*