import time
from uuid import uuid4

import structlog
from starlette.datastructures import MutableHeaders
from starlette.types import ASGIApp, Message, Receive, Scope, Send
from structlog.contextvars import bound_contextvars

from app.core.config import get_settings

logger = structlog.get_logger("app.access")


class LoggingMiddleware:
    """Регистрирует HTTP-запросы и управляет контекстом логирования."""

    def __init__(self, app: ASGIApp) -> None:
        self.app = app
        self.settings = get_settings().logging

    async def __call__(
        self,
        scope: Scope,
        receive: Receive,
        send: Send,
    ) -> None:
        # Пропускаем WebSocket и lifespan
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        # Создаём уникальный идентификатор запроса
        request_id = uuid4().hex

        scope.setdefault("state", {})["request_id"] = request_id

        method = scope["method"]
        path = scope["path"]

        client = scope.get("client")
        client_ip = client[0] if client else None

        # Получаем пользователя до обработки запроса
        session = scope.get("session", {})
        user = session.get("user") or {}
        username = user.get("username")

        status_code = 500
        failed = False

        start_time = time.perf_counter()

        async def send_wrapper(message: Message) -> None:
            """Перехватывает начало HTTP-ответа."""

            nonlocal status_code

            if message["type"] == "http.response.start":
                status_code = message["status"]

                headers = MutableHeaders(scope=message)
                headers["X-Request-ID"] = request_id

            await send(message)

        # Привязываем Request ID ко всем логам текущего запроса
        with bound_contextvars(request_id=request_id):
            try:
                await self.app(scope, receive, send_wrapper)

            except Exception:
                failed = True

                logger.exception(
                    "http_request_exception",
                    method=method,
                    path=path,
                    client_ip=client_ip,
                    username=username,
                )

                raise

            finally:
                if self._should_log_request(
                    path=path,
                    status_code=status_code,
                    failed=failed,
                ):
                    duration_ms = round(
                        (time.perf_counter() - start_time) * 1000,
                        2,
                    )

                    # Учитываем вход и выход пользователя
                    current_session = scope.get("session", {})
                    current_user = current_session.get("user") or {}

                    username = current_user.get(
                        "username",
                        username,
                    )

                    self._log_request(
                        method=method,
                        path=path,
                        status_code=status_code,
                        duration_ms=duration_ms,
                        client_ip=client_ip,
                        username=username,
                        failed=failed,
                    )

    def _should_log_request(
        self,
        path: str,
        status_code: int,
        failed: bool,
    ) -> bool:
        """Определяет необходимость записи HTTP-запроса."""

        if not self.settings.access_enabled:
            return False

        if failed or status_code >= 400:
            return True

        return self.settings.log_static_files or not path.startswith("/static/")

    def _log_request(
        self,
        method: str,
        path: str,
        status_code: int,
        duration_ms: float,
        client_ip: str | None,
        username: str | None,
        failed: bool,
    ) -> None:
        """Определяет уровень логирования HTTP-запроса."""

        event_data = {
            "method": method,
            "path": path,
            "status_code": status_code,
            "duration_ms": duration_ms,
            "client_ip": client_ip,
            "username": username,
        }

        if failed or status_code >= 500:
            logger.error(
                "http_request",
                **event_data,
            )

        elif status_code >= 400:
            logger.warning(
                "http_request",
                **event_data,
            )

        elif duration_ms >= self.settings.slow_request_ms:
            logger.warning(
                "http_slow_request",
                **event_data,
            )

        else:
            logger.info(
                "http_request",
                **event_data,
            )
