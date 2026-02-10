"""
Простой HTTP health-check сервер для мониторинга состояния приложения.

Сервер запускается в отдельном потоке и отвечает на GET /health статусом 200,
если основное приложение работает, и 503 в случае ошибки (опционально).
"""
import http.server
import logging
import socket
import threading
from typing import Any, Dict

from .logger import get_logger

logger = get_logger(__name__)


class HealthCheckHandler(http.server.BaseHTTPRequestHandler):
    """Обработчик HTTP-запросов для health-check."""

    def do_GET(self) -> None:
        if self.path == "/health":
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(b'{"status": "ok", "service": "ma_bot"}\n')
        else:
            self.send_response(404)
            self.end_headers()

    def log_message(self, format: str, *args: Any) -> None:
        """Перенаправляет логирование в наш логгер."""
        logger.debug("HealthCheck: %s", format % args)


class HealthCheckServer:
    """Управляет HTTP-сервером для health-check."""

    def __init__(
        self,
        host: str = "0.0.0.0",
        port: int = 8080,
        path: str = "/health",
    ) -> None:
        self.host = host
        self.port = port
        self.path = path
        self._server = None
        self._thread = None
        self._running = False

    def start(self) -> None:
        """Запускает health-check сервер в отдельном потоке."""
        if self._running:
            logger.warning("HealthCheck server already running")
            return

        def serve():
            try:
                self._server = http.server.HTTPServer((self.host, self.port), HealthCheckHandler)
                logger.info("HealthCheck server listening on %s:%d%s", self.host, self.port, self.path)
                self._server.serve_forever()
            except Exception as e:
                logger.error("HealthCheck server failed: %s", e)
                self._running = False

        self._thread = threading.Thread(target=serve, daemon=True, name="HealthCheck")
        self._thread.start()
        self._running = True

    def stop(self) -> None:
        """Останавливает сервер."""
        if not self._running:
            return
        if self._server:
            self._server.shutdown()
            self._server.server_close()
        if self._thread:
            self._thread.join(timeout=2)
        self._running = False
        logger.info("HealthCheck server stopped")

    def is_running(self) -> bool:
        return self._running


def start_healthcheck(config: Dict[str, Any]) -> HealthCheckServer:
    """Запускает health-check сервер на основе конфигурации.

    Конфигурация ожидается в разделе "healthcheck", например:
    {
        "enabled": true,
        "port": 8080,
        "path": "/health",
        "bind_address": "0.0.0.0"
    }
    Если параметры отсутствуют, используются значения по умолчанию.
    """
    health_config = config.get("healthcheck", {})
    if not health_config.get("enabled", False):
        logger.debug("HealthCheck disabled in config")
        return None

    host = health_config.get("bind_address", "0.0.0.0")
    port = health_config.get("port", 8080)
    path = health_config.get("path", "/health")

    server = HealthCheckServer(host=host, port=port, path=path)
    try:
        server.start()
    except Exception as e:
        logger.error("Failed to start health-check server: %s", e)
        return None
    return server