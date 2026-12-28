import gzip
import json
import logging
from pathlib import Path
from unittest.mock import patch

import pytest

from app.core.logging import (
    _create_file_handler,
    _get_shared_processors,
    _gzip_namer,
    _gzip_rotator,
)


# ---------- ФОРМИРОВАНИЕ ИМЕНИ АРХИВА ----------


@pytest.mark.parametrize(
    ("filename", "expected"),
    [
        ("application.log", "application.log.gz"),
        ("monitoring.log", "monitoring.log.gz"),
        ("errors.log", "errors.log.gz"),
        ("audit.log", "audit.log.gz"),
        (
            "application.log.2026-12-28",
            "application.log.2026-12-28.gz",
        ),
    ],
)
def test_gzip_namer(
    filename: str,
    expected: str,
) -> None:
    """Проверяет формирование имени gzip-архива."""

    assert _gzip_namer(filename) == expected


# ---------- СЖАТИЕ ФАЙЛОВ ----------


def test_gzip_rotator_creates_archive(tmp_path: Path) -> None:
    """Проверяет создание архива и удаление исходного файла."""

    source = tmp_path / "application.log"
    destination = tmp_path / "application.log.gz"

    source.write_text(
        "Application started",
        encoding="utf-8",
    )

    _gzip_rotator(str(source), str(destination))

    assert destination.exists()
    assert destination.is_file()
    assert not source.exists()


def test_gzip_rotator_preserves_content(tmp_path: Path) -> None:
    """Проверяет сохранение содержимого после сжатия."""

    source = tmp_path / "application.log"
    destination = tmp_path / "application.log.gz"

    content = (
        "Application started\n"
        "Monitoring started\n"
        "Application stopped\n"
    )

    source.write_text(content, encoding="utf-8")

    _gzip_rotator(str(source), str(destination))

    with gzip.open(destination, "rt", encoding="utf-8") as archive:
        restored_content = archive.read()

    assert restored_content == content


def test_gzip_rotator_unicode(tmp_path: Path) -> None:
    """Проверяет сохранение кириллицы после сжатия."""

    source = tmp_path / "monitoring.log"
    destination = tmp_path / "monitoring.log.gz"

    content = (
        "ТПА №9 начал работу\n"
        "Пресс-форма М-125 установлена\n"
        "Время цикла составляет 7,442 секунды\n"
    )

    source.write_text(content, encoding="utf-8")

    _gzip_rotator(str(source), str(destination))

    with gzip.open(destination, "rt", encoding="utf-8") as archive:
        assert archive.read() == content


def test_gzip_rotator_empty_file(tmp_path: Path) -> None:
    """Проверяет сжатие пустого файла."""

    source = tmp_path / "empty.log"
    destination = tmp_path / "empty.log.gz"

    source.touch()

    _gzip_rotator(str(source), str(destination))

    assert destination.exists()
    assert not source.exists()

    with gzip.open(destination, "rb") as archive:
        assert archive.read() == b""


def test_gzip_rotator_large_file(tmp_path: Path) -> None:
    """Проверяет сжатие большого повторяющегося журнала."""

    source = tmp_path / "monitoring.log"
    destination = tmp_path / "monitoring.log.gz"

    content = (
        "IMM 9 cycle completed, cycle_time=7.442\n"
        * 50_000
    )

    source.write_text(content, encoding="utf-8")

    original_size = source.stat().st_size

    _gzip_rotator(str(source), str(destination))

    compressed_size = destination.stat().st_size

    assert compressed_size < original_size

    with gzip.open(destination, "rt", encoding="utf-8") as archive:
        assert archive.read() == content


def test_gzip_rotator_json_content(tmp_path: Path) -> None:
    """Проверяет сохранение структуры JSON-журнала."""

    source = tmp_path / "monitoring.log"
    destination = tmp_path / "monitoring.log.gz"

    events = [
        {
            "event": "imm_started",
            "imm_number": 9,
            "cycle_time": 7.442,
        },
        {
            "event": "imm_stopped",
            "imm_number": 9,
        },
    ]

    content = "\n".join(
        json.dumps(event, ensure_ascii=False)
        for event in events
    )

    source.write_text(content, encoding="utf-8")

    _gzip_rotator(str(source), str(destination))

    with gzip.open(destination, "rt", encoding="utf-8") as archive:
        restored_events = [
            json.loads(line)
            for line in archive
        ]

    assert restored_events == events


