import time
from uuid import uuid4

import structlog
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from app.core.config import get_settings

logger = structlog.get_logger("app.access")


class LoggingMiddleware:
    """Регистрирует HTTP-запросы и время их выполнения."""

    def __init__(self, app: ASGIApp) -> None:
        self.app = app
        self.settings = get_settings().logging

    async def __call__(
        self,
        scope: Scope,
        receive: Receive,
        send: Send,
    ) -> None:
        # Обрабатываем только HTTP-запросы
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        request_id = uuid4().hex

        scope.setdefault("state", {})["request_id"] = request_id

        if not self.settings.access_enabled:
            await self.app(scope, receive, send)
            return


        method = scope["method"]
        path = scope["path"]

        client = scope.get("client")
        client_ip = client[0] if client else None

        session = scope.get("session", {})
        user = session.get("user") or {}
        username = user.get("username")

        status_code = 500
        failed = False

        start_time = time.perf_counter()

        # Привязываем идентификатор к контексту запроса
        tokens = structlog.contextvars.bind_contextvars(
            request_id=request_id,
        )

        async def send_wrapper(message: Message) -> None:
            """Перехватывает начало HTTP-ответа."""

            nonlocal status_code

            if message["type"] == "http.response.start":
                status_code = message["status"]

                headers = list(message.get("headers", []))

                headers.append(
                    (b"x-request-id", request_id.encode("ascii"))
                )

                message = {
                    **message,
                    "headers": headers,
                }

            await send(message)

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
            try:
                duration_ms = round(
                    (time.perf_counter() - start_time) * 1000,
                    2,
                )

                # Учитываем успешный вход пользователя
                current_user = session.get("user") or {}

                username = current_user.get(
                    "username",
                    username,
                )

                is_static = path.startswith("/static/")

                if (
                    self.settings.log_static_files
                    or not is_static
                    or status_code >= 400
                    or failed
                ):
                    self._log_request(
                        method=method,
                        path=path,
                        status_code=status_code,
                        duration_ms=duration_ms,
                        client_ip=client_ip,
                        username=username,
                        failed=failed,
                    )

            finally:
                structlog.contextvars.reset_contextvars(**tokens)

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
