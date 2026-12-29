from unittest.mock import AsyncMock, Mock

import pytest
from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
)
from sqlalchemy.orm import DeclarativeBase

from app import database

# ---------- КОНФИГУРАЦИЯ ДВИЖКА ----------


def test_database_engine_type() -> None:
    """Проверяет использование асинхронного движка."""

    assert isinstance(database.engine, AsyncEngine)


def test_database_engine_driver() -> None:
    """Проверяет использование драйвера asyncpg."""

    assert database.engine.url.drivername == "postgresql+asyncpg"


def test_database_engine_url() -> None:
    """Проверяет соответствие URL настройкам приложения."""

    assert (
        database.engine.url
        == database.settings.database.async_url
    )


def test_database_engine_echo() -> None:
    """Проверяет настройку журналирования SQL-запросов."""

    assert (
        database.engine.echo
        == database.settings.database.echo
    )


# ---------- БАЗОВЫЙ КЛАСС МОДЕЛЕЙ ----------


def test_declarative_base() -> None:
    """Проверяет базовый класс ORM-моделей."""

    assert issubclass(database.Base, DeclarativeBase)


def test_base_metadata() -> None:
    """Проверяет наличие метаданных SQLAlchemy."""

    assert database.Base.metadata is not None


# ---------- ФАБРИКА СЕССИЙ ----------


def test_session_factory_type() -> None:
    """Проверяет тип фабрики асинхронных сессий."""

    assert isinstance(
        database.async_session_maker,
        async_sessionmaker,
    )


@pytest.mark.asyncio
async def test_session_configuration() -> None:
    """Проверяет параметры создаваемой сессии."""

    async with database.async_session_maker() as session:
        assert isinstance(session, AsyncSession)
        assert session.bind is database.engine
        assert session.autoflush is False
        assert session.sync_session.expire_on_commit is False


@pytest.mark.asyncio
async def test_session_independence() -> None:
    """Проверяет создание независимых сессий."""

    async with (
        database.async_session_maker() as first_session,
        database.async_session_maker() as second_session,
    ):
        assert first_session is not second_session
        assert first_session.bind is second_session.bind


# ---------- ЗАВИСИМОСТЬ GET_DB ----------


@pytest.mark.asyncio
async def test_get_db_returns_session() -> None:
    """Проверяет получение асинхронной сессии."""

    async for session in database.get_db():
        assert isinstance(session, AsyncSession)
        assert session.bind is database.engine


@pytest.mark.asyncio
async def test_get_db_yields_once() -> None:
    """Проверяет однократную передачу сессии."""

    sessions = [
        session
        async for session in database.get_db()
    ]

    assert len(sessions) == 1


@pytest.mark.asyncio
async def test_get_db_closes_context(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Проверяет завершение контекста сессии."""

    mock_session = AsyncMock(spec=AsyncSession)

    context = AsyncMock()
    context.__aenter__.return_value = mock_session
    context.__aexit__.return_value = False

    session_factory = Mock(return_value=context)

    monkeypatch.setattr(
        database,
        "async_session_maker",
        session_factory,
    )

    async for session in database.get_db():
        assert session is mock_session

        context.__aexit__.assert_not_awaited()

    session_factory.assert_called_once()

    context.__aenter__.assert_awaited_once()
    context.__aexit__.assert_awaited_once_with(
        None,
        None,
        None,
    )


@pytest.mark.asyncio
async def test_get_db_exception_cleanup(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Проверяет освобождение сессии при исключении."""

    mock_session = AsyncMock(spec=AsyncSession)

    context = AsyncMock()
    context.__aenter__.return_value = mock_session
    context.__aexit__.return_value = False

    session_factory = Mock(return_value=context)

    monkeypatch.setattr(
        database,
        "async_session_maker",
        session_factory,
    )

    generator = database.get_db()

    session = await anext(generator)

    assert session is mock_session

    error = RuntimeError("Database operation failed")

    with pytest.raises(
        RuntimeError,
        match="Database operation failed",
    ):
        await generator.athrow(error)

    context.__aexit__.assert_awaited_once()

    args = context.__aexit__.await_args.args

    assert args[0] is RuntimeError
    assert args[1] is error


@pytest.mark.asyncio
async def test_get_db_no_automatic_commit(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Проверяет отсутствие автоматического commit."""

    mock_session = AsyncMock(spec=AsyncSession)

    context = AsyncMock()
    context.__aenter__.return_value = mock_session
    context.__aexit__.return_value = False

    monkeypatch.setattr(
        database,
        "async_session_maker",
        Mock(return_value=context),
    )

    async for session in database.get_db():
        assert session is mock_session

    mock_session.commit.assert_not_awaited()
