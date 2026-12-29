"""Async SQLAlchemy database engine and session management."""

from collections.abc import AsyncGenerator

from sqlalchemy import text
from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)

from app.config.settings import Settings, get_settings
from app.models.base import Base


class DatabaseManager:
    """Manages SQLAlchemy async engine lifecycle and session creation."""

    def __init__(self, settings: Settings | None = None) -> None:
        self.settings = settings or get_settings()
        self.engine: AsyncEngine = create_async_engine(
            self.settings.database_url,
            echo=self.settings.db_echo,
            future=True,
        )
        self.session_factory = async_sessionmaker(
            bind=self.engine,
            class_=AsyncSession,
            expire_on_commit=False,
        )

    async def init_schema(self) -> None:
        """Create tables if they do not exist (MVP/local dev bootstrap; Alembic manages prod)."""
        async with self.engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)

    async def check_health(self) -> dict[str, str | bool]:
        """Execute a lightweight connectivity check."""
        backend_name = self.engine.url.get_backend_name()
        try:
            async with self.engine.connect() as conn:
                await conn.execute(text("SELECT 1"))
            return {
                "connected": True,
                "backend": backend_name,
                "postgis_enabled": self.settings.enable_postgis,
            }
        except Exception as exc:  # pragma: no cover - defensive health guard
            return {
                "connected": False,
                "backend": backend_name,
                "postgis_enabled": self.settings.enable_postgis,
                "error": str(exc),
            }

    async def dispose(self) -> None:
        await self.engine.dispose()


_db_manager: DatabaseManager | None = None


def get_db_manager() -> DatabaseManager:
    """Return singleton DatabaseManager."""
    global _db_manager
    if _db_manager is None:
        _db_manager = DatabaseManager()
    return _db_manager


def reset_db_manager(manager: DatabaseManager | None = None) -> None:
    """Reset DatabaseManager (used in tests)."""
    global _db_manager
    _db_manager = manager


async def get_db_session() -> AsyncGenerator[AsyncSession, None]:
    """FastAPI dependency yielding an async database session."""
    manager = get_db_manager()
    async with manager.session_factory() as session:
        yield session
