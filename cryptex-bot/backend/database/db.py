"""Подключение к базе данных SQLite"""
import os
from sqlalchemy.ext.asyncio import create_async_engine, AsyncSession, async_sessionmaker
from sqlalchemy.orm import sessionmaker
from database.models import Base

# Путь к файлу БД
DB_PATH = os.path.join(os.path.dirname(__file__), "..", "cryptex.db")
DATABASE_URL = f"sqlite+aiosqlite:///{DB_PATH}"

# Асинхронный движок
engine = create_async_engine(DATABASE_URL, echo=False)

# Фабрика сессий
AsyncSessionLocal = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)


async def init_db():
    """Создаёт все таблицы при первом запуске"""
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)


async def get_db() -> AsyncSession:
    """Генератор сессии для dependency injection FastAPI"""
    async with AsyncSessionLocal() as session:
        try:
            yield session
            await session.commit()
        except Exception:
            await session.rollback()
            raise
        finally:
            await session.close()


async def get_session() -> AsyncSession:
    """Возвращает сессию для прямого использования"""
    return AsyncSessionLocal()
