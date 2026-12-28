import json
import logging
import time
from pathlib import Path
from queue import Queue
from tempfile import TemporaryDirectory

import psutil
import structlog

from app.core.config import LoggingSettings, get_settings
from app.core.logging import (
    StructuredQueueHandler,
    configure_logging,
    get_logging_stats,
    shutdown_logging,
)


# ---------- ПАРАМЕТРЫ ТЕСТИРОВАНИЯ ----------


TEST_DURATION = 60

LOAD_PROFILES = [
    100,
    1_000,
    5_000,
]

QUEUE_SIZE = 5_000
PRIORITY_RESERVE = 1_000

BATCH_INTERVAL = 0.01
REPORT_INTERVAL = 10


# ---------- ВСПОМОГАТЕЛЬНЫЕ ФУНКЦИИ ----------


def get_memory_mb(process: psutil.Process) -> float:
    """Возвращает потребление оперативной памяти в МиБ."""

    return process.memory_info().rss / 1024**2


def get_cpu_time(process: psutil.Process) -> float:
    """Возвращает процессорное время процесса."""

    cpu = process.cpu_times()

    return cpu.user + cpu.system


def count_events(filepath: Path) -> int:
    """Подсчитывает количество корректных JSON-событий."""

    if not filepath.exists():
        return 0

    count = 0

    with filepath.open(encoding="utf-8") as file:
        for line in file:
            if line.strip():
                json.loads(line)
                count += 1

    return count


def get_directory_size(directory: Path) -> float:
    """Возвращает общий размер журналов в МиБ."""

    return sum(
        file.stat().st_size
        for file in directory.glob("*.log")
    ) / 1024**2


# ---------- ДЛИТЕЛЬНАЯ НАГРУЗКА ----------


