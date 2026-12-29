"""Pytest fixtures for isolated PRALAYA-X backend testing."""

import os
from collections.abc import AsyncGenerator
from pathlib import Path

os.environ.setdefault("APP_ENV", "test")
os.environ.setdefault("ENABLE_LIVE_WEATHER", "false")
os.environ.setdefault("ENABLE_LIVE_OSM", "false")
os.environ.setdefault("ENABLE_LIVE_ROUTING", "false")
os.environ.setdefault("ENABLE_LIVE_HAZARD_FEEDS", "false")

import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient

from app.config.settings import Settings, get_settings
from app.database.session import DatabaseManager, reset_db_manager
from app.main import create_app


@pytest.fixture
def test_settings(tmp_path: Path) -> Settings:
    db_file = tmp_path / "test_pralaya.db"
    return Settings(
        _env_file=None,
        app_env="test",
        debug=False,
        log_level="WARNING",
        log_format="console",
        jwt_secret_key="test-only-secret-key-at-least-32-characters-long",
        database_url=f"sqlite+aiosqlite:///{db_file.as_posix()}",
        database_sync_url=f"sqlite:///{db_file.as_posix()}",
        enable_demo_users=True,
        rate_limit_requests_per_minute=1000,
        ai_provider="mock",
        voice_stt_provider="mock",
        voice_tts_provider="mock",
        voice_vad_provider="mock",
    )


@pytest_asyncio.fixture
async def client(test_settings: Settings) -> AsyncGenerator[AsyncClient, None]:
    manager = DatabaseManager(test_settings)
    reset_db_manager(manager)
    await manager.init_schema()

    app = create_app(test_settings)
    app.dependency_overrides[get_settings] = lambda: test_settings
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://testserver") as async_client:
        yield async_client

    await manager.dispose()
    reset_db_manager(None)


async def login_as(client: AsyncClient, username: str, password: str) -> str:
    response = await client.post(
        "/api/v1/auth/login",
        json={"username": username, "password": password},
    )
    assert response.status_code == 200, response.text
    return response.json()["access_token"]
