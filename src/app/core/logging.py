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
    """Передаёт структурированные события в очередь с резервированием."""

    def __init__(
        self,
        log_queue: Queue[logging.LogRecord],
        priority_reserve: int = 0,
    ) -> None:
        super().__init__(log_queue)

        if priority_reserve < 0:
            raise ValueError(
                "Резерв очереди не может быть отрицательным"
            )

        if log_queue.maxsize > 0 and priority_reserve >= log_queue.maxsize:
            raise ValueError(
                "Резерв должен быть меньше общей ёмкости очереди"
            )

        # Типизированная ссылка на очередь
        self._log_queue: Queue[logging.LogRecord] = log_queue

        # Резерв для приоритетных сообщений
        self.priority_reserve = priority_reserve

        # Основная ёмкость очереди
        self.normal_capacity = (
            log_queue.maxsize - priority_reserve
            if log_queue.maxsize > 0
            else 0
        )

        # Статистика потерянных сообщений
        self.dropped_count = 0
        self.dropped_normal_count = 0
        self.dropped_priority_count = 0

        # Состояние обработчика
        self._accepting = True

    @staticmethod
    def _is_priority(record: logging.LogRecord) -> bool:
        """Определяет приоритет события."""

        return (
            record.levelno >= logging.ERROR
            or record.name == "app.audit"
            or record.name.startswith("app.audit.")
        )

    def prepare(
        self,
        record: logging.LogRecord,
    ) -> logging.LogRecord:
        """Подготавливает запись с сохранением структуры события."""

        prepared = copy(record)

        if isinstance(record.msg, dict):
            prepared.msg = record.msg.copy()

            # Сохраняем информацию об исключении до передачи
            # записи в фоновый поток
            if prepared.msg.get("exc_info") is True:
                prepared.msg["exc_info"] = sys.exc_info()

        return prepared

    def _register_dropped_message(
        self,
        priority: bool,
    ) -> None:
        """Регистрирует потерю сообщения."""

        self.dropped_count += 1

        if priority:
            self.dropped_priority_count += 1
        else:
            self.dropped_normal_count += 1

    def enqueue(
        self,
        record: logging.LogRecord,
    ) -> None:
        """Добавляет сообщение с учётом приоритетного резерва."""

        self.acquire()

        try:
            if not self._accepting:
                return

            priority = self._is_priority(record)

            # Не позволяем обычным сообщениям занимать резерв
            if (
                not priority
                and self.priority_reserve > 0
                and self.normal_capacity > 0
                and self._log_queue.qsize() >= self.normal_capacity
            ):
                self._register_dropped_message(priority=False)
                return

            try:
                self._log_queue.put_nowait(record)

            except Full:
                self._register_dropped_message(
                    priority=priority,
                )

        finally:
            self.release()

    def stop_accepting(self) -> None:
        """Останавливает приём новых сообщений."""

        self.acquire()

        try:
            self._accepting = False

        finally:
            self.release()


# ---------- ФИЛЬТРАЦИЯ СОБЫТИЙ ----------


class ApplicationLogFilter(logging.Filter):
    """Исключает специализированные логгеры из общего журнала."""

    excluded_loggers = (
        "app.monitoring",
        "app.audit",
        "app.access",
    )

    def filter(self, record: logging.LogRecord) -> bool:
        """Определяет необходимость записи в общий журнал."""

        return not any(
            record.name == name
            or record.name.startswith(f"{name}.")
            for name in self.excluded_loggers
        )


# ---------- СЖАТИЕ АРХИВОВ ----------


def _gzip_namer(default_name: str) -> str:
    """Добавляет расширение gzip к имени архивного файла."""

    return f"{default_name}.gz"


def _gzip_rotator(
    source: str,
    destination: str,
) -> None:
    """Сжимает журнал и удаляет оригинал после архивирования."""

    source_path = Path(source)
    destination_path = Path(destination)

    if not source_path.exists():
        return

    # Создаём временный файл в директории назначения
    with tempfile.NamedTemporaryFile(
        dir=destination_path.parent,
        suffix=".tmp",
        delete=False,
    ) as temp_file:
        temp_path = Path(temp_file.name)

    try:
        # Сжимаем исходный журнал
        with (
            source_path.open("rb") as input_file,
            gzip.open(
                temp_path,
                "wb",
                compresslevel=6,
            ) as output_file,
        ):
            shutil.copyfileobj(
                input_file,
                output_file,
            )

        # Заменяем архив только после успешного сжатия
        temp_path.replace(destination_path)

        # Удаляем исходный журнал
        source_path.unlink()

    finally:
        # Удаляем временный файл при возникновении ошибки
        temp_path.unlink(missing_ok=True)