# ---------- ОБРАБОТКА ОШИБОК ----------


def test_gzip_rotator_missing_source(tmp_path: Path) -> None:
    """Проверяет обработку отсутствующего исходного файла."""

    source = tmp_path / "missing.log"
    destination = tmp_path / "missing.log.gz"

    _gzip_rotator(str(source), str(destination))

    assert not source.exists()
    assert not destination.exists()
    assert not list(tmp_path.iterdir())


def test_gzip_rotator_preserves_source_on_error(
    tmp_path: Path,
) -> None:
    """Проверяет сохранение исходного файла при ошибке сжатия."""

    source = tmp_path / "application.log"
    destination = tmp_path / "application.log.gz"

    content = "Important production data"

    source.write_text(content, encoding="utf-8")

    with (
        patch(
            "app.core.logging.shutil.copyfileobj",
            side_effect=OSError("Disk full"),
        ),
        pytest.raises(OSError, match="Disk full"),
    ):
        _gzip_rotator(str(source), str(destination))

    assert source.exists()
    assert source.read_text(encoding="utf-8") == content
    assert not destination.exists()


def test_gzip_rotator_cleanup_after_error(
    tmp_path: Path,
) -> None:
    """Проверяет удаление временных файлов после ошибки."""

    source = tmp_path / "application.log"
    destination = tmp_path / "application.log.gz"

    source.write_text("Test data", encoding="utf-8")

    with (
        patch(
            "app.core.logging.shutil.copyfileobj",
            side_effect=OSError("Compression failed"),
        ),
        pytest.raises(OSError, match="Compression failed"),
    ):
        _gzip_rotator(str(source), str(destination))

    assert not list(tmp_path.glob("*.tmp"))
    assert source.exists()


def test_gzip_rotator_cleanup_after_success(
    tmp_path: Path,
) -> None:
    """Проверяет удаление временных файлов после сжатия."""

    source = tmp_path / "application.log"
    destination = tmp_path / "application.log.gz"

    source.write_text("Test data", encoding="utf-8")

    _gzip_rotator(str(source), str(destination))

    assert not list(tmp_path.glob("*.tmp"))
    assert destination.exists()


def test_gzip_rotator_preserves_existing_archive_on_error(
    tmp_path: Path,
) -> None:
    """Проверяет сохранение существующего архива при ошибке сжатия."""

    source = tmp_path / "application.log"
    destination = tmp_path / "application.log.gz"

    source.write_text("New data", encoding="utf-8")

    with gzip.open(destination, "wt", encoding="utf-8") as archive:
        archive.write("Previous data")

    with (
        patch(
            "app.core.logging.shutil.copyfileobj",
            side_effect=OSError("Disk full"),
        ),
        pytest.raises(OSError, match="Disk full"),
    ):
        _gzip_rotator(str(source), str(destination))

    with gzip.open(destination, "rt", encoding="utf-8") as archive:
        assert archive.read() == "Previous data"

    assert source.exists()


# ---------- НАСТРОЙКИ РОТАЦИИ ----------


def test_rotation_configuration(tmp_path: Path) -> None:
    """Проверяет параметры ежедневной ротации."""

    handler = _create_file_handler(
        filepath=tmp_path / "application.log",
        retention_days=30,
        processors=_get_shared_processors(),
        compression_enabled=True,
    )

    try:
        assert handler.when == "MIDNIGHT"
        assert handler.interval == 86_400
        assert handler.backupCount == 30
        assert handler.utc is True
        assert handler.delay is True
        assert handler.namer is _gzip_namer
        assert handler.rotator is _gzip_rotator

    finally:
        handler.close()


@pytest.mark.parametrize(
    "retention_days",
    [1, 7, 14, 30, 90, 180],
)
def test_rotation_retention_settings(
    tmp_path: Path,
    retention_days: int,
) -> None:
    """Проверяет установку количества сохраняемых архивов."""

    handler = _create_file_handler(
        filepath=tmp_path / "application.log",
        retention_days=retention_days,
        processors=_get_shared_processors(),
        compression_enabled=True,
    )

    try:
        assert handler.backupCount == retention_days

    finally:
        handler.close()


# ---------- ФАКТИЧЕСКАЯ РОТАЦИЯ ----------


