#!/bin/bash

# Скрипт обновления Daily M&A News Bot
# Выполняет pull из Git, обновление зависимостей, перезапуск службы.
# Использование:
#   ./scripts/update.sh [--dry-run] [--no-restart] [--rollback]

set -euo pipefail

cd "$(dirname "$0")/.."

PROJECT_ROOT=$(pwd)
VENV_PATH="${VENV_PATH:-$PROJECT_ROOT/.venv}"
LOG_FILE="${LOG_FILE:-$PROJECT_ROOT/logs/update.log}"
SERVICE_NAME="${SERVICE_NAME:-ma-bot}"  # имя systemd-сервиса (если используется)
USE_SYSTEMD="${USE_SYSTEMD:-true}"      # использовать systemd для перезапуска

# Параметры
DRY_RUN=false
NO_RESTART=false
ROLLBACK=false

while [[ $# -gt 0 ]]; do
    case $1 in
        --dry-run)
            DRY_RUN=true
            shift
            ;;
        --no-restart)
            NO_RESTART=true
            shift
            ;;
        --rollback)
            ROLLBACK=true
            shift
            ;;
        *)
            echo "Неизвестный параметр: $1"
            echo "Использование: $0 [--dry-run] [--no-restart] [--rollback]"
            exit 1
            ;;
    esac
done

# Логирование
log() {
    echo "[$(date '+%Y-%m-%d %H:%M:%S')] $1" | tee -a "$LOG_FILE"
}

log "=== Начало процесса обновления ==="
log "Проект: $PROJECT_ROOT"
log "DRY_RUN: $DRY_RUN, ROLLBACK: $ROLLBACK, NO_RESTART: $NO_RESTART"

# Проверка наличия Git репозитория
if [ ! -d .git ]; then
    log "Ошибка: директория не является Git репозиторием"
    exit 1
fi

# Проверка виртуального окружения
if [ ! -d "$VENV_PATH" ]; then
    log "Виртуальное окружение не найдено: $VENV_PATH"
    exit 1
fi

# Активация виртуального окружения
source "$VENV_PATH/bin/activate"

# Функция для выполнения команды с учётом DRY_RUN
run() {
    if [ "$DRY_RUN" = true ]; then
        log "DRY RUN: $*"
    else
        log "Исполнение: $*"
        "$@"
    fi
}

# Откат к предыдущему коммиту
if [ "$ROLLBACK" = true ]; then
    log "Выполняется откат к предыдущему коммиту..."
    run git revert --no-edit HEAD
    run git pull origin main
    run pip install -r requirements.txt
    if [ "$USE_SYSTEMD" = true ] && [ "$NO_RESTART" = false ]; then
        log "Перезапуск службы $SERVICE_NAME..."
        run sudo systemctl restart "$SERVICE_NAME"
    fi
    log "Откат завершён"
    exit 0
fi

# Проверка наличия изменений в удалённом репозитории
log "Проверка обновлений в удалённом репозитории..."
run git fetch origin

LOCAL_COMMIT=$(git rev-parse HEAD)
REMOTE_COMMIT=$(git rev-parse origin/main)

if [ "$LOCAL_COMMIT" = "$REMOTE_COMMIT" ]; then
    log "Локальная копия актуальна, обновление не требуется"
    exit 0
fi

log "Обнаружены новые коммиты:"
run git log --oneline "$LOCAL_COMMIT..$REMOTE_COMMIT"

if [ "$DRY_RUN" = true ]; then
    log "DRY RUN: обновление не будет применено"
    exit 0
fi

# Создание бекапа конфигурационных файлов
BACKUP_DIR="$PROJECT_ROOT/data/backups/$(date +%Y%m%d_%H%M%S)"
mkdir -p "$BACKUP_DIR"
cp -f config.json keywords.json .env 2>/dev/null || true
log "Бекап конфигов создан в $BACKUP_DIR"

# Обновление кода
log "Обновление кода из Git..."
run git reset --hard origin/main
run git pull origin main

# Обновление зависимостей
log "Обновление зависимостей Python..."
run pip install -r requirements.txt

# Применение миграций базы данных (если есть)
if [ -f "manage.py" ]; then
    log "Применение миграций Django..."
    run python manage.py migrate
fi

# Перезапуск службы
if [ "$NO_RESTART" = false ]; then
    if [ "$USE_SYSTEMD" = true ]; then
        log "Перезапуск службы $SERVICE_NAME через systemd..."
        run sudo systemctl restart "$SERVICE_NAME"
        sleep 2
        run sudo systemctl status "$SERVICE_NAME" --no-pager
    else
        log "Перезапуск через supervisor или прямое управление процессом не реализован"
        log "Пожалуйста, перезапустите бота вручную"
    fi
else
    log "Перезапуск отключён (NO_RESTART=true)"
fi

# Проверка работоспособности
log "Проверка работоспособности..."
if curl -s http://localhost:8080/health 2>/dev/null | grep -q ok; then
    log "Health-check пройден"
else
    log "Предупреждение: health-check не прошёл, возможно бот ещё не запустился"
fi

log "=== Обновление успешно завершено ==="

# Отправка уведомления в Telegram (опционально)
SEND_TELEGRAM="${SEND_TELEGRAM:-false}"
if [ "$SEND_TELEGRAM" = "true" ] && [ -n "${TELEGRAM_BOT_TOKEN:-}" ] && [ -n "${TELEGRAM_CHAT_ID:-}" ]; then
    COMMITS=$(git log --oneline "$LOCAL_COMMIT..$REMOTE_COMMIT" | head -5)
    MESSAGE="🔄 Бот обновлён
📦 Версия: $(git describe --tags 2>/dev/null || git rev-parse --short HEAD)
📝 Последние изменения:
$COMMITS
✅ Система перезапущена"

    curl -s -X POST "https://api.telegram.org/bot${TELEGRAM_BOT_TOKEN}/sendMessage" \
        -d chat_id="$TELEGRAM_CHAT_ID" \
        -d text="$MESSAGE" \
        -d parse_mode="Markdown" >/dev/null 2>&1 && log "Уведомление отправлено в Telegram"
fi

exit 0