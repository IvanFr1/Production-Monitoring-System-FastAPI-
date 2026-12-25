from functools import lru_cache

from pydantic import BaseModel, Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict
from sqlalchemy import URL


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
        """URL асинхронного подключения к PostgreSQL"""
        return URL.create(
            drivername="postgresql+asyncpg",
            username=self.user,
            password=self.password.get_secret_value(),
            host=self.host,
            port=self.port,
            database=self.name,
        )


class AuthSettings(BaseModel):
    """Настройки авторизации и пользовательских сессий."""

    secret_key: SecretStr = Field(min_length=32)
    developer_username: str = Field(min_length=1)
    developer_password: SecretStr = Field(min_length=1)


class Settings(BaseSettings):
    """Настройки приложения."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        env_nested_delimiter="__",
        extra="ignore",
    )

    # Application
    app_name: str = "Production Monitoring System"
    debug: bool = False

    # Database
    database: DatabaseSettings

    # Authentication
    auth: AuthSettings

    # Monitoring
    tpa_poll_interval: float = Field(default=0.02, gt=0)
    loader_poll_interval: float = Field(default=5.0, gt=0)
    dashboard_update_interval: float = Field(default=1.0, gt=0)
    http_timeout: float = Field(default=2.0, gt=0)
    config_refresh_interval: float = Field(default=60.0, gt=0)
    work_timeout: int = Field(default=60, gt=0)


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Возвращает кешированный экземпляр настроек приложения."""
    return Settings()
