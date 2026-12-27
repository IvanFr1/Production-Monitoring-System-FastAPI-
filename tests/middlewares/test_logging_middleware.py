import asyncio
from unittest.mock import AsyncMock, Mock

import pytest
import structlog
from fastapi import FastAPI, Request, Response
from fastapi.testclient import TestClient

from app.core.config import get_settings
from app.middlewares import logging_middleware
from app.middlewares.logging_middleware import LoggingMiddleware

# ---------- ФИКСТУРЫ ----------


@pytest.fixture
def mock_logger(monkeypatch: pytest.MonkeyPatch) -> Mock:
    """Подменяет настоящий логгер для проверки вызовов."""

    mocked_logger = Mock()

    monkeypatch.setattr(
        logging_middleware,
        "logger",
        mocked_logger,
    )

    return mocked_logger


@pytest.fixture(autouse=True)
def logging_settings(monkeypatch: pytest.MonkeyPatch) -> None:
    """Устанавливает предсказуемые настройки логирования."""

    settings = get_settings().logging

    monkeypatch.setattr(settings, "access_enabled", True)
    monkeypatch.setattr(settings, "log_static_files", False)
    monkeypatch.setattr(settings, "slow_request_ms", 10000)


# ---------- REQUEST ID ----------


def test_request_id(
    app: FastAPI,
    client: TestClient,
) -> None:
    """Проверяет генерацию и передачу Request ID."""

    @app.get("/test")
    async def endpoint(request: Request):
        return {"request_id": request.state.request_id}

    response = client.get("/test")

    request_id = response.headers["x-request-id"]

    assert response.status_code == 200
    assert len(request_id) == 32
    assert request_id == response.json()["request_id"]


def test_request_id_not_duplicated(
    app: FastAPI,
    client: TestClient,
) -> None:
    """Проверяет отсутствие дублирования заголовка."""

    @app.get("/test")
    async def endpoint(response: Response):
        response.headers["X-Request-ID"] = "old-id"
        return {"status": "ok"}

    response = client.get("/test")

    headers = response.headers.get_list("x-request-id")

    assert len(headers) == 1
    assert headers[0] != "old-id"


# ---------- ОТКЛЮЧЕНИЕ ACCESS LOGS ----------


