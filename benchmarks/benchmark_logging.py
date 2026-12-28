import json
import time
from pathlib import Path
from tempfile import TemporaryDirectory

import structlog

from app.core.config import LoggingSettings, get_settings
from app.core.logging import (
    configure_logging,
    get_logging_stats,
    shutdown_logging,
)


# ---------- ПАРАМЕТРЫ ТЕСТИРОВАНИЯ ----------


INFO_COUNT = 10_000
WARNING_COUNT = 1_000
ERROR_COUNT = 300
CRITICAL_COUNT = 100
AUDIT_COUNT = 500

QUEUE_SIZE = 5_000
PRIORITY_RESERVE = 1_000


# ---------- ЧТЕНИЕ ЖУРНАЛОВ ----------


def read_events(filepath: Path) -> list[dict]:
    """Читает события из JSON-журнала."""

    if not filepath.exists():
        return []

    with filepath.open(encoding="utf-8") as file:
        return [
            json.loads(line)
            for line in file
            if line.strip()
        ]


# ---------- НАГРУЗОЧНОЕ ТЕСТИРОВАНИЕ ----------


def run_benchmark() -> None:
    """Проверяет логирование при пиковой нагрузке."""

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

        total_messages = (
            INFO_COUNT
            + WARNING_COUNT
            + ERROR_COUNT
            + CRITICAL_COUNT
            + AUDIT_COUNT
        )

        normal_messages = INFO_COUNT + WARNING_COUNT

        priority_messages = (
            ERROR_COUNT
            + CRITICAL_COUNT
            + AUDIT_COUNT
        )

        max_queue_size = 0

        def measure_queue() -> None:
            nonlocal max_queue_size

            current_size = int(
                get_logging_stats()["queue_size"]
            )

            max_queue_size = max(
                max_queue_size,
                current_size,
            )

        try:
            configure_logging()

            monitoring_logger = structlog.get_logger(
                "app.monitoring"
            )

            audit_logger = structlog.get_logger(
                "app.audit"
            )

            print("=" * 60)
            print("НАГРУЗОЧНОЕ ТЕСТИРОВАНИЕ ЛОГИРОВАНИЯ")
            print("=" * 60)

            print(f"Основная очередь: {QUEUE_SIZE}")
            print(f"Приоритетный резерв: {PRIORITY_RESERVE}")
            print(
                f"Общая ёмкость: "
                f"{QUEUE_SIZE + PRIORITY_RESERVE}"
            )

            print("-" * 60)

            start_time = time.perf_counter()

            # ---------- INFO ----------

            for index in range(INFO_COUNT):
                monitoring_logger.info(
                    "cycle_completed",
                    imm_number=9,
                    cycle_time=7.442,
                    counter=index,
                )

                if index % 100 == 0:
                    measure_queue()

            measure_queue()

            # ---------- WARNING ----------

            for index in range(WARNING_COUNT):
                monitoring_logger.warning(
                    "cycle_time_exceeded",
                    imm_number=9,
                    nominal_cycle=7.4,
                    actual_cycle=8.5,
                    counter=index,
                )

                if index % 100 == 0:
                    measure_queue()

            measure_queue()

            stats_after_normal = get_logging_stats()

            # ---------- ERROR ----------

            for index in range(ERROR_COUNT):
                monitoring_logger.error(
                    "controller_connection_lost",
                    imm_number=9,
                    attempt=index,
                )

            measure_queue()

            # ---------- CRITICAL ----------

            for index in range(CRITICAL_COUNT):
                monitoring_logger.critical(
                    "monitoring_failure",
                    imm_number=9,
                    attempt=index,
                )

            measure_queue()

            # ---------- AUDIT ----------

            for index in range(AUDIT_COUNT):
                audit_logger.info(
                    "user_updated",
                    username="test_user",
                    action_id=index,
                )

            measure_queue()

            send_finished = time.perf_counter()

            final_stats = get_logging_stats()

            shutdown_logging()

            shutdown_finished = time.perf_counter()

        finally:
            shutdown_logging()
            settings.logging = original_logging

        # ---------- АНАЛИЗ ЖУРНАЛОВ ----------

        monitoring_events = read_events(
            directory / "monitoring.log"
        )

        audit_events = read_events(
            directory / "audit.log"
        )

        error_events = read_events(
            directory / "errors.log"
        )

        written_info = sum(
            event["level"] == "info"
            for event in monitoring_events
        )

        written_warning = sum(
            event["level"] == "warning"
            for event in monitoring_events
        )

        written_error = sum(
            event["level"] == "error"
            for event in monitoring_events
        )

        written_critical = sum(
            event["level"] == "critical"
            for event in monitoring_events
        )

        written_audit = len(audit_events)

        written_normal = (
            written_info
            + written_warning
        )

        written_priority = (
            written_error
            + written_critical
            + written_audit
        )

        total_written = (
            written_normal
            + written_priority
        )

        lost_normal = normal_messages - written_normal
        lost_priority = priority_messages - written_priority
        total_lost = total_messages - total_written

        send_duration = send_finished - start_time

        shutdown_duration = (
            shutdown_finished - send_finished
        )

        total_duration = (
            shutdown_finished - start_time
        )

        # ---------- РЕЗУЛЬТАТЫ ----------

        print("\nРЕЗУЛЬТАТЫ ПО КАТЕГОРИЯМ")
        print("-" * 60)

        print(
            f"{'Категория':<15}"
            f"{'Отправлено':>12}"
            f"{'Записано':>12}"
            f"{'Потеряно':>12}"
        )

        results = [
            ("INFO", INFO_COUNT, written_info),
            ("WARNING", WARNING_COUNT, written_warning),
            ("ERROR", ERROR_COUNT, written_error),
            ("CRITICAL", CRITICAL_COUNT, written_critical),
            ("AUDIT", AUDIT_COUNT, written_audit),
        ]

        for name, sent, written in results:
            print(
                f"{name:<15}"
                f"{sent:>12}"
                f"{written:>12}"
                f"{sent - written:>12}"
            )

        print("-" * 60)

        print(
            f"{'ВСЕГО':<15}"
            f"{total_messages:>12}"
            f"{total_written:>12}"
            f"{total_lost:>12}"
        )

        print("\nСТАТИСТИКА ОЧЕРЕДИ")
        print("-" * 60)

        print(
            "После обычных сообщений:",
            stats_after_normal["queue_size"],
        )

        print(
            "Перед остановкой:",
            final_stats["queue_size"],
        )

        print(
            "Максимальное наблюдаемое заполнение:",
            max_queue_size,
        )

        print(
            "Потеряно обычных сообщений:",
            lost_normal,
        )

        print(
            "Потеряно приоритетных сообщений:",
            lost_priority,
        )

        print(
            "Потери обычных сообщений:",
            f"{lost_normal / normal_messages * 100:.2f}%",
        )

        print(
            "Потери приоритетных сообщений:",
            f"{lost_priority / priority_messages * 100:.2f}%",
        )

        print("\nПРОИЗВОДИТЕЛЬНОСТЬ")
        print("-" * 60)

        print(f"Время отправки: {send_duration:.4f} сек")
        print(f"Время остановки: {shutdown_duration:.4f} сек")
        print(f"Общее время: {total_duration:.4f} сек")

        print(
            "Скорость отправки:",
            f"{total_messages / send_duration:,.0f} событий/сек",
        )

        print(
            "Скорость обработки:",
            f"{total_written / total_duration:,.0f} событий/сек",
        )

        print("\nРАЗМЕРЫ ЖУРНАЛОВ")
        print("-" * 60)

        total_size = 0

        for filepath in sorted(directory.glob("*.log")):
            size = filepath.stat().st_size

            total_size += size

            print(
                f"{filepath.name:<25}"
                f"{size / 1024:>10.2f} КБ"
            )

        print("-" * 60)

        print(
            f"Общий размер: {total_size / 1024:.2f} КБ"
        )

        print("\nПРОВЕРКА ЦЕЛОСТНОСТИ")
        print("-" * 60)

        assert total_lost == final_stats["dropped_messages"]

        assert lost_normal == final_stats["dropped_normal_messages"]

        assert lost_priority == final_stats["dropped_priority_messages"]

        assert len(error_events) == (
            written_error + written_critical
        )

        print("Счётчики потерь: OK")
        print("Журнал ошибок: OK")

        if lost_priority == 0:
            print("Приоритетные сообщения: OK")
        else:
            print("ВНИМАНИЕ: потеря приоритетных сообщений")

        print("=" * 60)


# ---------- ТОЧКА ВХОДА ----------


if __name__ == "__main__":
    run_benchmark()
