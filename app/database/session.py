"""Async engine/session factory."""
from __future__ import annotations

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.core.config import Settings
from app.database.models import Base


def make_engine(settings: Settings):
    return create_async_engine(settings.database_url, pool_pre_ping=True)


def make_session_factory(engine) -> async_sessionmaker[AsyncSession]:
    return async_sessionmaker(engine, expire_on_commit=False)


# Columns added after a table first shipped. create_all creates new
# tables but never adds columns to existing ones, so quick-start mode
# adds these idempotently. Production should still run Alembic.
_ENSURE_COLUMNS = (
    ("audit_logs", "web_user_id", "INTEGER"),
    ("web_memories", "embedding", "TEXT"),
    ("api_keys", "scopes", "VARCHAR(200) DEFAULT ''"),
)


def _ensure_columns(sync_conn) -> None:
    from sqlalchemy import inspect, text
    inspector = inspect(sync_conn)
    tables = set(inspector.get_table_names())
    for table, column, ddl_type in _ENSURE_COLUMNS:
        if table not in tables:
            continue
        existing = {c["name"] for c in inspector.get_columns(table)}
        if column not in existing:
            sync_conn.execute(
                text(f'ALTER TABLE "{table}" ADD COLUMN "{column}" {ddl_type}'))


async def init_db(engine) -> None:
    """Quick-start table creation (SQLite). Production should run Alembic migrations."""
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
        await conn.run_sync(_ensure_columns)