def test_rotation_with_compression(tmp_path: Path) -> None:
    """Проверяет создание gzip-архива при ротации."""

    filepath = tmp_path / "application.log"

    handler = _create_file_handler(
        filepath=filepath,
        retention_days=30,
        processors=_get_shared_processors(),
        compression_enabled=True,
    )

    try:
        filepath.write_text(
            "Application started",
            encoding="utf-8",
        )

        handler.doRollover()

        archives = list(tmp_path.glob("application.log.*.gz"))

        assert len(archives) == 1

        with gzip.open(archives[0], "rt", encoding="utf-8") as archive:
            assert archive.read() == "Application started"

    finally:
        handler.close()


def test_rotation_without_compression(tmp_path: Path) -> None:
    """Проверяет ротацию с отключённым сжатием."""

    filepath = tmp_path / "application.log"

    handler = _create_file_handler(
        filepath=filepath,
        retention_days=30,
        processors=_get_shared_processors(),
        compression_enabled=False,
    )

    try:
        assert handler.namer is None
        assert handler.rotator is None

        filepath.write_text(
            "Application started",
            encoding="utf-8",
        )

        handler.doRollover()

        archives = list(tmp_path.glob("application.log.*"))

        assert len(archives) == 1
        assert archives[0].suffix != ".gz"

        assert (
            archives[0].read_text(encoding="utf-8")
            == "Application started"
        )

    finally:
        handler.close()


# ---------- УДАЛЕНИЕ СТАРЫХ АРХИВОВ ----------


def test_old_archives_deleted(tmp_path: Path) -> None:
    """Проверяет удаление наиболее старых архивов."""

    filepath = tmp_path / "application.log"

    handler = _create_file_handler(
        filepath=filepath,
        retention_days=2,
        processors=_get_shared_processors(),
        compression_enabled=True,
    )

    try:
        for day in range(1, 4):
            archive = tmp_path / f"application.log.2020-01-{day:02d}.gz"

            with gzip.open(archive, "wt", encoding="utf-8") as file:
                file.write(f"Log {day}")

        filepath.write_text("Current log", encoding="utf-8")

        handler.doRollover()

        archives = list(tmp_path.glob("application.log.*.gz"))

        assert len(archives) == 2

        assert not (tmp_path / "application.log.2020-01-01.gz").exists()
        assert not (tmp_path / "application.log.2020-01-02.gz").exists()
        assert (tmp_path / "application.log.2020-01-03.gz").exists()

    finally:
        handler.close()


def test_rotation_preserves_unrelated_files(tmp_path: Path) -> None:
    """Проверяет сохранение файлов других журналов."""

    filepath = tmp_path / "application.log"

    unrelated_files = [
        tmp_path / "audit.log",
        tmp_path / "monitoring.log",
        tmp_path / "errors.log.2020-01-01.gz",
        tmp_path / "important.txt",
    ]

    for file in unrelated_files:
        file.write_text("Important data", encoding="utf-8")

    handler = _create_file_handler(
        filepath=filepath,
        retention_days=1,
        processors=_get_shared_processors(),
        compression_enabled=True,
    )

    try:
        filepath.write_text("Current log", encoding="utf-8")

        handler.doRollover()

        for file in unrelated_files:
            assert file.exists()
            assert file.read_text(encoding="utf-8") == "Important data"

    finally:
        handler.close()


# ---------- ПРОДОЛЖЕНИЕ ЗАПИСИ ----------


def test_logging_after_rotation(tmp_path: Path) -> None:
    """Проверяет продолжение записи после ротации."""

    filepath = tmp_path / "application.log"

    handler = _create_file_handler(
        filepath=filepath,
        retention_days=30,
        processors=_get_shared_processors(),
        compression_enabled=True,
    )

    try:
        filepath.write_text("Previous log", encoding="utf-8")

        handler.doRollover()

        record = logging.LogRecord(
            name="app.main",
            level=logging.INFO,
            pathname=__file__,
            lineno=1,
            msg="application_restarted",
            args=(),
            exc_info=None,
        )

        handler.handle(record)
        handler.flush()

        assert filepath.exists()

        content = filepath.read_text(encoding="utf-8")

        event = json.loads(content)

        assert event["event"] == "application_restarted"
        assert event["level"] == "info"
        assert event["logger"] == "app.main"

        assert len(list(tmp_path.glob("*.gz"))) == 1

    finally:
        handler.close()
