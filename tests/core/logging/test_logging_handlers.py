import json
import logging
import sys
from collections.abc import Iterator
from logging.handlers import QueueListener, TimedRotatingFileHandler
from pathlib import Path
from queue import Queue

import pytest

from app.core.config import LoggingSettings
from app.core.logging import (
    _create_console_handler,
    _create_file_handlers,
    _get_shared_processors,
)


# ---------- ФИКСТУРЫ ----------


@pytest.fixture
def logging_settings(tmp_path: Path) -> LoggingSettings:
    """Создаёт настройки логирования для временной директории."""

    return LoggingSettings(
        directory=tmp_path / "logs",
        console_enabled=False,
        file_enabled=True,
    )


@pytest.fixture
def file_handlers(
    logging_settings: LoggingSettings,
) -> Iterator[list[logging.Handler]]:
    """Создаёт файловые обработчики и закрывает их после теста."""

    handlers = _create_file_handlers(
        settings=logging_settings,
        processors=_get_shared_processors(),
    )

    try:
        yield handlers
    finally:
        for handler in handlers:
            handler.flush()
            handler.close()


@pytest.fixture
def listener(
    file_handlers: list[logging.Handler],
) -> QueueListener:
    """Создаёт обработчик распределения событий."""

    return QueueListener(
        Queue(),
        *file_handlers,
        respect_handler_level=True,
    )


# ---------- ВСПОМОГАТЕЛЬНЫЕ ФУНКЦИИ ----------


def create_record(
    name: str = "app.main",
    level: int = logging.INFO,
    message: str = "application_started",
) -> logging.LogRecord:
    """Создаёт тестовую запись журнала."""

    return logging.LogRecord(
        name=name,
        level=level,
        pathname=__file__,
        lineno=1,
        msg=message,
        args=(),
        exc_info=None,
    )


def read_events(filepath: Path) -> list[dict]:
    """Читает JSON-события из файла журнала."""

    if not filepath.exists():
        return []

    with filepath.open(encoding="utf-8") as file:
        return [
            json.loads(line)
            for line in file
            if line.strip()
        ]


# ---------- СОЗДАНИЕ ОБРАБОТЧИКОВ ----------


def test_file_handlers_count(
    file_handlers: list[logging.Handler],
) -> None:
    """Проверяет количество файловых обработчиков."""

    assert len(file_handlers) == 5


def test_file_handlers_type(
    file_handlers: list[logging.Handler],
) -> None:
    """Проверяет тип файловых обработчиков."""

    assert all(
        isinstance(handler, TimedRotatingFileHandler)
        for handler in file_handlers
    )


def test_logging_directory_created(
    logging_settings: LoggingSettings,
    file_handlers: list[logging.Handler],
) -> None:
    """Проверяет создание директории журналов."""

    assert logging_settings.directory.exists()
    assert logging_settings.directory.is_dir()


def test_log_files_created_lazily(
    logging_settings: LoggingSettings,
    file_handlers: list[logging.Handler],
) -> None:
    """Проверяет отложенное создание файлов журналов."""

    assert not list(logging_settings.directory.glob("*.log"))


def test_log_filenames(
    file_handlers: list[logging.Handler],
) -> None:
    """Проверяет имена файлов журналов."""

    filenames = {
        Path(handler.baseFilename).name
        for handler in file_handlers
        if isinstance(handler, TimedRotatingFileHandler)
    }

    assert filenames == {
        "application.log",
        "monitoring.log",
        "audit.log",
        "access.log",
        "errors.log",
    }


# ---------- СРОКИ ХРАНЕНИЯ ----------


@pytest.mark.parametrize(
    ("filename", "expected_retention"),
    [
        ("application.log", 30),
        ("monitoring.log", 30),
        ("audit.log", 180),
        ("access.log", 14),
        ("errors.log", 90),
    ],
)
def test_handler_retention(
    file_handlers: list[logging.Handler],
    filename: str,
    expected_retention: int,
) -> None:
    """Проверяет количество сохраняемых архивов."""

    handler = next(
        handler
        for handler in file_handlers
        if isinstance(handler, TimedRotatingFileHandler)
        and Path(handler.baseFilename).name == filename
    )

    assert handler.backupCount == expected_retention


# ---------- РАСПРЕДЕЛЕНИЕ СОБЫТИЙ ----------


@pytest.mark.parametrize(
    ("logger_name", "expected_file"),
    [
        ("app.main", "application.log"),
        ("app.database", "application.log"),
        ("app.services.auth_service", "application.log"),
        ("app.monitoring", "monitoring.log"),
        ("app.monitoring.imm", "monitoring.log"),
        ("app.monitoring.loader", "monitoring.log"),
        ("app.audit", "audit.log"),
        ("app.audit.users", "audit.log"),
        ("app.access", "access.log"),
        ("app.access.http", "access.log"),
    ],
)
def test_event_routing(
    listener: QueueListener,
    logging_settings: LoggingSettings,
    logger_name: str,
    expected_file: str,
) -> None:
    """Проверяет распределение событий по журналам."""

    record = create_record(
        name=logger_name,
        message="test_event",
    )

    listener.handle(record)

    files = list(logging_settings.directory.glob("*.log"))

    assert len(files) == 1
    assert files[0].name == expected_file

    events = read_events(files[0])

    assert len(events) == 1
    assert events[0]["event"] == "test_event"
    assert events[0]["logger"] == logger_name


# ---------- ЖУРНАЛ ОШИБОК ----------


