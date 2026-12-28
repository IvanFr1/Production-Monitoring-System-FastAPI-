import logging
from collections.abc import Iterator
from queue import Queue

import pytest

from app.core.logging import StructuredQueueHandler


# ---------- ФИКСТУРЫ ----------


@pytest.fixture
def log_queue() -> Queue[logging.LogRecord]:
    """Создаёт очередь с общей ёмкостью 10 сообщений."""

    return Queue(maxsize=10)


@pytest.fixture
def queue_handler(
    log_queue: Queue[logging.LogRecord],
) -> Iterator[StructuredQueueHandler]:
    """Создаёт обработчик с резервом на три сообщения."""

    handler = StructuredQueueHandler(
        log_queue=log_queue,
        priority_reserve=3,
    )

    try:
        yield handler
    finally:
        handler.close()


# ---------- ВСПОМОГАТЕЛЬНЫЕ ФУНКЦИИ ----------


def create_record(
    name: str = "app.monitoring",
    level: int = logging.INFO,
    message: str = "test_event",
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


# ---------- ИНИЦИАЛИЗАЦИЯ ----------


def test_priority_initial_state(
    queue_handler: StructuredQueueHandler,
) -> None:
    """Проверяет начальное состояние обработчика."""

    assert queue_handler.normal_capacity == 7
    assert queue_handler.priority_reserve == 3

    assert queue_handler.dropped_count == 0
    assert queue_handler.dropped_normal_count == 0
    assert queue_handler.dropped_priority_count == 0


@pytest.mark.parametrize(
    "reserve",
    [-1, -10, 10, 11, 100],
)
def test_invalid_priority_reserve(
    log_queue: Queue[logging.LogRecord],
    reserve: int,
) -> None:
    """Проверяет отклонение недопустимого размера резерва."""

    with pytest.raises(ValueError):
        StructuredQueueHandler(
            log_queue=log_queue,
            priority_reserve=reserve,
        )


# ---------- ОПРЕДЕЛЕНИЕ ПРИОРИТЕТА ----------


@pytest.mark.parametrize(
    ("name", "level", "expected"),
    [
        ("app.main", logging.DEBUG, False),
        ("app.main", logging.INFO, False),
        ("app.main", logging.WARNING, False),
        ("app.main", logging.ERROR, True),
        ("app.main", logging.CRITICAL, True),
        ("app.monitoring", logging.INFO, False),
        ("app.monitoring", logging.ERROR, True),
        ("app.access", logging.WARNING, False),
        ("app.access", logging.ERROR, True),
        ("app.audit", logging.DEBUG, True),
        ("app.audit", logging.INFO, True),
        ("app.audit.users", logging.INFO, True),
        ("app.audit.security", logging.WARNING, True),
        ("app.auditor", logging.INFO, False),
        ("app.audit_service", logging.INFO, False),
    ],
)
def test_message_priority(
    name: str,
    level: int,
    expected: bool,
) -> None:
    """Проверяет классификацию сообщений по приоритету."""

    record = create_record(
        name=name,
        level=level,
    )

    assert StructuredQueueHandler._is_priority(record) is expected


# ---------- ЗАЩИТА РЕЗЕРВА ----------


def test_normal_messages_cannot_use_reserve(
    queue_handler: StructuredQueueHandler,
    log_queue: Queue[logging.LogRecord],
) -> None:
    """Проверяет защиту резерва от обычных сообщений."""

    for index in range(100):
        queue_handler.handle(
            create_record(message=f"event_{index}")
        )

    assert log_queue.qsize() == 7

    assert queue_handler.dropped_count == 93
    assert queue_handler.dropped_normal_count == 93
    assert queue_handler.dropped_priority_count == 0


@pytest.mark.parametrize(
    "level",
    [logging.ERROR, logging.CRITICAL],
)
def test_errors_can_use_reserve(
    queue_handler: StructuredQueueHandler,
    log_queue: Queue[logging.LogRecord],
    level: int,
) -> None:
    """Проверяет возможность использования резерва ошибками."""

    for _ in range(7):
        queue_handler.handle(create_record())

    assert log_queue.qsize() == 7

    for _ in range(3):
        queue_handler.handle(
            create_record(level=level)
        )

    assert log_queue.full()

    assert queue_handler.dropped_count == 0
    assert queue_handler.dropped_priority_count == 0


def test_audit_can_use_reserve(
    queue_handler: StructuredQueueHandler,
    log_queue: Queue[logging.LogRecord],
) -> None:
    """Проверяет использование резерва событиями аудита."""

    for _ in range(7):
        queue_handler.handle(create_record())

    for _ in range(3):
        queue_handler.handle(
            create_record(
                name="app.audit",
                level=logging.INFO,
                message="user_created",
            )
        )

    assert log_queue.qsize() == 10
    assert queue_handler.dropped_count == 0


# ---------- ПОЛНОЕ ПЕРЕПОЛНЕНИЕ ----------


def test_priority_queue_overflow(
    queue_handler: StructuredQueueHandler,
    log_queue: Queue[logging.LogRecord],
) -> None:
    """Проверяет переполнение очереди приоритетными событиями."""

    for _ in range(15):
        queue_handler.handle(
            create_record(level=logging.ERROR)
        )

    assert log_queue.full()

    assert queue_handler.dropped_count == 5
    assert queue_handler.dropped_normal_count == 0
    assert queue_handler.dropped_priority_count == 5


def test_mixed_messages_overflow(
    queue_handler: StructuredQueueHandler,
    log_queue: Queue[logging.LogRecord],
) -> None:
    """Проверяет раздельный учёт потерянных сообщений."""

    for _ in range(10):
        queue_handler.handle(
            create_record(level=logging.INFO)
        )

    for _ in range(5):
        queue_handler.handle(
            create_record(level=logging.ERROR)
        )

    assert log_queue.qsize() == 10

    assert queue_handler.dropped_normal_count == 3
    assert queue_handler.dropped_priority_count == 2

    assert queue_handler.dropped_count == 5

    assert queue_handler.dropped_count == (
        queue_handler.dropped_normal_count
        + queue_handler.dropped_priority_count
    )


# ---------- ВОССТАНОВЛЕНИЕ ПОСЛЕ ПЕРЕПОЛНЕНИЯ ----------


def test_queue_recovery(
    queue_handler: StructuredQueueHandler,
    log_queue: Queue[logging.LogRecord],
) -> None:
    """Проверяет восстановление приёма обычных сообщений."""

    for _ in range(10):
        queue_handler.handle(
            create_record(level=logging.ERROR)
        )

    assert log_queue.full()

    # Освобождаем четыре места
    for _ in range(4):
        log_queue.get_nowait()
        log_queue.task_done()

    assert log_queue.qsize() == 6

    queue_handler.handle(create_record())

    assert log_queue.qsize() == 7

    # Следующее обычное сообщение уже не принимается
    queue_handler.handle(create_record())

    assert log_queue.qsize() == 7
    assert queue_handler.dropped_normal_count == 1

    # Приоритетное сообщение принимается
    queue_handler.handle(
        create_record(level=logging.CRITICAL)
    )

    assert log_queue.qsize() == 8
    assert queue_handler.dropped_priority_count == 0


# ---------- ОТКЛЮЧЕНИЕ РЕЗЕРВИРОВАНИЯ ----------


def test_zero_priority_reserve(
    log_queue: Queue[logging.LogRecord],
) -> None:
    """Проверяет работу очереди без резервирования."""

    handler = StructuredQueueHandler(
        log_queue=log_queue,
        priority_reserve=0,
    )

    try:
        for _ in range(10):
            handler.handle(create_record())

        assert log_queue.full()
        assert handler.normal_capacity == 10
        assert handler.dropped_count == 0

        handler.handle(
            create_record(level=logging.ERROR)
        )

        assert handler.dropped_priority_count == 1

    finally:
        handler.close()


# ---------- СОХРАНЕНИЕ ПОРЯДКА СОБЫТИЙ ----------


def test_priority_preserves_fifo(
    queue_handler: StructuredQueueHandler,
    log_queue: Queue[logging.LogRecord],
) -> None:
    """Проверяет сохранение порядка принятых событий."""

    events = [
        ("app.monitoring", logging.INFO, "imm_started"),
        ("app.audit", logging.INFO, "user_login"),
        ("app.monitoring", logging.ERROR, "connection_lost"),
        ("app.main", logging.CRITICAL, "system_failure"),
    ]

    for name, level, message in events:
        queue_handler.handle(
            create_record(
                name=name,
                level=level,
                message=message,
            )
        )

    received = [
        log_queue.get_nowait().msg
        for _ in events
    ]

    assert received == [
        "imm_started",
        "user_login",
        "connection_lost",
        "system_failure",
    ]
