import pytest
import pytest_asyncio
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.core.config import Settings
from app.database.models import Base
from app.services import core as svc


@pytest.fixture
def settings():
    return Settings(telegram_bot_token="test-token", admin_ids=[111],
                    allowed_user_ids=[222], openai_api_key="test-key",
                    database_url="sqlite+aiosqlite:///:memory:")


@pytest_asyncio.fixture
async def session(settings):
    engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    factory = async_sessionmaker(engine, expire_on_commit=False)
    async with factory() as s:
        yield s
    await engine.dispose()


@pytest_asyncio.fixture
async def user(session, settings):
    return await svc.get_or_create_user(session, 111, "admin", "Admin", settings)


@pytest_asyncio.fixture
async def other(session, settings):
    return await svc.get_or_create_user(session, 222, "other", "Other", settings)
