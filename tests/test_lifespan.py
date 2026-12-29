import asyncio
from unittest.mock import AsyncMock, Mock

import pytest
from fastapi.testclient import TestClient

from app import main

# ---------- ФИКСТУРЫ ----------


@pytest.fixture
def mock_logging(
    monkeypatch: pytest.MonkeyPatch,
) -> Mock:
    """Изолирует систему логирования."""

    logging_mock = Mock()

    logging_mock.get_stats.return_value = {
        "enabled": True,
        "queue_size": 0,
        "queue_capacity": 5000,
        "dropped_messages": 0,
    }

    monkeypatch.setattr(
        main,
        "configure_logging",
        logging_mock.configure,
    )

    monkeypatch.setattr(
        main,
        "shutdown_logging",
        logging_mock.shutdown,
    )

    monkeypatch.setattr(
        main,
        "get_logging_stats",
        logging_mock.get_stats,
    )

    monkeypatch.setattr(
        main,
        "logger",
        logging_mock.logger,
    )

    return logging_mock


@pytest.fixture
def mock_engine(
    monkeypatch: pytest.MonkeyPatch,
) -> Mock:
    """Изолирует подключение к базе данных."""

    engine = Mock()
    engine.dispose = AsyncMock()

    monkeypatch.setattr(
        main,
        "engine",
        engine,
    )

    return engine


@pytest.fixture
def mock_monitoring(
    monkeypatch: pytest.MonkeyPatch,
) -> AsyncMock:
    """Исключает обращение к реальному оборудованию."""

    monitoring = AsyncMock()

    monkeypatch.setattr(
        main.dashboard_views,
        "poll_all_imms_forever",
        monitoring,
    )

    monkeypatch.setattr(
        main.settings,
        "monitoring_enabled",
        False,
    )

    return monitoring


# ---------- ЗАПУСК ПРИЛОЖЕНИЯ ----------


@pytest.mark.asyncio
async def test_application_startup(
    mock_logging: Mock,
    mock_engine: Mock,
    mock_monitoring: AsyncMock,
) -> None:
    """Проверяет инициализацию приложения."""

    async with main.lifespan(main.app):
        mock_logging.configure.assert_called_once()

        mock_logging.shutdown.assert_not_called()
        mock_engine.dispose.assert_not_awaited()

        mock_logging.logger.info.assert_any_call(
            "application_started",
            app_name=main.app.title,
            debug=main.app.debug,
            monitoring_enabled=False,
        )


# ---------- ОТКЛЮЧЁННЫЙ МОНИТОРИНГ ----------


@pytest.mark.asyncio
async def test_monitoring_disabled(
    mock_logging: Mock,
    mock_engine: Mock,
    mock_monitoring: AsyncMock,
) -> None:
    """Проверяет отсутствие запуска мониторинга."""

    async with main.lifespan(main.app):
        mock_monitoring.assert_not_called()

        mock_logging.logger.info.assert_any_call(
            "monitoring_disabled"
        )

    mock_monitoring.assert_not_called()


# ---------- ВКЛЮЧЁННЫЙ МОНИТОРИНГ ----------


