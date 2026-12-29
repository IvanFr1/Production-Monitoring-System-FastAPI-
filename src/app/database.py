from collections.abc import AsyncGenerator

from sqlalchemy.ext.asyncio import (
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)
from sqlalchemy.orm import DeclarativeBase

from app.core.config import get_settings

settings = get_settings()


# ---------- БАЗОВЫЙ КЛАСС МОДЕЛЕЙ ----------


class Base(DeclarativeBase):
    """Базовый класс всех ORM-моделей приложения."""


# ---------- АСИНХРОННЫЙ ДВИЖОК ----------


engine = create_async_engine(
    url=settings.database.async_url,
    echo=settings.database.echo,
)


# ---------- ФАБРИКА СЕССИЙ ----------


async_session_maker = async_sessionmaker(
    bind=engine,
    expire_on_commit=False,
    autoflush=False,
)


# ---------- ЗАВИСИМОСТЬ FASTAPI ----------


async def get_db() -> AsyncGenerator[AsyncSession, None]:
    """Предоставляет асинхронную сессию базы данных."""

    async with async_session_maker() as session:
        yield session
        