def run_sustained_benchmark(
    events_per_second: int,
    duration: int,
) -> dict[str, int | float]:
    """Проверяет логирование при длительной нагрузке."""

    process = psutil.Process()

    with TemporaryDirectory() as temp_dir:
        directory = Path(temp_dir)

        settings = get_settings()
        original_logging = settings.logging

        settings.logging = LoggingSettings(
            level="INFO",
            console_enabled=False,
            file_enabled=True,
            directory=directory,
            compression_enabled=True,
            queue_size=QUEUE_SIZE,
            priority_queue_reserve=PRIORITY_RESERVE,
        )

        total_messages = events_per_second * duration

        batch_size = max(
            1,
            int(events_per_second * BATCH_INTERVAL),
        )

        sent = 0
        priority_sent = 0
        error_sent = 0

        max_queue_size = 0
        queue_sum = 0
        samples = 0

        try:
            configure_logging()

            monitoring_logger = structlog.get_logger(
                "app.monitoring"
            )

            audit_logger = structlog.get_logger(
                "app.audit"
            )

            initial_memory = get_memory_mb(process)
            max_memory = initial_memory

            initial_cpu = get_cpu_time(process)

            start_time = time.perf_counter()
            next_report = start_time + REPORT_INTERVAL

            print("\n" + "=" * 70)
            print(
                f"НАГРУЗКА: {events_per_second:,} событий/сек"
            )
            print(f"Продолжительность: {duration} сек")
            print(f"Всего событий: {total_messages:,}")
            print(f"Размер пакета: {batch_size}")
            print("=" * 70)

            while sent < total_messages:
                current_batch = min(
                    batch_size,
                    total_messages - sent,
                )

                for _ in range(current_batch):
                    index = sent
                    event_type = index % 100

                    # 1% CRITICAL
                    if event_type == 0:
                        monitoring_logger.critical(
                            "monitoring_failure",
                            imm_number=9,
                            event_id=index,
                        )

                        priority_sent += 1
                        error_sent += 1

                    # 2% ERROR
                    elif event_type < 3:
                        monitoring_logger.error(
                            "controller_connection_lost",
                            imm_number=9,
                            event_id=index,
                        )

                        priority_sent += 1
                        error_sent += 1

                    # 2% AUDIT
                    elif event_type < 5:
                        audit_logger.info(
                            "user_updated",
                            username="test_user",
                            event_id=index,
                        )

                        priority_sent += 1

                    # 5% WARNING
                    elif event_type < 10:
                        monitoring_logger.warning(
                            "cycle_time_exceeded",
                            imm_number=9,
                            actual_cycle=8.5,
                            nominal_cycle=7.4,
                            event_id=index,
                        )

                    # 90% INFO
                    else:
                        monitoring_logger.info(
                            "cycle_completed",
                            imm_number=index % 25 + 1,
                            cycle_time=7.442,
                            event_id=index,
                        )

                    sent += 1

                # Поддерживаем заданную скорость отправки
                target_time = (
                    start_time + sent / events_per_second
                )

                sleep_time = target_time - time.perf_counter()

                if sleep_time > 0:
                    time.sleep(sleep_time)

                # Собираем статистику
                stats = get_logging_stats()

                current_queue = int(stats["queue_size"])

                max_queue_size = max(
                    max_queue_size,
                    current_queue,
                )

                queue_sum += current_queue
                samples += 1

                current_memory = get_memory_mb(process)

                max_memory = max(
                    max_memory,
                    current_memory,
                )

                now = time.perf_counter()

                # Промежуточный отчёт
                if now >= next_report:
                    elapsed = now - start_time

                    cpu_usage = (
                        (get_cpu_time(process) - initial_cpu)
                        / elapsed
                        * 100
                    )

                    print(
                        f"{elapsed:6.1f} сек | "
                        f"Отправлено: {sent:7d} | "
                        f"Очередь: {current_queue:5d} | "
                        f"RAM: {current_memory:6.2f} МиБ | "
                        f"CPU: {cpu_usage:6.2f}% | "
                        f"Потери: {stats['dropped_messages']}"
                    )

                    next_report += REPORT_INTERVAL

            send_finished = time.perf_counter()

            final_stats = get_logging_stats()

            shutdown_logging()

            finished = time.perf_counter()

            final_cpu = get_cpu_time(process)
            final_memory = get_memory_mb(process)

        finally:
            shutdown_logging()
            settings.logging = original_logging

        # ---------- ПРОВЕРКА ЖУРНАЛОВ ----------

        monitoring_count = count_events(
            directory / "monitoring.log"
        )

        audit_count = count_events(
            directory / "audit.log"
        )

        error_count = count_events(
            directory / "errors.log"
        )

        total_written = monitoring_count + audit_count
        priority_written = error_count + audit_count

        total_lost = sent - total_written
        priority_lost = priority_sent - priority_written
        normal_lost = total_lost - priority_lost

        send_duration = send_finished - start_time
        shutdown_duration = finished - send_finished
        total_duration = finished - start_time

        cpu_usage = (
            (final_cpu - initial_cpu)
            / total_duration
            * 100
        )

        average_queue = (
            queue_sum / samples
            if samples
            else 0
        )

        directory_size = get_directory_size(directory)

        # ---------- ИТОГОВЫЙ ОТЧЁТ ----------

        print("\nРЕЗУЛЬТАТЫ")
        print("-" * 70)

        print(f"Отправлено: {sent:,}")
        print(f"Записано: {total_written:,}")
        print(f"Потеряно: {total_lost:,}")

        print(f"Обычных потеряно: {normal_lost:,}")
        print(f"Приоритетных потеряно: {priority_lost:,}")

        print(f"Приоритетных отправлено: {priority_sent:,}")
        print(f"Приоритетных записано: {priority_written:,}")

        print(f"Ошибок отправлено: {error_sent:,}")
        print(f"Ошибок записано: {error_count:,}")

        print("-" * 70)

        print(f"Средняя очередь: {average_queue:.2f}")
        print(f"Максимальная очередь: {max_queue_size}")

        print(
            "Максимальное заполнение:",
            f"{max_queue_size / (QUEUE_SIZE + PRIORITY_RESERVE) * 100:.2f}%",
        )

        print("-" * 70)

        print(f"Начальная RAM: {initial_memory:.2f} МиБ")
        print(f"Максимальная RAM: {max_memory:.2f} МиБ")
        print(f"Конечная RAM: {final_memory:.2f} МиБ")

        print(
            "Изменение RAM:",
            f"{final_memory - initial_memory:+.2f} МиБ",
        )

        print(f"Средняя загрузка CPU: {cpu_usage:.2f}%")

        print("-" * 70)

        print(f"Время отправки: {send_duration:.3f} сек")
        print(f"Время остановки: {shutdown_duration:.4f} сек")
        print(f"Общее время: {total_duration:.3f} сек")

        print(
            "Фактическая скорость:",
            f"{sent / send_duration:,.2f} событий/сек",
        )

        print(f"Размер журналов: {directory_size:.2f} МиБ")

        print("-" * 70)

        assert total_lost == final_stats["dropped_messages"]

        assert (
            normal_lost
            == final_stats["dropped_normal_messages"]
        )

        assert (
            priority_lost
            == final_stats["dropped_priority_messages"]
        )

        print("Проверка счётчиков: OK")
        print("Проверка JSON: OK")

        if priority_lost == 0:
            print("Приоритетные сообщения: OK")
        else:
            print("ВНИМАНИЕ: потеря приоритетных сообщений")

        return {
            "rate": events_per_second,
            "sent": sent,
            "written": total_written,
            "lost": total_lost,
            "priority_lost": priority_lost,
            "max_queue": max_queue_size,
            "cpu": cpu_usage,
            "memory": max_memory,
            "disk": directory_size,
        }