@pytest.mark.asyncio
async def test_monitoring_enabled(
    mock_logging: Mock,
    mock_engine: Mock,
    mock_monitoring: AsyncMock,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Проверяет запуск фонового мониторинга."""

    monkeypatch.setattr(
        main.settings,
        "monitoring_enabled",
        True,
    )

    started = asyncio.Event()

    async def monitor() -> None:
        started.set()

        await asyncio.Event().wait()

    mock_monitoring.side_effect = monitor

    async with asyncio.timeout(5):
        async with main.lifespan(main.app):
            await started.wait()

            mock_monitoring.assert_awaited_once()

            mock_logging.logger.info.assert_any_call(
                "monitoring_task_created",
                poll_interval=main.settings.tpa_poll_interval,
            )


# ---------- ОСТАНОВКА МОНИТОРИНГА ----------


@pytest.mark.asyncio
async def test_monitoring_cancelled(
    mock_logging: Mock,
    mock_engine: Mock,
    mock_monitoring: AsyncMock,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Проверяет отмену фоновой задачи при остановке."""

    monkeypatch.setattr(
        main.settings,
        "monitoring_enabled",
        True,
    )

    started = asyncio.Event()
    cancelled = asyncio.Event()

    async def monitor() -> None:
        started.set()

        try:
            await asyncio.Event().wait()

        except asyncio.CancelledError:
            cancelled.set()
            raise

    mock_monitoring.side_effect = monitor

    async with asyncio.timeout(5):
        async with main.lifespan(main.app):
            await started.wait()

            assert not cancelled.is_set()

    assert cancelled.is_set()

    mock_logging.logger.info.assert_any_call(
        "monitoring_cancellation_requested"
    )


# ---------- ОСВОБОЖДЕНИЕ РЕСУРСОВ ----------


@pytest.mark.asyncio
async def test_database_engine_disposed(
    mock_logging: Mock,
    mock_engine: Mock,
    mock_monitoring: AsyncMock,
) -> None:
    """Проверяет освобождение ресурсов SQLAlchemy."""

    async with main.lifespan(main.app):
        mock_engine.dispose.assert_not_awaited()

    mock_engine.dispose.assert_awaited_once()

    mock_logging.logger.info.assert_any_call(
        "database_engine_disposed"
    )


@pytest.mark.asyncio
async def test_logging_shutdown(
    mock_logging: Mock,
    mock_engine: Mock,
    mock_monitoring: AsyncMock,
) -> None:
    """Проверяет остановку логирования."""

    async with main.lifespan(main.app):
        mock_logging.shutdown.assert_not_called()

    mock_logging.shutdown.assert_called_once()


@pytest.mark.asyncio
async def test_shutdown_statistics(
    mock_logging: Mock,
    mock_engine: Mock,
    mock_monitoring: AsyncMock,
) -> None:
    """Проверяет регистрацию статистики при завершении."""

    async with main.lifespan(main.app):
        pass

    mock_logging.get_stats.assert_called_once()

    mock_logging.logger.info.assert_any_call(
        "application_stopped",
        logging_stats=mock_logging.get_stats.return_value,
    )


# ---------- ПОРЯДОК ЗАВЕРШЕНИЯ ----------


@pytest.mark.asyncio
async def test_shutdown_order(
    mock_logging: Mock,
    mock_engine: Mock,
    mock_monitoring: AsyncMock,
) -> None:
    """Проверяет порядок освобождения ресурсов."""

    events: list[str] = []

    mock_logging.configure.side_effect = (
        lambda: events.append("logging_started")
    )

    mock_engine.dispose.side_effect = (
        lambda: events.append("database_disposed")
    )

    mock_logging.shutdown.side_effect = (
        lambda: events.append("logging_stopped")
    )

    async with main.lifespan(main.app):
        events.append("application_running")

    assert events == [
        "logging_started",
        "application_running",
        "database_disposed",
        "logging_stopped",
    ]


# ---------- АВАРИЙНОЕ ЗАВЕРШЕНИЕ ----------


@pytest.mark.asyncio
async def test_monitoring_failure(
    mock_logging: Mock,
    mock_engine: Mock,
    mock_monitoring: AsyncMock,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Проверяет обработку аварийного завершения мониторинга."""

    monkeypatch.setattr(
        main.settings,
        "monitoring_enabled",
        True,
    )

    mock_monitoring.side_effect = RuntimeError(
        "Monitoring failure"
    )

    with pytest.raises(ExceptionGroup) as exc_info:
        async with asyncio.timeout(5):
            async with main.lifespan(main.app):
                await asyncio.Event().wait()

    assert exc_info.value.subgroup(RuntimeError) is not None

    mock_logging.logger.exception.assert_any_call(
        "application_lifespan_error"
    )

    mock_engine.dispose.assert_awaited_once()
    mock_logging.shutdown.assert_called_once()


@pytest.mark.asyncio
async def test_database_dispose_failure(
    mock_logging: Mock,
    mock_engine: Mock,
    mock_monitoring: AsyncMock,
) -> None:
    """Проверяет обработку ошибки освобождения ресурсов БД."""

    mock_engine.dispose.side_effect = RuntimeError(
        "Database disposal failed"
    )

    with pytest.raises(
        RuntimeError,
        match="Database disposal failed",
    ):
        async with main.lifespan(main.app):
            pass

    mock_logging.logger.exception.assert_any_call(
        "application_shutdown_error"
    )

    mock_logging.shutdown.assert_called_once()


# ---------- ПОВТОРНЫЙ ЗАПУСК ----------


@pytest.mark.asyncio
async def test_application_restart(
    mock_logging: Mock,
    mock_engine: Mock,
    mock_monitoring: AsyncMock,
) -> None:
    """Проверяет повторный запуск и остановку приложения."""

    for _ in range(3):
        async with main.lifespan(main.app):
            pass

    assert mock_logging.configure.call_count == 3
    assert mock_logging.shutdown.call_count == 3
    assert mock_engine.dispose.await_count == 3


# ---------- ИНТЕГРАЦИЯ С FASTAPI ----------


def test_fastapi_lifespan_integration(
    mock_logging: Mock,
    mock_engine: Mock,
    mock_monitoring: AsyncMock,
) -> None:
    """Проверяет запуск lifespan через FastAPI TestClient."""

    with TestClient(main.app):
        mock_logging.configure.assert_called_once()
        mock_logging.shutdown.assert_not_called()

        mock_monitoring.assert_not_called()

    mock_logging.shutdown.assert_called_once()
    mock_engine.dispose.assert_awaited_once()
