from __future__ import annotations

from sqlalchemy import event
from sqlalchemy.engine import Engine
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.orm import DeclarativeBase


class Base(DeclarativeBase):
    pass


@event.listens_for(Engine, "connect")
def _sqlite_fk_pragma(dbapi_connection, _record):  # pragma: no cover - faqat sqlite (testlar) uchun
    if dbapi_connection.__class__.__module__.startswith(("sqlite3", "aiosqlite")) or "sqlite" in repr(type(dbapi_connection)).lower():
        try:
            cur = dbapi_connection.cursor()
            cur.execute("PRAGMA foreign_keys=ON")
            cur.close()
        except Exception:
            pass


class Database:
    def __init__(self) -> None:
        self.engine: AsyncEngine | None = None
        self.factory: async_sessionmaker[AsyncSession] | None = None

    def init(self, url: str, echo: bool = False) -> None:
        kwargs: dict = {"echo": echo, "pool_pre_ping": True}
        if url.startswith("postgresql"):
            kwargs.update(pool_size=10, max_overflow=10, pool_recycle=1800)
        self.engine = create_async_engine(url, **kwargs)
        self.factory = async_sessionmaker(self.engine, expire_on_commit=False, class_=AsyncSession)

    def session(self) -> AsyncSession:
        if self.factory is None:
            raise RuntimeError("Database init() chaqirilmagan")
        return self.factory()

    async def dispose(self) -> None:
        if self.engine is not None:
            await self.engine.dispose()


db = Database()