# ---------- ОБЩИЕ ПРОЦЕССОРЫ STRUCTLOG ----------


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


def _configure_structlog(
    processors: list[Processor],
) -> None:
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

    # Подключаем сжатие архивов
    if compression_enabled:
        handler.namer = _gzip_namer
        handler.rotator = _gzip_rotator

    # Форматируем события в JSON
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


# ---------- СОЗДАНИЕ ФАЙЛОВЫХ ЖУРНАЛОВ ----------


def _create_file_handlers(
    settings: LoggingSettings,
    processors: list[Processor],
) -> list[logging.Handler]:
    """Создаёт файловые обработчики для разных журналов."""

    handlers: list[logging.Handler] = []

    # Создаём директорию для хранения журналов
    settings.directory.mkdir(
        parents=True,
        exist_ok=True,
    )

    # Общий журнал приложения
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

        handler.addFilter(
            logging.Filter(f"app.{name}")
        )

        handlers.append(handler)

    # Журнал ошибок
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

    queue = _log_queue
    handler = _queue_handler

    return {
        "enabled": _listener is not None,

        # Текущее количество сообщений
        "queue_size": (
            queue.qsize()
            if queue is not None
            else 0
        ),

        # Основная ёмкость очереди
        "queue_capacity": (
            handler.normal_capacity
            if handler is not None
            else 0
        ),

        # Приоритетный резерв
        "priority_reserve": (
            handler.priority_reserve
            if handler is not None
            else 0
        ),

        # Полная ёмкость очереди
        "total_queue_capacity": (
            queue.maxsize
            if queue is not None
            else 0
        ),

        # Общее количество потерянных сообщений
        "dropped_messages": (
            handler.dropped_count
            if handler is not None
            else 0
        ),

        # Потерянные обычные сообщения
        "dropped_normal_messages": (
            handler.dropped_normal_count
            if handler is not None
            else 0
        ),

        # Потерянные приоритетные сообщения
        "dropped_priority_messages": (
            handler.dropped_priority_count
            if handler is not None
            else 0
        ),
    }


# ---------- ОСТАНОВКА ЛОГИРОВАНИЯ ----------


def shutdown_logging() -> None:
    """Завершает обработку очереди и освобождает ресурсы."""

    global _listener, _log_queue, _queue_handler

    logger = logging.getLogger("app")

    # Останавливаем приём новых событий
    if _queue_handler is not None:
        _queue_handler.stop_accepting()
        logger.removeHandler(_queue_handler)

    # Обрабатываем оставшиеся сообщения
    if _listener is not None:
        if _log_queue is not None:
            _log_queue.join()

        # Останавливаем фоновый поток
        _listener.stop()

        # Закрываем файловые и консольные обработчики
        for handler in _listener.handlers:
            handler.flush()
            handler.close()

    # Закрываем обработчик очереди
    if _queue_handler is not None:
        _queue_handler.close()

    # Освобождаем глобальные ссылки
    _listener = None
    _log_queue = None
    _queue_handler = None

    # Удаляем оставшиеся обработчики
    for handler in logger.handlers[:]:
        logger.removeHandler(handler)
        handler.close()

    # Предотвращаем резервный вывод после остановки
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

    # Основной логгер приложения
    logger = logging.getLogger("app")

    logger.setLevel(settings.level)
    logger.propagate = False

    # Удаляем предыдущие обработчики
    for handler in logger.handlers[:]:
        logger.removeHandler(handler)
        handler.close()

    handlers: list[logging.Handler] = []

    # Консольное логирование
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

    # Если все способы логирования отключены
    if not handlers:
        logger.addHandler(logging.NullHandler())
        return

    # Создаём общую очередь с приоритетным резервом
    _log_queue = Queue(
        maxsize=settings.total_queue_size,
    )

    # Создаём обработчик очереди
    _queue_handler = StructuredQueueHandler(
        log_queue=_log_queue,
        priority_reserve=settings.priority_queue_reserve,
    )

    logger.addHandler(_queue_handler)

    # Создаём фоновый обработчик сообщений
    _listener = QueueListener(
        _log_queue,
        *handlers,
        respect_handler_level=True,
    )

    # Запускаем фоновый поток
    _listener.start()