@pytest.mark.parametrize(
    ("logger_name", "expected_file"),
    [
        ("app.main", "application.log"),
        ("app.monitoring", "monitoring.log"),
        ("app.audit", "audit.log"),
        ("app.access", "access.log"),
    ],
)
@pytest.mark.parametrize(
    "level",
    [logging.ERROR, logging.CRITICAL],
)
def test_error_event_routing(
    listener: QueueListener,
    logging_settings: LoggingSettings,
    logger_name: str,
    expected_file: str,
    level: int,
) -> None:
    """Проверяет запись ошибок в основной и специализированный журналы."""

    record = create_record(
        name=logger_name,
        level=level,
        message="test_error",
    )

    listener.handle(record)

    directory = logging_settings.directory

    filenames = {
        file.name
        for file in directory.glob("*.log")
    }

    assert filenames == {
        expected_file,
        "errors.log",
    }

    primary_events = read_events(directory / expected_file)
    error_events = read_events(directory / "errors.log")

    assert len(primary_events) == 1
    assert len(error_events) == 1

    assert primary_events[0]["event"] == "test_error"
    assert error_events[0]["event"] == "test_error"
    assert error_events[0]["logger"] == logger_name


@pytest.mark.parametrize(
    "level",
    [
        logging.DEBUG,
        logging.INFO,
        logging.WARNING,
    ],
)
def test_low_levels_excluded_from_errors(
    listener: QueueListener,
    logging_settings: LoggingSettings,
    level: int,
) -> None:
    """Проверяет исключение низких уровней из журнала ошибок."""

    record = create_record(level=level)

    listener.handle(record)

    error_file = logging_settings.directory / "errors.log"

    assert not error_file.exists()


# ---------- ФОРМАТ JSON ----------


def test_json_event_structure(
    listener: QueueListener,
    logging_settings: LoggingSettings,
) -> None:
    """Проверяет структуру JSON-события."""

    record = create_record(
        name="app.main",
        message="application_started",
    )

    listener.handle(record)

    events = read_events(
        logging_settings.directory / "application.log"
    )

    assert len(events) == 1

    event = events[0]

    assert event["event"] == "application_started"
    assert event["logger"] == "app.main"
    assert event["level"] == "info"
    assert event["timestamp"]

    assert "_record" not in event
    assert "_from_structlog" not in event


def test_json_unicode(
    listener: QueueListener,
    logging_settings: LoggingSettings,
) -> None:
    """Проверяет сохранение кириллицы в JSON."""

    message = "ТПА №9 начал работу"

    record = create_record(
        name="app.monitoring",
        message=message,
    )

    listener.handle(record)

    filepath = logging_settings.directory / "monitoring.log"

    content = filepath.read_text(encoding="utf-8")

    assert message in content

    events = read_events(filepath)

    assert events[0]["event"] == message


def test_multiple_json_events(
    listener: QueueListener,
    logging_settings: LoggingSettings,
) -> None:
    """Проверяет последовательную запись нескольких событий."""

    for index in range(100):
        record = create_record(
            message=f"event_{index}",
        )

        listener.handle(record)

    events = read_events(
        logging_settings.directory / "application.log"
    )

    assert len(events) == 100

    assert [event["event"] for event in events] == [
        f"event_{index}"
        for index in range(100)
    ]


# ---------- ВРЕМЕННАЯ МЕТКА ----------


def test_json_timestamp_utc(
    listener: QueueListener,
    logging_settings: LoggingSettings,
) -> None:
    """Проверяет использование UTC в журнале."""

    record = create_record()

    listener.handle(record)

    events = read_events(
        logging_settings.directory / "application.log"
    )

    timestamp = events[0]["timestamp"]

    assert timestamp.endswith("Z")


# ---------- ЗАПИСЬ ИСКЛЮЧЕНИЙ ----------


def test_exception_traceback(
    listener: QueueListener,
    logging_settings: LoggingSettings,
) -> None:
    """Проверяет сохранение traceback в JSON-журнале."""

    try:
        raise ValueError("Invalid cycle time")

    except ValueError:
        record = logging.LogRecord(
            name="app.monitoring",
            level=logging.ERROR,
            pathname=__file__,
            lineno=1,
            msg="calculation_error",
            args=(),
            exc_info=sys.exc_info(),
        )

    listener.handle(record)

    events = read_events(
        logging_settings.directory / "errors.log"
    )

    assert len(events) == 1

    event = events[0]

    assert event["event"] == "calculation_error"
    assert event["level"] == "error"
    assert "exception" in event

    assert "ValueError" in event["exception"]
    assert "Invalid cycle time" in event["exception"]
    assert "Traceback" in event["exception"]


# ---------- КОНСОЛЬНОЕ ЛОГИРОВАНИЕ ----------


def test_console_handler_created() -> None:
    """Проверяет создание консольного обработчика."""

    handler = _create_console_handler(
        _get_shared_processors()
    )

    try:
        assert isinstance(handler, logging.StreamHandler)
        assert handler.stream is sys.stdout
        assert handler.formatter is not None

    finally:
        handler.close()


def test_console_output(
    capsys: pytest.CaptureFixture[str],
) -> None:
    """Проверяет вывод события в терминал."""

    handler = _create_console_handler(
        _get_shared_processors()
    )

    try:
        record = create_record(
            name="app.main",
            message="application_started",
        )

        handler.handle(record)

        captured = capsys.readouterr()

        assert "application_started" in captured.out
        assert "app.main" in captured.out
        assert "info" in captured.out.lower()

    finally:
        handler.close()
