#!/bin/bash

# Скрипт запуска Daily M&A News Bot в production окружении
# Использование: ./scripts/start_prod.sh [режим]
# Режимы:
#   listen    – запуск Telegram-бота для обработки команд (по умолчанию)
#   scheduler – запуск встроенного планировщика задач
#   full      – однократный полный цикл (collect + digest) и выход
#   collect   – только сбор новостей
#   digest    – только формирование и отправка дайджеста

set -euo pipefail

cd "$(dirname "$0")/.."

PROJECT_ROOT=$(pwd)
VENV_PATH="${VENV_PATH:-$PROJECT_ROOT/.venv}"
LOG_DIR="${LOG_DIR:-$PROJECT_ROOT/logs}"
CONFIG_PATH="${MA_BOT_CONFIG:-$PROJECT_ROOT/config.json}"
ENV_FILE="${ENV_FILE:-$PROJECT_ROOT/.env}"

# Проверка наличия Python и виртуального окружения
if [ ! -d "$VENV_PATH" ]; then
    echo "Виртуальное окружение не найдено по пути $VENV_PATH"
    echo "Создайте его командой: python -m venv .venv"
    exit 1
fi

if [ ! -f "$CONFIG_PATH" ]; then
    echo "Конфигурационный файл не найден: $CONFIG_PATH"
    exit 1
fi

# Загрузка переменных окружения из .env (если существует)
if [ -f "$ENV_FILE" ]; then
    echo "Загружаем переменные окружения из $ENV_FILE"
    export $(grep -v '^#' "$ENV_FILE" | xargs)
else
    echo "Файл .env не найден, используются системные переменные окружения"
fi

# Проверка обязательных переменных
if [ -z "${TELEGRAM_BOT_TOKEN:-}" ]; then
    echo "Ошибка: переменная TELEGRAM_BOT_TOKEN не установлена"
    exit 1
fi

if [ -z "${TELEGRAM_CHAT_ID:-}" ]; then
    echo "Ошибка: переменная TELEGRAM_CHAT_ID не установлена"
    exit 1
fi

if [ -z "${GIGACHAT_AUTH_KEY:-}" ] && [ -z "${GIGACHAT_API_KEY:-}" ]; then
    echo "Ошибка: необходимо установить GIGACHAT_AUTH_KEY или GIGACHAT_API_KEY"
    exit 1
fi

# Создание директорий для логов и данных
mkdir -p "$LOG_DIR"
mkdir -p "$PROJECT_ROOT/data"

# Активация виртуального окружения
source "$VENV_PATH/bin/activate"

# Определение режима работы
MODE="${1:-listen}"
case "$MODE" in
    listen|scheduler|full|collect|digest)
        echo "Запуск бота в режиме: $MODE"
        ;;
    *)
        echo "Неизвестный режим: $MODE"
        echo "Допустимые режимы: listen, scheduler, full, collect, digest"
        exit 1
        ;;
esac

# Команда для запуска
if [ "$MODE" = "listen" ]; then
    COMMAND="python ma_bot.py listen"
elif [ "$MODE" = "scheduler" ]; then
    COMMAND="python ma_bot.py scheduler"
else
    COMMAND="python ma_bot.py $MODE"
fi

echo "Исполняем команду: $COMMAND"
echo "Логи пишутся в $LOG_DIR/ma_bot.log"
echo "Для остановки нажмите Ctrl+C"

exec $COMMAND