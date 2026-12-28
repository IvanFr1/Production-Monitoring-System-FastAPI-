import os
from collections.abc import Iterator
from pathlib import Path

import pytest
from pydantic import SecretStr, ValidationError
from sqlalchemy import URL

from app.core.config import (
    AuthSettings,
    DatabaseSettings,
    LoggingSettings,
    Settings,
    get_settings,
)


# ---------- ФИКСТУРЫ ----------


@pytest.fixture
def database_settings() -> DatabaseSettings:
    """Создаёт тестовые настройки базы данных."""

    return DatabaseSettings(
        name="test_database",
        user="test_user",
        password=SecretStr("test_password"),
    )


@pytest.fixture
def settings_env(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    """Создаёт изолированное окружение настроек."""

    # Переходим во временную директорию без рабочего .env
    monkeypatch.chdir(tmp_path)

    # Удаляем переменные окружения приложения
    fields = {name.upper() for name in Settings.model_fields}

    for key in list(os.environ):
        if key.upper().split("__", 1)[0] in fields:
            monkeypatch.delenv(key, raising=False)

    # Настройки тестовой базы данных
    monkeypatch.setenv("DATABASE__NAME", "test_database")
    monkeypatch.setenv("DATABASE__USER", "test_user")
    monkeypatch.setenv("DATABASE__PASSWORD", "test_password")

    # Настройки тестовой авторизации
    monkeypatch.setenv("AUTH__SECRET_KEY", "a" * 32)
    monkeypatch.setenv("AUTH__DEVELOPER_USERNAME", "developer")
    monkeypatch.setenv("AUTH__DEVELOPER_PASSWORD", "test_password")


@pytest.fixture
def settings_cache(settings_env: None) -> Iterator[None]:
    """Очищает кеш настроек до и после теста."""

    get_settings.cache_clear()

    try:
        yield
    finally:
        get_settings.cache_clear()


# ---------- НАСТРОЙКИ БАЗЫ ДАННЫХ ----------


def test_database_defaults(
    database_settings: DatabaseSettings,
) -> None:
    """Проверяет значения по умолчанию."""

    assert database_settings.host == "localhost"
    assert database_settings.port == 5432
    assert database_settings.echo is False


def test_database_async_url(
    database_settings: DatabaseSettings,
) -> None:
    """Проверяет формирование URL подключения."""

    url = database_settings.async_url

    assert isinstance(url, URL)
    assert url.drivername == "postgresql+asyncpg"
    assert url.username == "test_user"
    assert url.password == "test_password"
    assert url.host == "localhost"
    assert url.port == 5432
    assert url.database == "test_database"


@pytest.mark.parametrize(
    "port",
    [1, 5432, 65535],
)
def test_database_valid_port(port: int) -> None:
    """Проверяет допустимые номера портов."""

    settings = DatabaseSettings(
        name="test_database",
        user="test_user",
        password=SecretStr("test_password"),
        port=port,
    )

    assert settings.port == port


@pytest.mark.parametrize(
    "port",
    [-1, 0, 65536, 100000],
)
def test_database_invalid_port(port: int) -> None:
    """Проверяет отклонение недопустимых портов."""

    with pytest.raises(ValidationError) as exc_info:
        DatabaseSettings(
            name="test_database",
            user="test_user",
            password=SecretStr("test_password"),
            port=port,
        )

    assert exc_info.value.errors()[0]["loc"] == ("port",)


@pytest.mark.parametrize(
    "field",
    ["name", "user", "password"],
)
def test_database_empty_fields(field: str) -> None:
    """Проверяет отклонение пустых обязательных полей."""

    data = {
        "name": "test_database",
        "user": "test_user",
        "password": "test_password",
    }

    data[field] = ""

    with pytest.raises(ValidationError) as exc_info:
        DatabaseSettings.model_validate(data)

    assert exc_info.value.errors()[0]["loc"] == (field,)


def test_database_password_hidden(
    database_settings: DatabaseSettings,
) -> None:
    """Проверяет маскирование пароля базы данных."""

    assert "test_password" not in str(database_settings)
    assert "test_password" not in repr(database_settings)
    assert "test_password" not in str(database_settings.async_url)
    assert "test_password" not in database_settings.model_dump_json()


def test_database_password_special_characters() -> None:
    """Проверяет обработку специальных символов в пароле."""

    password = "Test@123:/?#%&"

    settings = DatabaseSettings(
        name="test_database",
        user="test_user",
        password=SecretStr(password),
    )

    assert settings.async_url.password == password
    assert password not in str(settings.async_url)


# ---------- НАСТРОЙКИ АВТОРИЗАЦИИ ----------


def test_auth_valid_settings() -> None:
    """Проверяет корректные настройки авторизации."""

    settings = AuthSettings(
        secret_key=SecretStr("a" * 32),
        developer_username="developer",
        developer_password=SecretStr("test_password"),
    )

    assert settings.developer_username == "developer"
    assert len(settings.secret_key.get_secret_value()) == 32


@pytest.mark.parametrize(
    "length",
    [0, 1, 15, 31],
)
def test_auth_invalid_secret_key(length: int) -> None:
    """Проверяет минимальную длину секретного ключа."""

    with pytest.raises(ValidationError) as exc_info:
        AuthSettings(
            secret_key=SecretStr("a" * length),
            developer_username="developer",
            developer_password=SecretStr("test_password"),
        )

    assert exc_info.value.errors()[0]["loc"] == ("secret_key",)


@pytest.mark.parametrize(
    "field",
    ["developer_username", "developer_password"],
)
def test_auth_empty_fields(field: str) -> None:
    """Проверяет отклонение пустых учётных данных."""

    data = {
        "secret_key": "a" * 32,
        "developer_username": "developer",
        "developer_password": "test_password",
    }

    data[field] = ""

    with pytest.raises(ValidationError) as exc_info:
        AuthSettings.model_validate(data)

    assert exc_info.value.errors()[0]["loc"] == (field,)


def test_auth_secrets_hidden() -> None:
    """Проверяет маскирование секретных данных."""

    secret_key = "a" * 32
    password = "test_password"

    settings = AuthSettings(
        secret_key=SecretStr(secret_key),
        developer_username="developer",
        developer_password=SecretStr(password),
    )

    assert secret_key not in str(settings)
    assert password not in str(settings)
    assert secret_key not in repr(settings)
    assert password not in repr(settings)
    assert secret_key not in settings.model_dump_json()
    assert password not in settings.model_dump_json()


# ---------- НАСТРОЙКИ ЛОГИРОВАНИЯ ----------


def test_logging_defaults() -> None:
    """Проверяет настройки логирования по умолчанию."""

    settings = LoggingSettings()

    assert settings.level == "INFO"
    assert settings.console_enabled is True
    assert settings.file_enabled is True
    assert settings.directory == Path("logs")

    assert settings.retention_days == 30
    assert settings.monitoring_retention_days == 30
    assert settings.error_retention_days == 90
    assert settings.access_retention_days == 14
    assert settings.audit_retention_days == 180

    assert settings.access_enabled is True
    assert settings.slow_request_ms == 500
    assert settings.log_static_files is False

    assert settings.compression_enabled is True
    assert settings.queue_size == 5000


@pytest.mark.parametrize(
    "level",
    ["DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"],
)
def test_logging_valid_levels(level: str) -> None:
    """Проверяет допустимые уровни логирования."""

    settings = LoggingSettings.model_validate(
        {"level": level}
    )

    assert settings.level == level


@pytest.mark.parametrize(
    "level",
    ["TEST", "TRACE", "INVALID", "info", ""],
)
def test_logging_invalid_levels(level: str) -> None:
    """Проверяет отклонение неизвестных уровней логирования."""

    with pytest.raises(ValidationError) as exc_info:
        LoggingSettings.model_validate({"level": level})

    assert exc_info.value.errors()[0]["loc"] == ("level",)


@pytest.mark.parametrize(
    "field",
    [
        "retention_days",
        "monitoring_retention_days",
        "error_retention_days",
        "access_retention_days",
        "audit_retention_days",
        "slow_request_ms",
        "queue_size",
    ],
)
@pytest.mark.parametrize(
    "value",
    [0, -1],
)
def test_logging_invalid_positive_fields(
    field: str,
    value: int,
) -> None:
    """Проверяет отклонение нулевых и отрицательных значений."""

    with pytest.raises(ValidationError) as exc_info:
        LoggingSettings.model_validate({field: value})

    assert exc_info.value.errors()[0]["loc"] == (field,)


def test_logging_custom_directory() -> None:
    """Проверяет преобразование строки в объект Path."""

    settings = LoggingSettings.model_validate(
        {"directory": "/var/log/pms"}
    )

    assert isinstance(settings.directory, Path)
    assert settings.directory == Path("/var/log/pms")


# ---------- НАСТРОЙКИ МОНИТОРИНГА ----------


def test_monitoring_defaults(settings_env: None) -> None:
    """Проверяет настройки мониторинга по умолчанию."""

    settings = Settings()  # pyright: ignore[reportCallIssue]

    assert settings.monitoring_enabled is False
    assert settings.tpa_poll_interval == 0.02
    assert settings.loader_poll_interval == 5.0
    assert settings.dashboard_update_interval == 1.0
    assert settings.http_timeout == 2.0
    assert settings.config_refresh_interval == 60.0
    assert settings.work_timeout == 60


@pytest.mark.parametrize(
    "field",
    [
        "tpa_poll_interval",
        "loader_poll_interval",
        "dashboard_update_interval",
        "http_timeout",
        "config_refresh_interval",
        "work_timeout",
    ],
)
@pytest.mark.parametrize(
    "value",
    ["0", "-1"],
)
def test_monitoring_invalid_intervals(
    settings_env: None,
    monkeypatch: pytest.MonkeyPatch,
    field: str,
    value: str,
) -> None:
    """Проверяет отклонение недопустимых интервалов."""

    monkeypatch.setenv(field.upper(), value)

    with pytest.raises(ValidationError) as exc_info:
        Settings()  # pyright: ignore[reportCallIssue]

    assert exc_info.value.errors()[0]["loc"] == (field,)


def test_monitoring_enabled(
    settings_env: None,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Проверяет включение мониторинга через окружение."""

    monkeypatch.setenv("MONITORING_ENABLED", "true")

    settings = Settings()  # pyright: ignore[reportCallIssue]

    assert settings.monitoring_enabled is True


# ---------- ПЕРЕМЕННЫЕ ОКРУЖЕНИЯ ----------


def test_application_defaults(settings_env: None) -> None:
    """Проверяет базовые настройки приложения."""

    settings = Settings()  # pyright: ignore[reportCallIssue]

    assert settings.app_name == "Production Monitoring System"
    assert settings.debug is False


def test_environment_override(
    settings_env: None,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Проверяет переопределение настроек через окружение."""

    monkeypatch.setenv("APP_NAME", "PMS Test")
    monkeypatch.setenv("DEBUG", "true")
    monkeypatch.setenv("TPA_POLL_INTERVAL", "0.05")

    settings = Settings()  # pyright: ignore[reportCallIssue]

    assert settings.app_name == "PMS Test"
    assert settings.debug is True
    assert settings.tpa_poll_interval == 0.05


def test_nested_environment_settings(
    settings_env: None,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Проверяет загрузку вложенных настроек."""

    monkeypatch.setenv("DATABASE__PORT", "5555")
    monkeypatch.setenv("LOGGING__LEVEL", "DEBUG")
    monkeypatch.setenv("LOGGING__QUEUE_SIZE", "10000")
    monkeypatch.setenv("AUTH__DEVELOPER_USERNAME", "test_admin")

    settings = Settings()  # pyright: ignore[reportCallIssue]

    assert settings.database.port == 5555
    assert settings.logging.level == "DEBUG"
    assert settings.logging.queue_size == 10000
    assert settings.auth.developer_username == "test_admin"


def test_dotenv_loading(
    settings_env: None,
    tmp_path: Path,
) -> None:
    """Проверяет загрузку настроек из временного .env."""

    env_file = tmp_path / ".env"

    env_file.write_text(
        "APP_NAME=Test PMS\n"
        "DEBUG=true\n"
        "LOGGING__LEVEL=WARNING\n",
        encoding="utf-8",
    )

    settings = Settings()  # pyright: ignore[reportCallIssue]

    assert settings.app_name == "Test PMS"
    assert settings.debug is True
    assert settings.logging.level == "WARNING"


def test_environment_priority(
    settings_env: None,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Проверяет приоритет переменных окружения над .env."""

    env_file = tmp_path / ".env"

    env_file.write_text(
        "APP_NAME=From file\n",
        encoding="utf-8",
    )

    monkeypatch.setenv("APP_NAME", "From environment")

    settings = Settings()  # pyright: ignore[reportCallIssue]

    assert settings.app_name == "From environment"


# ---------- КЕШИРОВАНИЕ НАСТРОЕК ----------


def test_settings_cache(settings_cache: None) -> None:
    """Проверяет повторное использование объекта настроек."""

    first = get_settings()
    second = get_settings()

    assert first is second

    cache_info = get_settings.cache_info()

    assert cache_info.hits == 1
    assert cache_info.misses == 1
    assert cache_info.currsize == 1
    assert cache_info.maxsize == 1


def test_settings_cache_reset(
    settings_cache: None,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Проверяет обновление настроек после очистки кеша."""

    monkeypatch.setenv("APP_NAME", "First application")

    first = get_settings()

    monkeypatch.setenv("APP_NAME", "Second application")

    second = get_settings()

    assert first is second
    assert second.app_name == "First application"

    get_settings.cache_clear()

    third = get_settings()

    assert third is not first
    assert third.app_name == "Second application"
