import logging
from collections.abc import Iterator
from queue import Queue

import pytest

from app.core.logging import StructuredQueueHandler

# ---------- ФИКСТУРЫ ----------


@pytest.fixture
def log_queue() -> Queue[logging.LogRecord]:
    """Создаёт тестовую очередь сообщений."""

    return Queue(maxsize=3)


@pytest.fixture
def queue_handler(
    log_queue: Queue[logging.LogRecord],
) -> Iterator[StructuredQueueHandler]:
    """Создаёт обработчик очереди."""

    handler = StructuredQueueHandler(log_queue)

    try:
        yield handler
    finally:
        handler.close()


@pytest.fixture
def log_record() -> logging.LogRecord:
    """Создаёт тестовую запись журнала."""

    return logging.LogRecord(
        name="app.monitoring",
        level=logging.INFO,
        pathname=__file__,
        lineno=1,
        msg="monitoring_started",
        args=(),
        exc_info=None,
    )


# ---------- ИНИЦИАЛИЗАЦИЯ ----------


def test_queue_initial_state(
    queue_handler: StructuredQueueHandler,
    log_queue: Queue[logging.LogRecord],
) -> None:
    """Проверяет начальное состояние очереди."""

    assert log_queue.empty()
    assert log_queue.maxsize == 3
    assert queue_handler.dropped_count == 0
    assert queue_handler.queue is log_queue


# ---------- ДОБАВЛЕНИЕ СООБЩЕНИЙ ----------


def test_enqueue_message(
    queue_handler: StructuredQueueHandler,
    log_queue: Queue[logging.LogRecord],
    log_record: logging.LogRecord,
) -> None:
    """Проверяет добавление сообщения в очередь."""

    queue_handler.enqueue(log_record)

    assert log_queue.qsize() == 1
    assert queue_handler.dropped_count == 0

    record = log_queue.get_nowait()

    assert record is log_record
    assert record.msg == "monitoring_started"


def test_enqueue_multiple_messages(
    queue_handler: StructuredQueueHandler,
    log_queue: Queue[logging.LogRecord],
    log_record: logging.LogRecord,
) -> None:
    """Проверяет заполнение очереди до установленного лимита."""

    for _ in range(3):
        queue_handler.enqueue(log_record)

    assert log_queue.full()
    assert log_queue.qsize() == 3
    assert queue_handler.dropped_count == 0


# ---------- ПОРЯДОК СООБЩЕНИЙ ----------


def test_queue_fifo(
    queue_handler: StructuredQueueHandler,
    log_queue: Queue[logging.LogRecord],
) -> None:
    """Проверяет сохранение порядка поступления сообщений."""

    for index in range(3):
        record = logging.LogRecord(
            name="app.monitoring",
            level=logging.INFO,
            pathname=__file__,
            lineno=1,
            msg=f"event_{index}",
            args=(),
            exc_info=None,
        )

        queue_handler.enqueue(record)

    assert log_queue.get_nowait().msg == "event_0"
    assert log_queue.get_nowait().msg == "event_1"
    assert log_queue.get_nowait().msg == "event_2"
    assert log_queue.empty()


# ---------- ПЕРЕПОЛНЕНИЕ ОЧЕРЕДИ ----------


def test_queue_overflow(
    queue_handler: StructuredQueueHandler,
    log_queue: Queue[logging.LogRecord],
    log_record: logging.LogRecord,
) -> None:
    """Проверяет обработку переполнения очереди."""

    for _ in range(5):
        queue_handler.enqueue(log_record)

    assert log_queue.qsize() == 3
    assert queue_handler.dropped_count == 2


def test_queue_dropped_counter(
    queue_handler: StructuredQueueHandler,
    log_queue: Queue[logging.LogRecord],
    log_record: logging.LogRecord,
) -> None:
    """Проверяет накопление счётчика потерянных сообщений."""

    for _ in range(100):
        queue_handler.enqueue(log_record)

    assert log_queue.qsize() == 3
    assert queue_handler.dropped_count == 97


def test_queue_recovery_after_overflow(
    queue_handler: StructuredQueueHandler,
    log_queue: Queue[logging.LogRecord],
    log_record: logging.LogRecord,
) -> None:
    """Проверяет восстановление работы после переполнения."""

    for _ in range(4):
        queue_handler.enqueue(log_record)

    assert queue_handler.dropped_count == 1

    log_queue.get_nowait()

    assert log_queue.qsize() == 2

    queue_handler.enqueue(log_record)

    assert log_queue.qsize() == 3
    assert queue_handler.dropped_count == 1