# ---------- ПРОВЕРКА ПОЛНОГО ПЕРЕПОЛНЕНИЯ ----------


def test_priority_overflow() -> None:
    """Проверяет исчерпание основной ёмкости и резерва."""

    print("\n" + "=" * 70)
    print("ТЕСТ ПОЛНОГО ПЕРЕПОЛНЕНИЯ ОЧЕРЕДИ")
    print("=" * 70)

    log_queue: Queue[logging.LogRecord] = Queue(
        maxsize=QUEUE_SIZE + PRIORITY_RESERVE,
    )

    handler = StructuredQueueHandler(
        log_queue=log_queue,
        priority_reserve=PRIORITY_RESERVE,
    )

    try:
        # Имитируем остановку потребителя очереди
        for index in range(10_000):
            record = logging.LogRecord(
                name="app.monitoring",
                level=logging.INFO,
                pathname=__file__,
                lineno=1,
                msg=f"normal_event_{index}",
                args=(),
                exc_info=None,
            )

            handler.handle(record)

        assert log_queue.qsize() == 5000

        # Заполняем весь резерв
        for index in range(1500):
            record = logging.LogRecord(
                name="app.audit",
                level=logging.INFO,
                pathname=__file__,
                lineno=1,
                msg=f"audit_event_{index}",
                args=(),
                exc_info=None,
            )

            handler.handle(record)

        print("Заполнено:", log_queue.qsize())
        print("Потери обычных:", handler.dropped_normal_count)

        print(
            "Потери приоритетных:",
            handler.dropped_priority_count,
        )

        print("Всего потеряно:", handler.dropped_count)

        assert log_queue.qsize() == 6000
        assert handler.dropped_normal_count == 5000
        assert handler.dropped_priority_count == 500
        assert handler.dropped_count == 5500

        print("Проверка полного переполнения: OK")

    finally:
        handler.close()


# ---------- СВОДНЫЙ ОТЧЁТ ----------


def print_summary(
    results: list[dict[str, int | float]],
) -> None:
    """Выводит сравнительную таблицу результатов."""

    print("\n" + "=" * 90)
    print("СВОДНЫЙ ОТЧЁТ")
    print("=" * 90)

    print(
        f"{'Событий/с':>10}"
        f"{'Отправлено':>12}"
        f"{'Записано':>12}"
        f"{'Потери':>10}"
        f"{'Важно':>9}"
        f"{'Очередь':>10}"
        f"{'CPU %':>9}"
        f"{'RAM МиБ':>10}"
        f"{'Диск МиБ':>11}"
    )

    print("-" * 90)

    for result in results:
        print(
            f"{result['rate']:>10,.0f}"
            f"{result['sent']:>12,.0f}"
            f"{result['written']:>12,.0f}"
            f"{result['lost']:>10,.0f}"
            f"{result['priority_lost']:>9,.0f}"
            f"{result['max_queue']:>10,.0f}"
            f"{result['cpu']:>9.2f}"
            f"{result['memory']:>10.2f}"
            f"{result['disk']:>11.2f}"
        )

    print("=" * 90)


# ---------- ТОЧКА ВХОДА ----------


def main() -> None:
    """Запускает все профили нагрузочного тестирования."""

    results = []

    for rate in LOAD_PROFILES:
        result = run_sustained_benchmark(
            events_per_second=rate,
            duration=TEST_DURATION,
        )

        results.append(result)

    print_summary(results)

    test_priority_overflow()


if __name__ == "__main__":
    main()
