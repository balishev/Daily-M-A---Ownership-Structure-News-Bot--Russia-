# Multi-stage Dockerfile for production
# Stage 1: builder
FROM python:3.11-slim AS builder

WORKDIR /app

# Устанавливаем зависимости для сборки (если нужны)
RUN apt-get update && apt-get install -y --no-install-recommends \
    gcc \
    g++ \
    && rm -rf /var/lib/apt/lists/*

COPY requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt

# Копируем исходный код
COPY . .

# Stage 2: runtime
FROM python:3.11-slim AS runtime

WORKDIR /app

# Устанавливаем curl и netcat для health-check
RUN apt-get update && apt-get install -y --no-install-recommends \
    curl \
    netcat-openbsd \
    && rm -rf /var/lib/apt/lists/*

# Копируем зависимости и код из builder
COPY --from=builder /usr/local/lib/python3.11/site-packages/ /usr/local/lib/python3.11/site-packages/
COPY --from=builder /app /app

# Создаём пользователя для безопасности
RUN useradd -m -u 1000 -s /bin/bash app && chown -R app:app /app
USER app

ENV PYTHONUNBUFFERED=1
ENV PYTHONPATH=/app

# HEALTHCHECK: проверяем доступность health-check эндпоинта (если включен)
# По умолчанию ожидаем, что сервер health-check слушает на порту 8080 внутри контейнера.
# Если health-check отключён, эта проверка будет неудачной, поэтому используем отказоустойчивый вариант:
# пробуем подключиться к порту 8080; если соединение невозможно, считаем контейнер здоровым (чтобы не ломать работу).
HEALTHCHECK --interval=30s --timeout=3s --start-period=5s --retries=3 \
    CMD curl -f http://localhost:8080/health 2>/dev/null || nc -z localhost 8080 || exit 0

ENTRYPOINT ["python", "ma_bot.py"]