def test_access_logging_disabled(
    app: FastAPI,
    client: TestClient,
    mock_logger: Mock,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Проверяет работу при отключённом журналировании запросов."""

    monkeypatch.setattr(
        get_settings().logging,
        "access_enabled",
        False,
    )

    @app.get("/test")
    async def endpoint(request: Request):
        return {"request_id": request.state.request_id}

    response = client.get("/test")

    assert response.status_code == 200
    assert response.headers["x-request-id"]
    assert response.json()["request_id"] == response.headers["x-request-id"]

    mock_logger.info.assert_not_called()
    mock_logger.warning.assert_not_called()
    mock_logger.error.assert_not_called()


# ---------- УРОВНИ ЛОГИРОВАНИЯ ----------


@pytest.mark.parametrize(
    ("status_code", "expected_level"),
    [
        (200, "info"),
        (201, "info"),
        (400, "warning"),
        (403, "warning"),
        (404, "warning"),
        (500, "error"),
        (503, "error"),
    ],
)
def test_http_log_level(
    app: FastAPI,
    client: TestClient,
    mock_logger: Mock,
    status_code: int,
    expected_level: str,
) -> None:
    """Проверяет выбор уровня логирования."""

    @app.get("/test")
    async def endpoint():
        return Response(status_code=status_code)

    response = client.get("/test")

    assert response.status_code == status_code

    log_method = getattr(mock_logger, expected_level)

    log_method.assert_called_once()

    args, kwargs = log_method.call_args

    assert args[0] == "http_request"
    assert kwargs["method"] == "GET"
    assert kwargs["path"] == "/test"
    assert kwargs["status_code"] == status_code
    assert kwargs["duration_ms"] >= 0


# ---------- МЕДЛЕННЫЕ ЗАПРОСЫ ----------


def test_slow_request(
    app: FastAPI,
    client: TestClient,
    mock_logger: Mock,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Проверяет регистрацию медленного запроса."""

    monkeypatch.setattr(
        get_settings().logging,
        "slow_request_ms",
        1000,
    )

    # Имитируем выполнение запроса продолжительностью 2 секунды
    fake_time = Mock()
    fake_time.perf_counter.side_effect = [100.0, 102.0]

    monkeypatch.setattr(
        logging_middleware,
        "time",
        fake_time,
    )

    @app.get("/test")
    async def endpoint():
        return {"status": "ok"}

    response = client.get("/test")

    assert response.status_code == 200

    mock_logger.warning.assert_called_once()

    args, kwargs = mock_logger.warning.call_args

    assert args[0] == "http_slow_request"
    assert kwargs["duration_ms"] == 2000.0


# ---------- СТАТИЧЕСКИЕ ФАЙЛЫ ----------


def test_static_files_ignored(
    app: FastAPI,
    client: TestClient,
    mock_logger: Mock,
) -> None:
    """Проверяет игнорирование успешных запросов статики."""

    @app.get("/static/test.css")
    async def endpoint():
        return Response(status_code=200)

    response = client.get("/static/test.css")

    assert response.status_code == 200
    assert response.headers["x-request-id"]

    mock_logger.info.assert_not_called()
    mock_logger.warning.assert_not_called()
    mock_logger.error.assert_not_called()


def test_static_files_logged(
    app: FastAPI,
    client: TestClient,
    mock_logger: Mock,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Проверяет включение логирования статических файлов."""

    monkeypatch.setattr(
        get_settings().logging,
        "log_static_files",
        True,
    )

    @app.get("/static/test.css")
    async def endpoint():
        return Response(status_code=200)

    response = client.get("/static/test.css")

    assert response.status_code == 200

    mock_logger.info.assert_called_once()


def test_static_file_not_found(
    client: TestClient,
    mock_logger: Mock,
) -> None:
    """Проверяет регистрацию ошибки получения статики."""

    response = client.get("/static/missing.css")

    assert response.status_code == 404

    mock_logger.warning.assert_called_once()


# ---------- НЕПРЕДВИДЕННЫЕ ИСКЛЮЧЕНИЯ ----------


@pytest.mark.parametrize("access_enabled", [True, False])
def test_unhandled_exception_logged(
    app: FastAPI,
    mock_logger: Mock,
    monkeypatch: pytest.MonkeyPatch,
    access_enabled: bool,
) -> None:
    """Проверяет регистрацию исключений независимо от access logs."""

    monkeypatch.setattr(
        get_settings().logging,
        "access_enabled",
        access_enabled,
    )

    @app.get("/test/error")
    async def endpoint():
        raise RuntimeError("Unexpected error")

    with TestClient(
        app,
        raise_server_exceptions=False,
    ) as client:
        response = client.get("/test/error")

    assert response.status_code == 500
    assert response.headers["x-request-id"]

    mock_logger.exception.assert_called_once()

    args, kwargs = mock_logger.exception.call_args

    assert args[0] == "http_request_exception"
    assert kwargs["path"] == "/test/error"

    if access_enabled:
        mock_logger.error.assert_called_once()
    else:
        mock_logger.error.assert_not_called()


# ---------- КОНТЕКСТ STRUCTLOG ----------


def test_request_context(
    app: FastAPI,
    client: TestClient,
) -> None:
    """Проверяет передачу Request ID в контекст structlog."""

    @app.get("/test/context")
    async def endpoint():
        context = structlog.contextvars.get_contextvars()

        return {"request_id": context.get("request_id")}

    response = client.get("/test/context")

    assert response.status_code == 200

    assert (
        response.json()["request_id"]
        == response.headers["x-request-id"]
    )


@pytest.mark.asyncio
async def test_context_cleanup() -> None:
    """Проверяет восстановление контекста после запроса."""

    async def endpoint(scope, receive, send):
        context = structlog.contextvars.get_contextvars()

        assert context["request_id"] == scope["state"]["request_id"]

        await send(
            {
                "type": "http.response.start",
                "status": 200,
                "headers": [],
            }
        )

        await send(
            {
                "type": "http.response.body",
                "body": b"",
            }
        )

    middleware = LoggingMiddleware(endpoint)

    scope = {
        "type": "http",
        "method": "GET",
        "path": "/test",
    }

    with structlog.contextvars.bound_contextvars(
        request_id="previous-id",
    ):
        await middleware(scope, AsyncMock(), AsyncMock())

        context = structlog.contextvars.get_contextvars()

        assert context["request_id"] == "previous-id"


# ---------- WEBSOCKET И LIFESPAN ----------


@pytest.mark.asyncio
@pytest.mark.parametrize("scope_type", ["websocket", "lifespan"])
async def test_non_http_scope(
    scope_type: str,
    mock_logger: Mock,
) -> None:
    """Проверяет пропуск соединений, не относящихся к HTTP."""

    application = AsyncMock()

    middleware = LoggingMiddleware(application)

    scope = {"type": scope_type}

    receive = AsyncMock()
    send = AsyncMock()

    await middleware(scope, receive, send)

    application.assert_awaited_once_with(
        scope,
        receive,
        send,
    )

    assert "state" not in scope
    assert not mock_logger.mock_calls


# ---------- ПАРАЛЛЕЛЬНЫЕ ЗАПРОСЫ ----------


@pytest.mark.asyncio
async def test_concurrent_requests_context_isolation() -> None:
    """Проверяет изоляцию контекста параллельных запросов."""

    request_ids: list[str] = []
    barrier = asyncio.Barrier(100)

    async def endpoint(scope, receive, send):
        context = structlog.contextvars.get_contextvars()

        request_id = context["request_id"]

        assert request_id == scope["state"]["request_id"]

        # Ожидаем поступления всех запросов
        await barrier.wait()

        current_context = structlog.contextvars.get_contextvars()

        assert current_context["request_id"] == request_id

        request_ids.append(request_id)

        await send(
            {
                "type": "http.response.start",
                "status": 200,
                "headers": [],
            }
        )

        await send(
            {
                "type": "http.response.body",
                "body": b"",
            }
        )

    middleware = LoggingMiddleware(endpoint)

    async def make_request():
        scope = {
            "type": "http",
            "method": "GET",
            "path": "/dashboard",
        }

        await middleware(scope, AsyncMock(), AsyncMock())

    async with asyncio.timeout(5):
        await asyncio.gather(
            *(make_request() for _ in range(100))
        )

    assert len(request_ids) == 100
    assert len(set(request_ids)) == 100

# ---------- АВТОРИЗАЦИЯ ПОЛЬЗОВАТЕЛЯ ----------


@pytest.mark.asyncio
async def test_login_username_logged(
    mock_logger: Mock,
) -> None:
    """Проверяет регистрацию имени пользователя после входа."""

    async def endpoint(scope, receive, send):
        scope["session"]["user"] = {
            "username": "ivan",
            "role": "developer",
        }

        await send(
            {
                "type": "http.response.start",
                "status": 303,
                "headers": [],
            }
        )

        await send(
            {
                "type": "http.response.body",
                "body": b"",
            }
        )

    middleware = LoggingMiddleware(endpoint)

    scope = {
        "type": "http",
        "method": "POST",
        "path": "/users/login/",
        "session": {},
    }

    await middleware(scope, AsyncMock(), AsyncMock())

    mock_logger.info.assert_called_once()

    _, kwargs = mock_logger.info.call_args

    assert kwargs["username"] == "ivan"
    assert kwargs["status_code"] == 303
    assert kwargs["method"] == "POST"

# ---------- ВЫХОД ПОЛЬЗОВАТЕЛЯ ----------


@pytest.mark.asyncio
async def test_logout_username_logged(
    mock_logger: Mock,
) -> None:
    """Проверяет сохранение имени пользователя при выходе."""

    async def endpoint(scope, receive, send):
        scope["session"].clear()

        await send(
            {
                "type": "http.response.start",
                "status": 303,
                "headers": [],
            }
        )

        await send(
            {
                "type": "http.response.body",
                "body": b"",
            }
        )

    middleware = LoggingMiddleware(endpoint)

    scope = {
        "type": "http",
        "method": "GET",
        "path": "/users/logout/",
        "session": {
            "user": {
                "username": "ivan",
                "role": "developer",
            }
        },
    }

    await middleware(scope, AsyncMock(), AsyncMock())

    mock_logger.info.assert_called_once()

    _, kwargs = mock_logger.info.call_args

    assert kwargs["username"] == "ivan"
    assert kwargs["status_code"] == 303
    assert kwargs["path"] == "/users/logout/"

# ---------- ВОССТАНОВЛЕНИЕ КОНТЕКСТА ----------


@pytest.mark.asyncio
async def test_context_cleanup_after_exception(
    mock_logger: Mock,
) -> None:
    """Проверяет восстановление контекста после исключения."""

    async def endpoint(scope, receive, send):
        context = structlog.contextvars.get_contextvars()

        assert context["request_id"] != "previous-id"

        raise RuntimeError("Unexpected application error")

    middleware = LoggingMiddleware(endpoint)

    scope = {
        "type": "http",
        "method": "GET",
        "path": "/test/error",
    }

    with structlog.contextvars.bound_contextvars(
        request_id="previous-id",
    ):
        with pytest.raises(
            RuntimeError,
            match="Unexpected application error",
        ):
            await middleware(scope, AsyncMock(), AsyncMock())

        context = structlog.contextvars.get_contextvars()

        assert context["request_id"] == "previous-id"

    mock_logger.exception.assert_called_once()
