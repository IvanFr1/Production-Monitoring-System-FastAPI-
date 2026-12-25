import gzip
import logging
import shutil
import sys
import tempfile
from copy import copy
from logging.handlers import (
    QueueHandler,
    QueueListener,
    TimedRotatingFileHandler,
)
from pathlib import Path
from queue import Full, Queue

import structlog
from structlog.types import Processor

from app.core.config import LoggingSettings, get_settings


# ---------- СОСТОЯНИЕ СИСТЕМЫ ЛОГИРОВАНИЯ ----------


_listener: QueueListener | None = None
_log_queue: Queue[logging.LogRecord] | None = None
_queue_handler: "StructuredQueueHandler | None" = None


# ---------- ОБРАБОТЧИК ОЧЕРЕДИ ----------


class StructuredQueueHandler(QueueHandler):
    """Передаёт структурированные события в фоновую очередь."""

    def __init__(
        self,
        log_queue: Queue[logging.LogRecord],
    ) -> None:
        super().__init__(log_queue)

        self.dropped_count = 0
        self._accepting = True

    def prepare(
        self,
        record: logging.LogRecord,
    ) -> logging.LogRecord:
        """Подготавливает запись с сохранением структуры события."""

        prepared = copy(record)

        if isinstance(record.msg, dict):
            prepared.msg = record.msg.copy()

            if prepared.msg.get("exc_info") is True:
                prepared.msg["exc_info"] = sys.exc_info()

        return prepared

    def enqueue(self, record: logging.LogRecord) -> None:
        """Добавляет сообщение в очередь без блокировки."""

        if not self._accepting:
            return

        try:
            self.queue.put_nowait(record)

        except Full:
            self.dropped_count += 1

    def stop_accepting(self) -> None:
        """Останавливает приём новых сообщений."""

        self.acquire()

        try:
            self._accepting = False

        finally:
            self.release()


# ---------- ФИЛЬТРЫ ----------


class ApplicationLogFilter(logging.Filter):
    """Исключает специализированные логгеры из общего журнала."""

    excluded_loggers = (
        "app.monitoring",
        "app.audit",
        "app.access",
    )

    def filter(self, record: logging.LogRecord) -> bool:
        return not any(
            record.name == name or record.name.startswith(f"{name}.")
            for name in self.excluded_loggers
        )


# ---------- АРХИВИРОВАНИЕ ----------


def _gzip_namer(default_name: str) -> str:
    """Добавляет расширение gzip к имени архивного файла."""

    return f"{default_name}.gz"


def _gzip_rotator(source: str, destination: str) -> None:
    """Сжимает журнал и удаляет оригинал после архивирования."""

    source_path = Path(source)
    destination_path = Path(destination)

    if not source_path.exists():
        return

    with tempfile.NamedTemporaryFile(
        dir=destination_path.parent,
        suffix=".tmp",
        delete=False,
    ) as temp_file:
        temp_path = Path(temp_file.name)

    try:
        with (
            source_path.open("rb") as input_file,
            gzip.open(temp_path, "wb", compresslevel=6) as output_file,
        ):
            shutil.copyfileobj(input_file, output_file)

        temp_path.replace(destination_path)
        source_path.unlink()

    finally:
        temp_path.unlink(missing_ok=True)


# ---------- ПРОЦЕССОРЫ ----------


def _get_shared_processors() -> list[Processor]:
    """Возвращает общие процессоры логирования."""

    return [
        structlog.contextvars.merge_contextvars,
        structlog.stdlib.add_logger_name,
        structlog.stdlib.add_log_level,
        structlog.processors.TimeStamper(
            fmt="iso",
            utc=True,
        ),
        structlog.processors.StackInfoRenderer(),
    ]


# ---------- НАСТРОЙКА STRUCTLOG ----------


def _configure_structlog(processors: list[Processor]) -> None:
    """Настраивает интеграцию structlog со стандартным logging."""

    structlog.configure(
        processors=[
            structlog.stdlib.filter_by_level,
            *processors,
            structlog.stdlib.ProcessorFormatter.wrap_for_formatter,
        ],
        logger_factory=structlog.stdlib.LoggerFactory(),
        wrapper_class=structlog.stdlib.BoundLogger,
        cache_logger_on_first_use=True,
    )


# ---------- КОНСОЛЬНЫЙ ОБРАБОТЧИК ----------


def _create_console_handler(
    processors: list[Processor],
) -> logging.StreamHandler:
    """Создаёт обработчик вывода логов в терминал."""

    handler = logging.StreamHandler(sys.stdout)

    formatter = structlog.stdlib.ProcessorFormatter(
        foreign_pre_chain=processors,
        processors=[
            structlog.stdlib.ProcessorFormatter.remove_processors_meta,
            structlog.dev.ConsoleRenderer(
                colors=sys.stdout.isatty(),
            ),
        ],
    )

    handler.setFormatter(formatter)

    return handler


# ---------- ФАЙЛОВЫЙ ОБРАБОТЧИК ----------


