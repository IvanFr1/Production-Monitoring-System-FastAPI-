import logging
import sys
from logging.handlers import TimedRotatingFileHandler
from pathlib import Path

import structlog
from structlog.types import Processor

from app.core.config import LoggingSettings, get_settings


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
) -> TimedRotatingFileHandler:
    """Создаёт файловый обработчик с ежедневной ротацией."""

    handler = TimedRotatingFileHandler(
        filename=filepath,
        when="midnight",
        interval=1,
        backupCount=retention_days,
        encoding="utf-8",
        utc=True,
        delay=True,
    )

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


# ---------- РЕГИСТРАЦИЯ ФАЙЛОВЫХ ОБРАБОТЧИКОВ ----------


def _configure_file_handlers(
    logger: logging.Logger,
    settings: LoggingSettings,
    processors: list[Processor],
) -> None:
    """Создаёт и регистрирует файловые обработчики."""

    settings.directory.mkdir(
        parents=True,
        exist_ok=True,
    )

    # Общие события приложения
    application_handler = _create_file_handler(
        filepath=settings.directory / "application.log",
        retention_days=settings.retention_days,
        processors=processors,
    )

    application_handler.addFilter(ApplicationLogFilter())
    logger.addHandler(application_handler)

    # Специализированные журналы
    log_files = {
        "monitoring": settings.retention_days,
        "audit": settings.audit_retention_days,
        "access": settings.retention_days,
    }

    for name, retention_days in log_files.items():
        handler = _create_file_handler(
            filepath=settings.directory / f"{name}.log",
            retention_days=retention_days,
            processors=processors,
        )

        handler.addFilter(logging.Filter(f"app.{name}"))

        logger.addHandler(handler)

    # Ошибки всех компонентов приложения
    error_handler = _create_file_handler(
        filepath=settings.directory / "errors.log",
        retention_days=settings.retention_days,
        processors=processors,
    )

    error_handler.setLevel(logging.ERROR)

    logger.addHandler(error_handler)


# ---------- ОСНОВНАЯ НАСТРОЙКА ЛОГИРОВАНИЯ ----------


def configure_logging() -> None:
    """Настраивает систему логирования приложения."""

    settings = get_settings().logging

    processors = _get_shared_processors()

    _configure_structlog(processors)

    logger = logging.getLogger("app")
    logger.setLevel(settings.level)
    logger.propagate = False

    # Удаляем ранее зарегистрированные обработчики
    for handler in logger.handlers[:]:
        logger.removeHandler(handler)
        handler.close()

    # Вывод в терминал
    if settings.console_enabled:
        console_handler = _create_console_handler(processors)
        logger.addHandler(console_handler)

    # Запись в файлы
    if settings.file_enabled:
        _configure_file_handlers(
            logger=logger,
            settings=settings,
            processors=processors,
        )

    # Если все способы вывода отключены
    if not logger.handlers:
        logger.addHandler(logging.NullHandler())
