"""Long-term memory CRUD + keyword search, strictly per-user."""
from __future__ import annotations

from sqlalchemy import delete, or_, select

from app.database.models import Memory


async def save_memory(session, user_id: int, content: str) -> Memory:
    mem = Memory(user_id=user_id, content=content.strip()[:4000])
    session.add(mem)
    await session.commit()
    await session.refresh(mem)
    return mem


async def list_memories(session, user_id: int, limit: int = 50) -> list[Memory]:
    return list((await session.scalars(
        select(Memory).where(Memory.user_id == user_id)
        .order_by(Memory.id.desc()).limit(limit))).all())


async def search_memories(session, user_id: int, query: str, limit: int = 20) -> list[Memory]:
    words = [w for w in query.split() if len(w) > 2][:8]
    if not words:
        return await list_memories(session, user_id, limit)
    cond = or_(*[Memory.content.ilike(f"%{w}%") for w in words])
    return list((await session.scalars(
        select(Memory).where(Memory.user_id == user_id, cond)
        .order_by(Memory.id.desc()).limit(limit))).all())


async def get_memory(session, user_id: int, memory_id: int) -> Memory | None:
    return await session.scalar(
        select(Memory).where(Memory.id == memory_id, Memory.user_id == user_id))


async def update_memory(session, user_id: int, memory_id: int, content: str) -> Memory | None:
    mem = await get_memory(session, user_id, memory_id)
    if mem is None:
        return None
    mem.content = content.strip()[:4000]
    await session.commit()
    return mem


async def delete_memory(session, user_id: int, memory_id: int) -> bool:
    result = await session.execute(
        delete(Memory).where(Memory.id == memory_id, Memory.user_id == user_id))
    await session.commit()
    return bool(result.rowcount)