# ---------- ОСТАНОВКА ПРИЁМА СООБЩЕНИЙ ----------


def test_stop_accepting(
    queue_handler: StructuredQueueHandler,
    log_queue: Queue[logging.LogRecord],
    log_record: logging.LogRecord,
) -> None:
    """Проверяет остановку приёма новых сообщений."""

    queue_handler.stop_accepting()

    queue_handler.enqueue(log_record)

    assert log_queue.empty()
    assert queue_handler.dropped_count == 0


def test_stop_accepting_preserves_messages(
    queue_handler: StructuredQueueHandler,
    log_queue: Queue[logging.LogRecord],
    log_record: logging.LogRecord,
) -> None:
    """Проверяет сохранение ранее принятых сообщений."""

    queue_handler.enqueue(log_record)
    queue_handler.enqueue(log_record)

    queue_handler.stop_accepting()

    queue_handler.enqueue(log_record)

    assert log_queue.qsize() == 2


def test_stop_accepting_repeatedly(
    queue_handler: StructuredQueueHandler,
    log_queue: Queue[logging.LogRecord],
    log_record: logging.LogRecord,
) -> None:
    """Проверяет повторную остановку приёма сообщений."""

    queue_handler.stop_accepting()
    queue_handler.stop_accepting()

    queue_handler.enqueue(log_record)

    assert log_queue.empty()


# ---------- ПОДГОТОВКА ЗАПИСЕЙ ----------


def test_prepare_record_copy(
    queue_handler: StructuredQueueHandler,
    log_record: logging.LogRecord,
) -> None:
    """Проверяет создание копии записи."""

    prepared = queue_handler.prepare(log_record)

    assert prepared is not log_record
    assert prepared.name == log_record.name
    assert prepared.msg == log_record.msg
    assert prepared.levelno == log_record.levelno


def test_prepare_structured_message(
    queue_handler: StructuredQueueHandler,
    log_record: logging.LogRecord,
) -> None:
    """Проверяет сохранение структуры события."""

    log_record.msg = {
        "event": "imm_started",
        "imm_number": 9,
        "cycle_time": 7.442,
    }

    prepared = queue_handler.prepare(log_record)

    assert prepared.msg == log_record.msg
    assert prepared.msg is not log_record.msg


def test_prepare_original_message_unchanged(
    queue_handler: StructuredQueueHandler,
    log_record: logging.LogRecord,
) -> None:
    """Проверяет независимость копии словаря верхнего уровня."""

    log_record.msg = {
        "event": "imm_started",
        "imm_number": 9,
    }

    prepared = queue_handler.prepare(log_record)

    assert isinstance(prepared.msg, dict)
    prepared.msg["imm_number"] = 25

    assert log_record.msg["imm_number"] == 9
    assert prepared.msg["imm_number"] == 25


# ---------- СОХРАНЕНИЕ ИСКЛЮЧЕНИЙ ----------


def test_prepare_exception_info(
    queue_handler: StructuredQueueHandler,
    log_record: logging.LogRecord,
) -> None:
    """Проверяет сохранение информации об исключении."""

    log_record.msg = {
        "event": "calculation_error",
        "exc_info": True,
    }

    try:
        raise ValueError("Test error")
    except ValueError:
        prepared = queue_handler.prepare(log_record)

    assert isinstance(prepared.msg, dict)
    exc_info = prepared.msg["exc_info"]

    assert isinstance(exc_info, tuple)
    assert exc_info[0] is ValueError
    assert isinstance(exc_info[1], ValueError)
    assert str(exc_info[1]) == "Test error"
    assert exc_info[2] is not None

    assert log_record.msg["exc_info"] is True


def test_prepare_without_exception(
    queue_handler: StructuredQueueHandler,
    log_record: logging.LogRecord,
) -> None:
    """Проверяет подготовку события без исключения."""

    log_record.msg = {
        "event": "monitoring_started",
        "exc_info": False,
    }

    prepared = queue_handler.prepare(log_record)

    assert isinstance(prepared.msg, dict)
    assert prepared.msg["exc_info"] is False


# ---------- ПОЛНЫЙ ЦИКЛ ОБРАБОТКИ ----------


def test_handler_emit(
    queue_handler: StructuredQueueHandler,
    log_queue: Queue[logging.LogRecord],
    log_record: logging.LogRecord,
) -> None:
    """Проверяет подготовку и передачу записи через emit."""

    queue_handler.emit(log_record)

    assert log_queue.qsize() == 1

    prepared = log_queue.get_nowait()

    assert prepared is not log_record
    assert prepared.msg == log_record.msg
    assert queue_handler.dropped_count == 0
