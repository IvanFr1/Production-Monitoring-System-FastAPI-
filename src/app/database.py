from collections.abc import AsyncIterator

from sqlalchemy.ext.asyncio import (
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)
from sqlalchemy.orm import DeclarativeBase

from app.core.config import get_settings

settings = get_settings()


class Base(DeclarativeBase):
    """Базовый класс всех ORM-моделей приложения."""


engine = create_async_engine(
    url=settings.database.async_url,
    echo=settings.database.echo,
)


async_session_maker = async_sessionmaker(
    bind=engine,
    expire_on_commit=False,
    autoflush=False,
)


async def get_db() -> AsyncIterator[AsyncSession]:
    """Предоставляет асинхронную сессию базы данных."""

    async with async_session_maker() as session:
        yield session