def _create_file_handler(
    filepath: Path,
    retention_days: int,
    processors: list[Processor],
    compression_enabled: bool,
) -> TimedRotatingFileHandler:
    """Создаёт обработчик с ежедневной ротацией и сжатием."""

    handler = TimedRotatingFileHandler(
        filename=filepath,
        when="midnight",
        interval=1,
        backupCount=retention_days,
        encoding="utf-8",
        utc=True,
        delay=True,
    )

    if compression_enabled:
        handler.namer = _gzip_namer
        handler.rotator = _gzip_rotator

    formatter = structlog.stdlib.ProcessorFormatter(
        foreign_pre_chain=processors,
        processors=[
            structlog.stdlib.ProcessorFormatter.remove_processors_meta,
            structlog.processors.format_exc_info,
            structlog.processors.JSONRenderer(
                ensure_ascii=False,
            ),
        ],
    )

    handler.setFormatter(formatter)

    return handler


# ---------- СОЗДАНИЕ ФАЙЛОВЫХ ОБРАБОТЧИКОВ ----------


def _create_file_handlers(
    settings: LoggingSettings,
    processors: list[Processor],
) -> list[logging.Handler]:
    """Создаёт файловые обработчики для разных журналов."""

    handlers: list[logging.Handler] = []

    settings.directory.mkdir(
        parents=True,
        exist_ok=True,
    )

    # Общие события приложения
    application_handler = _create_file_handler(
        filepath=settings.directory / "application.log",
        retention_days=settings.retention_days,
        processors=processors,
        compression_enabled=settings.compression_enabled,
    )

    application_handler.addFilter(ApplicationLogFilter())
    handlers.append(application_handler)

    # Специализированные журналы
    log_files = {
        "monitoring": settings.monitoring_retention_days,
        "audit": settings.audit_retention_days,
        "access": settings.access_retention_days,
    }

    for name, retention_days in log_files.items():
        handler = _create_file_handler(
            filepath=settings.directory / f"{name}.log",
            retention_days=retention_days,
            processors=processors,
            compression_enabled=settings.compression_enabled,
        )

        handler.addFilter(logging.Filter(f"app.{name}"))

        handlers.append(handler)

    # Ошибки всех компонентов приложения
    error_handler = _create_file_handler(
        filepath=settings.directory / "errors.log",
        retention_days=settings.error_retention_days,
        processors=processors,
        compression_enabled=settings.compression_enabled,
    )

    error_handler.setLevel(logging.ERROR)

    handlers.append(error_handler)

    return handlers


# ---------- СТАТИСТИКА ЛОГИРОВАНИЯ ----------


def get_logging_stats() -> dict[str, int | bool]:
    """Возвращает текущее состояние очереди логирования."""

    return {
        "enabled": _listener is not None,
        "queue_size": _log_queue.qsize() if _log_queue is not None else 0,
        "queue_capacity": (
            _log_queue.maxsize if _log_queue is not None else 0
        ),
        "dropped_messages": (
            _queue_handler.dropped_count
            if _queue_handler is not None
            else 0
        ),
    }


# ---------- ОСТАНОВКА ЛОГИРОВАНИЯ ----------


def shutdown_logging() -> None:
    """Завершает обработку очереди и освобождает ресурсы."""

    global _listener, _log_queue, _queue_handler

    logger = logging.getLogger("app")

    if _queue_handler is not None:
        _queue_handler.stop_accepting()
        logger.removeHandler(_queue_handler)

    if _listener is not None:
        if _log_queue is not None:
            _log_queue.join()

        _listener.stop()

        for handler in _listener.handlers:
            handler.flush()
            handler.close()

    if _queue_handler is not None:
        _queue_handler.close()

    _listener = None
    _log_queue = None
    _queue_handler = None

    for handler in logger.handlers[:]:
        logger.removeHandler(handler)
        handler.close()

    logger.addHandler(logging.NullHandler())


# ---------- ЗАПУСК ЛОГИРОВАНИЯ ----------


def configure_logging() -> None:
    """Настраивает и запускает систему логирования."""

    global _listener, _log_queue, _queue_handler

    # Останавливаем предыдущую конфигурацию
    shutdown_logging()

    settings = get_settings().logging

    processors = _get_shared_processors()

    _configure_structlog(processors)

    logger = logging.getLogger("app")
    logger.setLevel(settings.level)
    logger.propagate = False

    for handler in logger.handlers[:]:
        logger.removeHandler(handler)
        handler.close()

    handlers: list[logging.Handler] = []

    # Консольный вывод
    if settings.console_enabled:
        handlers.append(
            _create_console_handler(processors)
        )

    # Файловое логирование
    if settings.file_enabled:
        handlers.extend(
            _create_file_handlers(
                settings=settings,
                processors=processors,
            )
        )

    # Все способы вывода отключены
    if not handlers:
        logger.addHandler(logging.NullHandler())
        return

    # Создание очереди
    _log_queue = Queue(maxsize=settings.queue_size)

    # Обработчик постановки сообщений в очередь
    _queue_handler = StructuredQueueHandler(_log_queue)

    logger.addHandler(_queue_handler)

    # Фоновый обработчик сообщений
    _listener = QueueListener(
        _log_queue,
        *handlers,
        respect_handler_level=True,
    )

    _listener.start()
