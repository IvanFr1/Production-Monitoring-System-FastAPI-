from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict
from sqlalchemy import URL

# ---------- НАСТРОЙКИ БАЗЫ ДАННЫХ ----------


class DatabaseSettings(BaseModel):
    """Настройки подключения к PostgreSQL."""

    host: str = "localhost"
    port: int = Field(default=5432, ge=1, le=65535)
    name: str = Field(min_length=1)
    user: str = Field(min_length=1)
    password: SecretStr = Field(min_length=1)
    echo: bool = False

    @property
    def async_url(self) -> URL:
        """Возвращает URL асинхронного подключения к PostgreSQL."""

        return URL.create(
            drivername="postgresql+asyncpg",
            username=self.user,
            password=self.password.get_secret_value(),
            host=self.host,
            port=self.port,
            database=self.name,
        )


# ---------- НАСТРОЙКИ АВТОРИЗАЦИИ ----------


class AuthSettings(BaseModel):
    """Настройки авторизации и пользовательских сессий."""

    secret_key: SecretStr = Field(min_length=32)
    developer_username: str = Field(min_length=1)
    developer_password: SecretStr = Field(min_length=1)


# ---------- НАСТРОЙКИ ЛОГИРОВАНИЯ ----------


class LoggingSettings(BaseModel):
    """Настройки логирования приложения."""

    # Уровень логирования
    level: Literal[
        "DEBUG",
        "INFO",
        "WARNING",
        "ERROR",
        "CRITICAL",
    ] = "INFO"

    # Способы вывода
    console_enabled: bool = True
    file_enabled: bool = True

    # Директория хранения
    directory: Path = Path("logs")

    # Количество сохраняемых ежедневных архивов
    retention_days: int = Field(default=30, ge=1)
    monitoring_retention_days: int = Field(default=30, ge=1)
    error_retention_days: int = Field(default=90, ge=1)
    access_retention_days: int = Field(default=14, ge=1)
    audit_retention_days: int = Field(default=180, ge=1)

    # Логирование HTTP-запросов
    access_enabled: bool = True
    slow_request_ms: int = Field(default=500, ge=1)
    log_static_files: bool = False

    # Сжатие архивов
    compression_enabled: bool = True

    # Основная ёмкость очереди сообщений
    queue_size: int = Field(default=5_000, ge=1)

    # Резерв для критических ошибок и событий аудита
    priority_queue_reserve: int = Field(default=1_000, ge=0)

    @property
    def total_queue_size(self) -> int:
        """Возвращает общую ёмкость очереди с учётом резерва."""

        return self.queue_size + self.priority_queue_reserve


# ---------- ОБЩИЕ НАСТРОЙКИ ПРИЛОЖЕНИЯ ----------


class Settings(BaseSettings):
    """Настройки приложения."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        env_nested_delimiter="__",
        extra="ignore",
    )

    # Приложение
    app_name: str = "Production Monitoring System"
    debug: bool = False

    # База данных
    database: DatabaseSettings

    # Авторизация
    auth: AuthSettings

    # Логирование
    logging: LoggingSettings = Field(default_factory=LoggingSettings)

    # Включение мониторинга оборудования
    monitoring_enabled: bool = False

    # Интервалы опроса оборудования в секундах
    tpa_poll_interval: float = Field(default=0.02, gt=0)
    loader_poll_interval: float = Field(default=5.0, gt=0)

    # Интервал обновления дашборда в секундах
    dashboard_update_interval: float = Field(default=1.0, gt=0)

    # Таймаут HTTP-запросов в секундах
    http_timeout: float = Field(default=2.0, gt=0)

    # Интервал обновления конфигурации оборудования в секундах
    config_refresh_interval: float = Field(default=60.0, gt=0)

    # Время до определения простоя оборудования в секундах
    work_timeout: int = Field(default=60, gt=0)


# ---------- ПОЛУЧЕНИЕ НАСТРОЕК ----------


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Возвращает кешированный экземпляр настроек приложения."""

    return Settings()  # pyright: ignore[reportCallIssue]
