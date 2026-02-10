#!/bin/bash

# Скрипт резервного копирования базы данных Daily M&A News Bot
# Использование:
#   ./scripts/backup.sh                    – создать бекап в директорию по умолчанию
#   ./scripts/backup.sh /путь/к/бекапам    – указать целевую директорию

set -euo pipefail

cd "$(dirname "$0")/.."

PROJECT_ROOT=$(pwd)
DEFAULT_BACKUP_DIR="${BACKUP_DIR:-$PROJECT_ROOT/data/backups}"
DB_PATH="${DB_PATH:-$PROJECT_ROOT/data/ma_bot.sqlite3}"
LOG_FILE="${LOG_FILE:-$PROJECT_ROOT/logs/backup.log}"

# Целевая директория бекапов
TARGET_DIR="${1:-$DEFAULT_BACKUP_DIR}"

# Проверка существования базы данных
if [ ! -f "$DB_PATH" ]; then
    echo "Ошибка: файл базы данных не найден: $DB_PATH"
    exit 1
fi

# Создание директории бекапов
mkdir -p "$TARGET_DIR"

# Генерация имени файла бекапа
TIMESTAMP=$(date +"%Y%m%d_%H%M%S")
BACKUP_FILE="$TARGET_DIR/ma_bot_${TIMESTAMP}.sqlite3"
BACKUP_ZIP="$TARGET_DIR/ma_bot_${TIMESTAMP}.zip"

# Логирование
log() {
    echo "[$(date '+%Y-%m-%d %H:%M:%S')] $1" | tee -a "$LOG_FILE"
}

log "Начало резервного копирования базы данных"

# Копирование базы данных
cp "$DB_PATH" "$BACKUP_FILE"

if [ $? -eq 0 ]; then
    log "Бекап создан: $BACKUP_FILE ($(du -h "$BACKUP_FILE" | cut -f1))"
else
    log "Ошибка при копировании базы данных"
    exit 1
fi

# Опциональное сжатие
COMPRESS="${COMPRESS:-true}"
if [ "$COMPRESS" = "true" ]; then
    zip -q -j "$BACKUP_ZIP" "$BACKUP_FILE"
    if [ $? -eq 0 ]; then
        rm "$BACKUP_FILE"
        log "Бекап сжат: $BACKUP_ZIP ($(du -h "$BACKUP_ZIP" | cut -f1))"
        BACKUP_FILE="$BACKUP_ZIP"
    else
        log "Предупреждение: не удалось сжать бекап, оставляем несжатый файл"
    fi
fi

# Удаление старых бекапов (если задан срок хранения)
RETENTION_DAYS="${RETENTION_DAYS:-30}"
if [ "$RETENTION_DAYS" -gt 0 ]; then
    find "$TARGET_DIR" -name "ma_bot_*" \( -name "*.sqlite3" -o -name "*.zip" \) -mtime +"$RETENTION_DAYS" -delete 2>/dev/null | while read -r file; do
        log "Удалён устаревший бекап: $file"
    done
fi

# Отправка уведомления в Telegram (опционально)
SEND_TELEGRAM="${SEND_TELEGRAM:-false}"
if [ "$SEND_TELEGRAM" = "true" ] && [ -n "${TELEGRAM_BOT_TOKEN:-}" ] && [ -n "${TELEGRAM_CHAT_ID:-}" ]; then
    BACKUP_SIZE=$(du -h "$BACKUP_FILE" | cut -f1)
    MESSAGE="✅ Резервное копирование базы данных завершено
🗓️ Дата: $(date '+%d.%m.%Y %H:%M')
📦 Файл: $(basename "$BACKUP_FILE")
📏 Размер: $BACKUP_SIZE
📂 Всего бекапов: $(find "$TARGET_DIR" -name "ma_bot_*" \( -name "*.sqlite3" -o -name "*.zip" \) | wc -l)"

    curl -s -X POST "https://api.telegram.org/bot${TELEGRAM_BOT_TOKEN}/sendMessage" \
        -d chat_id="$TELEGRAM_CHAT_ID" \
        -d text="$MESSAGE" \
        -d parse_mode="Markdown" >/dev/null 2>&1

    if [ $? -eq 0 ]; then
        log "Уведомление отправлено в Telegram"
    else
        log "Ошибка отправки уведомления в Telegram"
    fi
fi

log "Резервное копирование успешно завершено"
exit 0