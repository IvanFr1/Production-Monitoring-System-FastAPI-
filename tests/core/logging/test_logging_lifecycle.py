import json
import logging
from collections.abc import Iterator
from pathlib import Path

import pytest
import structlog

from app.core import logging as app_logging
from app.core.config import LoggingSettings, get_settings
from app.core.logging import (
    StructuredQueueHandler,
    configure_logging,
    get_logging_stats,
    shutdown_logging,
)


# ---------- ФИКСТУРЫ ----------


@pytest.fixture
def logging_settings(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> Iterator[LoggingSettings]:
    """Создаёт изолированное окружение логирования."""

    settings = LoggingSettings(
        directory=tmp_path / "logs",
        console_enabled=False,
        file_enabled=True,
        level="INFO",
        queue_size=5000,
    )

    logger = logging.getLogger("app")

    original_level = logger.level
    original_propagate = logger.propagate
    original_handlers = logger.handlers[:]

    structlog_configured = structlog.is_configured()
    original_config = structlog.get_config().copy()
    original_logger_class = logging.getLoggerClass()

    for handler in original_handlers:
        logger.removeHandler(handler)

    monkeypatch.setattr(
        get_settings(),
        "logging",
        settings,
    )

    shutdown_logging()

    try:
        yield settings

    finally:
        shutdown_logging()

        for handler in logger.handlers[:]:
            logger.removeHandler(handler)
            handler.close()

        for handler in original_handlers:
            logger.addHandler(handler)

        logger.setLevel(original_level)
        logger.propagate = original_propagate

        logging.setLoggerClass(original_logger_class)

        if structlog_configured:
            structlog.configure(**original_config)
        else:
            structlog.reset_defaults()


# ---------- ВСПОМОГАТЕЛЬНЫЕ ФУНКЦИИ ----------


def read_events(filepath: Path) -> list[dict]:
    """Читает структурированные события из журнала."""

    if not filepath.exists():
        return []

    with filepath.open(encoding="utf-8") as file:
        return [
            json.loads(line)
            for line in file
            if line.strip()
        ]


# ---------- НАЧАЛЬНОЕ СОСТОЯНИЕ ----------


def test_logging_initial_state(
    logging_settings: LoggingSettings,
) -> None:
    """Проверяет состояние до запуска логирования."""

    stats = get_logging_stats()

    assert stats["enabled"] is False
    assert stats["queue_size"] == 0
    assert stats["queue_capacity"] == 0
    assert stats["dropped_messages"] == 0


# ---------- ЗАПУСК ЛОГИРОВАНИЯ ----------


def test_logging_startup(
    logging_settings: LoggingSettings,
) -> None:
    """Проверяет запуск системы логирования."""

    configure_logging()

    stats = get_logging_stats()

    assert stats["enabled"] is True
    assert stats["queue_capacity"] == 5000
    assert stats["dropped_messages"] == 0

    logger = logging.getLogger("app")

    assert logger.level == logging.INFO
    assert logger.propagate is False
    assert len(logger.handlers) == 1

    assert isinstance(
        logger.handlers[0],
        StructuredQueueHandler,
    )


def test_logging_background_thread(
    logging_settings: LoggingSettings,
) -> None:
    """Проверяет запуск фонового потока."""

    configure_logging()

    listener = app_logging._listener

    assert listener is not None
    assert listener._thread is not None
    assert listener._thread.is_alive()


# ---------- ПОВТОРНАЯ ИНИЦИАЛИЗАЦИЯ ----------


def test_logging_reconfiguration(
    logging_settings: LoggingSettings,
) -> None:
    """Проверяет повторную инициализацию логирования."""

    configure_logging()

    first_listener = app_logging._listener

    assert first_listener is not None

    first_thread = first_listener._thread

    assert first_thread is not None

    configure_logging()

    second_listener = app_logging._listener

    assert second_listener is not None
    assert second_listener is not first_listener

    assert not first_thread.is_alive()

    logger = logging.getLogger("app")

    assert len(logger.handlers) == 1
    assert get_logging_stats()["enabled"] is True


def test_logging_no_duplicate_messages(
    logging_settings: LoggingSettings,
) -> None:
    """Проверяет отсутствие дублирования сообщений."""

    configure_logging()
    configure_logging()
    configure_logging()

    logger = structlog.get_logger("app.main")

    logger.info("application_started")

    shutdown_logging()

    events = read_events(
        logging_settings.directory / "application.log"
    )

    assert len(events) == 1
    assert events[0]["event"] == "application_started"


# ---------- ОСТАНОВКА ЛОГИРОВАНИЯ ----------


def test_logging_shutdown(
    logging_settings: LoggingSettings,
) -> None:
    """Проверяет корректную остановку логирования."""

    configure_logging()

    listener = app_logging._listener

    assert listener is not None

    thread = listener._thread

    assert thread is not None
    assert thread.is_alive()

    shutdown_logging()

    assert not thread.is_alive()

    assert app_logging._listener is None
    assert app_logging._log_queue is None
    assert app_logging._queue_handler is None

    stats = get_logging_stats()

    assert stats["enabled"] is False
    assert stats["queue_size"] == 0
    assert stats["queue_capacity"] == 0
    assert stats["dropped_messages"] == 0


def test_logging_repeated_shutdown(
    logging_settings: LoggingSettings,
) -> None:
    """Проверяет безопасность повторной остановки."""

    configure_logging()

    shutdown_logging()
    shutdown_logging()
    shutdown_logging()

    assert get_logging_stats()["enabled"] is False

    logger = logging.getLogger("app")

    assert len(logger.handlers) == 1
    assert isinstance(logger.handlers[0], logging.NullHandler)


def test_logging_restart(
    logging_settings: LoggingSettings,
) -> None:
    """Проверяет повторный запуск после остановки."""

    configure_logging()

    logger = structlog.get_logger("app.main")

    logger.info("first_start")

    shutdown_logging()

    configure_logging()

    logger.info("second_start")

    shutdown_logging()

    events = read_events(
        logging_settings.directory / "application.log"
    )

    assert len(events) == 2

    assert events[0]["event"] == "first_start"
    assert events[1]["event"] == "second_start"


# ---------- РЕЖИМЫ ЛОГИРОВАНИЯ ----------


def test_logging_console_only(
    logging_settings: LoggingSettings,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """Проверяет работу только консольного логирования."""

    logging_settings.console_enabled = True
    logging_settings.file_enabled = False

    configure_logging()

    logger = structlog.get_logger("app.main")

    logger.info("console_event")

    shutdown_logging()

    captured = capsys.readouterr()

    assert "console_event" in captured.out
    assert not logging_settings.directory.exists()


def test_logging_file_only(
    logging_settings: LoggingSettings,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """Проверяет работу только файлового логирования."""

    logging_settings.console_enabled = False
    logging_settings.file_enabled = True

    configure_logging()

    logger = structlog.get_logger("app.main")

    logger.info("file_event")

    shutdown_logging()

    captured = capsys.readouterr()

    events = read_events(
        logging_settings.directory / "application.log"
    )

    assert "file_event" not in captured.out
    assert len(events) == 1
    assert events[0]["event"] == "file_event"


def test_logging_fully_disabled(
    logging_settings: LoggingSettings,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """Проверяет полное отключение логирования."""

    logging_settings.console_enabled = False
    logging_settings.file_enabled = False

    configure_logging()

    logger = structlog.get_logger("app.main")

    logger.error("disabled_event")

    stats = get_logging_stats()

    assert stats["enabled"] is False
    assert stats["queue_capacity"] == 0

    captured = capsys.readouterr()

    assert "disabled_event" not in captured.out
    assert "disabled_event" not in captured.err

    assert not logging_settings.directory.exists()

    app_logger = logging.getLogger("app")

    assert len(app_logger.handlers) == 1

    assert isinstance(
        app_logger.handlers[0],
        logging.NullHandler,
    )


def test_logging_console_and_file(
    logging_settings: LoggingSettings,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """Проверяет одновременную запись в файл и терминал."""

    logging_settings.console_enabled = True
    logging_settings.file_enabled = True

    configure_logging()

    logger = structlog.get_logger("app.main")

    logger.info("combined_event")

    shutdown_logging()

    captured = capsys.readouterr()

    events = read_events(
        logging_settings.directory / "application.log"
    )

    assert "combined_event" in captured.out
    assert len(events) == 1
    assert events[0]["event"] == "combined_event"


# ---------- УРОВНИ ЛОГИРОВАНИЯ ----------


@pytest.mark.parametrize(
    ("level", "expected_events"),
    [
        (
            "DEBUG",
            ["debug", "info", "warning", "error", "critical"],
        ),
        (
            "INFO",
            ["info", "warning", "error", "critical"],
        ),
        (
            "WARNING",
            ["warning", "error", "critical"],
        ),
        (
            "ERROR",
            ["error", "critical"],
        ),
        (
            "CRITICAL",
            ["critical"],
        ),
    ],
)
def test_logging_level_filtering(
    logging_settings: LoggingSettings,
    monkeypatch: pytest.MonkeyPatch,
    level: str,
    expected_events: list[str],
) -> None:
    """Проверяет фильтрацию событий по уровню логирования."""

    monkeypatch.setattr(logging_settings, "level", level)

    configure_logging()

    logger = structlog.get_logger("app.main")

    logger.debug("debug")
    logger.info("info")
    logger.warning("warning")
    logger.error("error")
    logger.critical("critical")

    shutdown_logging()

    events = read_events(
        logging_settings.directory / "application.log"
    )

    assert [
        event["event"]
        for event in events
    ] == expected_events


# ---------- СТРУКТУРИРОВАННЫЕ СОБЫТИЯ ----------


def test_structured_logging(
    logging_settings: LoggingSettings,
) -> None:
    """Проверяет сохранение дополнительных полей события."""

    configure_logging()

    logger = structlog.get_logger("app.monitoring")

    logger.info(
        "imm_started",
        imm_number=9,
        mould_number="M-125",
        cycle_time=7.442,
        working=True,
    )

    shutdown_logging()

    events = read_events(
        logging_settings.directory / "monitoring.log"
    )

    assert len(events) == 1

    event = events[0]

    assert event["event"] == "imm_started"
    assert event["imm_number"] == 9
    assert event["mould_number"] == "M-125"
    assert event["cycle_time"] == 7.442
    assert event["working"] is True
    assert event["level"] == "info"
    assert event["logger"] == "app.monitoring"


def test_bound_logger(
    logging_settings: LoggingSettings,
) -> None:
    """Проверяет сохранение привязанных полей логгера."""

    configure_logging()

    logger = structlog.get_logger("app.monitoring").bind(
        imm_number=9,
        mould_number="M-125",
    )

    logger.info("imm_started")
    logger.info("cycle_completed")
    logger.info("imm_stopped")

    shutdown_logging()

    events = read_events(
        logging_settings.directory / "monitoring.log"
    )

    assert len(events) == 3

    for event in events:
        assert event["imm_number"] == 9
        assert event["mould_number"] == "M-125"


# ---------- КОНТЕКСТ ЗАПРОСА ----------


def test_logging_contextvars(
    logging_settings: LoggingSettings,
) -> None:
    """Проверяет передачу контекста через фоновую очередь."""

    configure_logging()

    logger = structlog.get_logger("app.main")

    with structlog.contextvars.bound_contextvars(
        request_id="test-request-123",
    ):
        logger.info("request_started")

    shutdown_logging()

    events = read_events(
        logging_settings.directory / "application.log"
    )

    assert len(events) == 1
    assert events[0]["request_id"] == "test-request-123"


# ---------- СОХРАНЕНИЕ ИСКЛЮЧЕНИЙ ----------


def test_logging_exception_traceback(
    logging_settings: LoggingSettings,
) -> None:
    """Проверяет сохранение исключения через фоновую очередь."""

    configure_logging()

    logger = structlog.get_logger("app.monitoring")

    try:
        raise ValueError("Invalid cycle time")

    except ValueError:
        logger.exception(
            "calculation_error",
            imm_number=9,
        )

    shutdown_logging()

    errors = read_events(
        logging_settings.directory / "errors.log"
    )

    monitoring = read_events(
        logging_settings.directory / "monitoring.log"
    )

    assert len(errors) == 1
    assert len(monitoring) == 1

    event = errors[0]

    assert event["event"] == "calculation_error"
    assert event["imm_number"] == 9
    assert event["level"] == "error"

    assert "exception" in event
    assert "ValueError" in event["exception"]
    assert "Invalid cycle time" in event["exception"]
    assert "Traceback" in event["exception"]


# ---------- СТАТИСТИКА ОЧЕРЕДИ ----------


@pytest.mark.parametrize(
    "queue_size",
    [1, 100, 1000, 5000, 10000],
)
def test_logging_queue_capacity(
    logging_settings: LoggingSettings,
    queue_size: int,
) -> None:
    """Проверяет применение настройки размера очереди."""

    logging_settings.queue_size = queue_size

    configure_logging()

    stats = get_logging_stats()

    assert stats["enabled"] is True
    assert stats["queue_capacity"] == queue_size
    assert stats["queue_size"] == 0
    assert stats["dropped_messages"] == 0


# ---------- КОРРЕКТНОЕ ЗАВЕРШЕНИЕ ----------


def test_shutdown_flushes_all_messages(
    logging_settings: LoggingSettings,
) -> None:
    """Проверяет сохранение сообщений при остановке."""

    logging_settings.queue_size = 5000

    configure_logging()

    logger = structlog.get_logger("app.monitoring")

    total_messages = 1000

    for index in range(total_messages):
        logger.info(
            "cycle_completed",
            imm_number=9,
            counter=index,
        )

    stats = get_logging_stats()

    assert stats["dropped_messages"] == 0

    shutdown_logging()

    events = read_events(
        logging_settings.directory / "monitoring.log"
    )

    assert len(events) == total_messages

    assert [
        event["counter"]
        for event in events
    ] == list(range(total_messages))


# ---------- СТАНДАРТНЫЙ PYTHON LOGGING ----------


def test_standard_python_logging(
    logging_settings: LoggingSettings,
) -> None:
    """Проверяет совместимость со стандартным logging."""

    configure_logging()

    logger = logging.getLogger("app.main")

    logger.info("standard_logging_event")

    shutdown_logging()

    events = read_events(
        logging_settings.directory / "application.log"
    )

    assert len(events) == 1
    assert events[0]["event"] == "standard_logging_event"
    assert events[0]["logger"] == "app.main"
    assert events[0]["level"] == "info"
