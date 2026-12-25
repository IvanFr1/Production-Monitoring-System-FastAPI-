import logging
import sys
from logging.handlers import TimedRotatingFileHandler

import structlog

from app.core.config import get_settings


def configure_logging() -> None:
    """Настраивает логирование приложения."""

    settings = get_settings().logging

    shared_processors: list[structlog.types.Processor] = [
        structlog.contextvars.merge_contextvars,
        structlog.stdlib.add_logger_name,
        structlog.stdlib.add_log_level,
        structlog.processors.TimeStamper(
            fmt="iso",
            utc=True,
        ),
        structlog.processors.StackInfoRenderer(),
    ]

    structlog.configure(
        processors=[
            structlog.stdlib.filter_by_level,
            *shared_processors,
            structlog.stdlib.ProcessorFormatter.wrap_for_formatter,
        ],
        logger_factory=structlog.stdlib.LoggerFactory(),
        wrapper_class=structlog.stdlib.BoundLogger,
        cache_logger_on_first_use=True,
    )

    logger = logging.getLogger("app")
    logger.setLevel(settings.level)
    logger.propagate = False

    for handler in logger.handlers[:]:
        logger.removeHandler(handler)
        handler.close()

    # Вывод в терминал
    if settings.console_enabled:
        console_handler = logging.StreamHandler(sys.stdout)

        console_formatter = structlog.stdlib.ProcessorFormatter(
            foreign_pre_chain=shared_processors,
            processors=[
                structlog.stdlib.ProcessorFormatter.remove_processors_meta,
                structlog.dev.ConsoleRenderer(
                    colors=sys.stdout.isatty(),
                ),
            ],
        )

        console_handler.setFormatter(console_formatter)
        logger.addHandler(console_handler)

    # Запись в файл
    if settings.file_enabled:
        settings.directory.mkdir(
            parents=True,
            exist_ok=True,
        )

        file_handler = TimedRotatingFileHandler(
            filename=settings.directory / "application.log",
            when="midnight",
            interval=1,
            backupCount=settings.retention_days,
            encoding="utf-8",
            utc=True,
            delay=True,
        )

        file_formatter = structlog.stdlib.ProcessorFormatter(
            foreign_pre_chain=shared_processors,
            processors=[
                structlog.stdlib.ProcessorFormatter.remove_processors_meta,
                structlog.processors.format_exc_info,
                structlog.processors.JSONRenderer(
                    ensure_ascii=False,
                ),
            ],
        )

        file_handler.setFormatter(file_formatter)
        logger.addHandler(file_handler)

    # Если все способы вывода отключены
    if not logger.handlers:
        logger.addHandler(logging.NullHandler())
