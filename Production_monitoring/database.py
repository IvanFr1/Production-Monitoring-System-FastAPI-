from sqlalchemy.ext.asyncio import create_async_engine, AsyncSession, async_sessionmaker
from sqlalchemy.orm import declarative_base

DATABASE_URL = "postgresql+asyncpg://production_user:strong_password@localhost:5432/production_menshen"


# Асинхронный движок
engine = create_async_engine(DATABASE_URL, echo=True, future=True)

# Асинхронная сессия
async_session_maker = async_sessionmaker(
    bind=engine,
    class_=AsyncSession,
    expire_on_commit=False,
    autoflush=False,
    autocommit=False
)

# Dependency для FastAPI
async def get_db():
    async with async_session_maker() as session:
        yield session

# Базовый класс моделей
Base = declarative_base()
