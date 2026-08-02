from typing import AsyncGenerator

from app.core.config import get_async_database_url, get_settings
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

settings = get_settings()
# Pool sizing is explicit because background study/ingestion generation tasks
# check out connections from this same pool as request handling. On SQLAlchemy's
# defaults (5 + 10 overflow) a handful of concurrent generations can starve the
# request path, which shows up as "the page took forever" rather than as an
# error. ``pool_pre_ping`` discards connections a proxy or Postgres idle timeout
# killed underneath us; ``pool_recycle`` retires them at 30 min so that is rare.
engine = create_async_engine(
    get_async_database_url(settings.database_url),
    future=True,
    echo=False,
    pool_size=20,
    max_overflow=10,
    pool_pre_ping=True,
    pool_recycle=1800,
)
async_session_factory = async_sessionmaker(
    engine, expire_on_commit=False, class_=AsyncSession
)


async def get_session() -> AsyncGenerator[AsyncSession, None]:
    async with async_session_factory() as session:
        try:
            yield session
        finally:
            await session.close()
