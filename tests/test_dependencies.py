from collections.abc import AsyncGenerator
from unittest.mock import AsyncMock, Mock

import pytest
from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient
from sqlalchemy.ext.asyncio import AsyncSession

from app import database
from app.database import get_db
from app.dependencies import DBSession


# ---------- ФИКСТУРЫ ----------


@pytest.fixture
def mock_session() -> AsyncMock:
    """Создаёт тестовую асинхронную сессию."""

    return AsyncMock(spec=AsyncSession)


@pytest.fixture
def mock_session_factory(
    monkeypatch: pytest.MonkeyPatch,
    mock_session: AsyncMock,
) -> Mock:
    """Подменяет фабрику сессий базы данных."""

    context = AsyncMock()

    context.__aenter__.return_value = mock_session
    context.__aexit__.return_value = False

    factory = Mock(return_value=context)

    monkeypatch.setattr(
        database,
        "async_session_maker",
        factory,
    )

    return factory


# ---------- ВНЕДРЕНИЕ ЗАВИСИМОСТИ ----------


def test_db_dependency_injection(
    app: FastAPI,
    client: TestClient,
    mock_session_factory: Mock,
    mock_session: AsyncMock,
) -> None:
    """Проверяет внедрение сессии через FastAPI."""

    @app.get("/test/database")
    async def endpoint(db: DBSession):
        return {
            "session_received": db is mock_session,
        }

    response = client.get("/test/database")

    assert response.status_code == 200
    assert response.json()["session_received"] is True

    mock_session_factory.assert_called_once()


def test_db_dependency_session_type(
    app: FastAPI,
    client: TestClient,
) -> None:
    """Проверяет тип предоставляемой сессии."""

    @app.get("/test/database")
    async def endpoint(db: DBSession):
        return {
            "is_async_session": isinstance(db, AsyncSession),
        }

    response = client.get("/test/database")

    assert response.status_code == 200
    assert response.json()["is_async_session"] is True


# ---------- КЕШИРОВАНИЕ ВНУТРИ ЗАПРОСА ----------


def test_db_dependency_request_cache(
    app: FastAPI,
    client: TestClient,
    mock_session_factory: Mock,
) -> None:
    """Проверяет повторное использование сессии в одном запросе."""

    @app.get("/test/database")
    async def endpoint(
        first_db: DBSession,
        second_db: DBSession,
    ):
        return {
            "same_session": first_db is second_db,
        }

    response = client.get("/test/database")

    assert response.status_code == 200
    assert response.json()["same_session"] is True

    mock_session_factory.assert_called_once()


# ---------- НЕЗАВИСИМОСТЬ ЗАПРОСОВ ----------


def test_db_dependency_separate_requests(
    app: FastAPI,
    client: TestClient,
) -> None:
    """Проверяет независимость сессий разных запросов."""

    sessions: list[AsyncSession] = []

    @app.get("/test/database")
    async def endpoint(db: DBSession):
        sessions.append(db)

        return {"status": "ok"}

    first_response = client.get("/test/database")
    second_response = client.get("/test/database")

    assert first_response.status_code == 200
    assert second_response.status_code == 200

    assert len(sessions) == 2
    assert sessions[0] is not sessions[1]


# ---------- ОСВОБОЖДЕНИЕ РЕСУРСОВ ----------


def test_db_dependency_cleanup(
    app: FastAPI,
    client: TestClient,
    mock_session_factory: Mock,
) -> None:
    """Проверяет завершение контекста после успешного запроса."""

    @app.get("/test/database")
    async def endpoint(db: DBSession):
        return {"status": "ok"}

    response = client.get("/test/database")

    assert response.status_code == 200

    context = mock_session_factory.return_value

    context.__aenter__.assert_awaited_once()

    context.__aexit__.assert_awaited_once_with(
        None,
        None,
        None,
    )


def test_db_dependency_http_exception(
    app: FastAPI,
    client: TestClient,
    mock_session_factory: Mock,
) -> None:
    """Проверяет освобождение сессии при HTTP-исключении."""

    @app.get("/test/database")
    async def endpoint(db: DBSession):
        raise HTTPException(
            status_code=404,
            detail="ТПА не найден",
        )

    response = client.get("/test/database")

    assert response.status_code == 404

    context = mock_session_factory.return_value

    context.__aexit__.assert_awaited_once()

    args = context.__aexit__.await_args.args

    assert args[0] is HTTPException
    assert args[1].status_code == 404


def test_db_dependency_unhandled_exception(
    app: FastAPI,
    mock_session_factory: Mock,
) -> None:
    """Проверяет освобождение сессии при внутренней ошибке."""

    @app.get("/test/database")
    async def endpoint(db: DBSession):
        raise RuntimeError("Unexpected database error")

    with TestClient(
        app,
        raise_server_exceptions=False,
    ) as client:
        response = client.get("/test/database")

    assert response.status_code == 500

    context = mock_session_factory.return_value

    context.__aexit__.assert_awaited_once()

    args = context.__aexit__.await_args.args

    assert args[0] is RuntimeError


# ---------- ПОДМЕНА ЗАВИСИМОСТИ ----------


def test_db_dependency_override(
    app: FastAPI,
    client: TestClient,
    mock_session: AsyncMock,
    mock_session_factory: Mock,
) -> None:
    """Проверяет возможность подмены зависимости FastAPI."""

    async def override_get_db() -> AsyncGenerator[AsyncSession, None]:
        yield mock_session

    app.dependency_overrides[get_db] = override_get_db

    @app.get("/test/database")
    async def endpoint(db: DBSession):
        return {
            "overridden": db is mock_session,
        }

    try:
        response = client.get("/test/database")

        assert response.status_code == 200
        assert response.json()["overridden"] is True

        mock_session_factory.assert_not_called()

    finally:
        app.dependency_overrides.pop(get_db, None)
