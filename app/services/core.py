"""User, conversation, task, usage and audit services (all user-isolated)."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.database.models import AuditLog, Memory, Message, Task, UsageLog, User, utcnow


async def get_or_create_user(session: AsyncSession, telegram_id: int, username=None,
                             first_name=None, settings: Settings | None = None) -> User:
    user = await session.scalar(select(User).where(User.telegram_id == telegram_id))
    if user is None:
        user = User(telegram_id=telegram_id, username=username, first_name=first_name,
                    language=settings.default_language if settings else "ps",
                    role="admin" if settings and settings.is_admin(telegram_id) else "user")
        session.add(user)
        await session.flush()
    else:
        user.username = username or user.username
        user.first_name = first_name or user.first_name
        user.last_seen_at = utcnow()
        if settings and settings.is_admin(telegram_id):
            user.role = "admin"
    await session.commit()
    await session.refresh(user)
    return user


async def add_message(session, user_id: int, role: str, content: str) -> Message:
    msg = Message(user_id=user_id, role=role, content=content[:20000])
    session.add(msg)
    await session.commit()
    return msg


async def recent_history(session, user_id: int, limit: int = 20) -> list[dict]:
    rows = (await session.scalars(
        select(Message).where(Message.user_id == user_id)
        .order_by(Message.id.desc()).limit(limit))).all()
    return [{"role": m.role, "content": m.content} for m in reversed(rows)]


async def clear_history(session, user_id: int) -> int:
    result = await session.execute(delete(Message).where(Message.user_id == user_id))
    await session.commit()
    return result.rowcount or 0


# ---- Tasks ----
async def create_task(session, user_id: int, title: str) -> Task:
    task = Task(user_id=user_id, title=title.strip()[:500])
    session.add(task)
    await session.commit()
    await session.refresh(task)
    return task


async def list_tasks(session, user_id: int, include_done: bool = True) -> list[Task]:
    q = select(Task).where(Task.user_id == user_id)
    if not include_done:
        q = q.where(Task.is_done.is_(False))
    return list((await session.scalars(q.order_by(Task.is_done, Task.id))).all())


async def complete_task(session, user_id: int, task_id: int) -> Task | None:
    task = await session.scalar(select(Task).where(Task.id == task_id, Task.user_id == user_id))
    if task is None:
        return None
    task.is_done = True
    task.completed_at = utcnow()
    await session.commit()
    return task


async def delete_task(session, user_id: int, task_id: int) -> bool:
    result = await session.execute(
        delete(Task).where(Task.id == task_id, Task.user_id == user_id))
    await session.commit()
    return bool(result.rowcount)


# ---- Usage / audit / admin ----
async def log_usage(session, user_id, kind, model=None, input_tokens=None, output_tokens=None):
    session.add(UsageLog(user_id=user_id, kind=kind, model=model,
                         input_tokens=input_tokens, output_tokens=output_tokens))
    await session.commit()


async def audit(session, telegram_id, action: str, detail: str | None = None):
    session.add(AuditLog(user_id=telegram_id, action=action, detail=(detail or "")[:1000]))
    await session.commit()


async def admin_stats(session) -> dict:
    return {
        "users": await session.scalar(select(func.count(User.id))) or 0,
        "messages": await session.scalar(select(func.count(Message.id))) or 0,
        "memories": await session.scalar(select(func.count(Memory.id))) or 0,
        "tasks": await session.scalar(select(func.count(Task.id))) or 0,
        "usage_events": await session.scalar(select(func.count(UsageLog.id))) or 0,
    }


async def list_users(session, limit: int = 50) -> list[User]:
    return list((await session.scalars(select(User).order_by(User.id).limit(limit))).all())


async def set_user_active(session, telegram_id: int, active: bool) -> bool:
    user = await session.scalar(select(User).where(User.telegram_id == telegram_id))
    if user is None:
        return False
    user.is_active = active
    await session.commit()
    return True


async def prune_old_data(session, retention_days: int) -> dict:
    """Delete messages/memories older than retention (0 = keep forever)."""
    if retention_days <= 0:
        return {"messages": 0, "memories": 0}
    cutoff = datetime.now(timezone.utc) - timedelta(days=retention_days)
    m = await session.execute(delete(Message).where(Message.created_at < cutoff))
    mem = await session.execute(delete(Memory).where(Memory.created_at < cutoff))
    await session.commit()
    return {"messages": m.rowcount or 0, "memories": mem.rowcount or 0}
