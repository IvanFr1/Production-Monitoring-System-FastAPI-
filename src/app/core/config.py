from functools import lru_cache

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Настройки приложения."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    # Application
    app_name: str = "Production Monitoring System"
    debug: bool = False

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
