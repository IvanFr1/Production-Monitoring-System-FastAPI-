import logging

import pytest

from app.core.logging import ApplicationLogFilter


# ---------- ФИКСТУРЫ ----------


@pytest.fixture
def application_filter() -> ApplicationLogFilter:
    """Создаёт фильтр общего журнала приложения."""

    return ApplicationLogFilter()


# ---------- ОБЩИЙ ЖУРНАЛ ----------


@pytest.mark.parametrize(
    "logger_name",
    [
        "app",
        "app.main",
        "app.database",
        "app.core",
        "app.core.config",
        "app.services",
        "app.services.auth_service",
        "app.views",
        "app.views.imm_views",
    ],
)
def test_application_logger_allowed(
    application_filter: ApplicationLogFilter,
    logger_name: str,
) -> None:
    """Проверяет пропуск обычных событий приложения."""

    record = logging.LogRecord(
        name=logger_name,
        level=logging.INFO,
        pathname=__file__,
        lineno=1,
        msg="application_event",
        args=(),
        exc_info=None,
    )

    assert application_filter.filter(record) is True


# ---------- СПЕЦИАЛИЗИРОВАННЫЕ ЖУРНАЛЫ ----------


@pytest.mark.parametrize(
    "logger_name",
    [
        "app.monitoring",
        "app.audit",
        "app.access",
    ],
)
def test_specialized_logger_excluded(
    application_filter: ApplicationLogFilter,
    logger_name: str,
) -> None:
    """Проверяет исключение специализированных журналов."""

    record = logging.LogRecord(
        name=logger_name,
        level=logging.INFO,
        pathname=__file__,
        lineno=1,
        msg="specialized_event",
        args=(),
        exc_info=None,
    )

    assert application_filter.filter(record) is False


# ---------- ВЛОЖЕННЫЕ ЛОГГЕРЫ ----------


@pytest.mark.parametrize(
    "logger_name",
    [
        "app.monitoring.imm",
        "app.monitoring.loader",
        "app.monitoring.controller",
        "app.monitoring.imm.cycle",
        "app.audit.users",
        "app.audit.permissions",
        "app.access.http",
        "app.access.websocket",
    ],
)
def test_nested_logger_excluded(
    application_filter: ApplicationLogFilter,
    logger_name: str,
) -> None:
    """Проверяет исключение вложенных специализированных логгеров."""

    record = logging.LogRecord(
        name=logger_name,
        level=logging.INFO,
        pathname=__file__,
        lineno=1,
        msg="nested_event",
        args=(),
        exc_info=None,
    )

    assert application_filter.filter(record) is False


# ---------- ПОХОЖИЕ ИМЕНА ЛОГГЕРОВ ----------


@pytest.mark.parametrize(
    "logger_name",
    [
        "app.monitoring_service",
        "app.monitoring2",
        "app.audit_service",
        "app.auditor",
        "app.access_control",
        "app.accessibility",
    ],
)
def test_similar_logger_names_allowed(
    application_filter: ApplicationLogFilter,
    logger_name: str,
) -> None:
    """Проверяет отсутствие ложных совпадений имён логгеров."""

    record = logging.LogRecord(
        name=logger_name,
        level=logging.INFO,
        pathname=__file__,
        lineno=1,
        msg="similar_logger_event",
        args=(),
        exc_info=None,
    )

    assert application_filter.filter(record) is True


# ---------- НЕЗАВИСИМОСТЬ ОТ УРОВНЯ ЛОГИРОВАНИЯ ----------


@pytest.mark.parametrize(
    "level",
    [
        logging.DEBUG,
        logging.INFO,
        logging.WARNING,
        logging.ERROR,
        logging.CRITICAL,
    ],
)
def test_application_filter_all_levels(
    application_filter: ApplicationLogFilter,
    level: int,
) -> None:
    """Проверяет пропуск всех уровней обычного логгера."""

    record = logging.LogRecord(
        name="app.main",
        level=level,
        pathname=__file__,
        lineno=1,
        msg="application_event",
        args=(),
        exc_info=None,
    )

    assert application_filter.filter(record) is True


@pytest.mark.parametrize(
    "level",
    [
        logging.DEBUG,
        logging.INFO,
        logging.WARNING,
        logging.ERROR,
        logging.CRITICAL,
    ],
)
def test_specialized_filter_all_levels(
    application_filter: ApplicationLogFilter,
    level: int,
) -> None:
    """Проверяет исключение всех уровней специального логгера."""

    record = logging.LogRecord(
        name="app.monitoring",
        level=level,
        pathname=__file__,
        lineno=1,
        msg="monitoring_event",
        args=(),
        exc_info=None,
    )

    assert application_filter.filter(record) is False
