from app.memory import service as mem
from app.services import core as svc


async def test_memory_crud_and_isolation(session, user, other):
    m = await mem.save_memory(session, user.id, "User likes green tea")
    await mem.save_memory(session, other.id, "Other secret fact")
    assert [x.id for x in await mem.list_memories(session, user.id)] == [m.id]
    assert (await mem.search_memories(session, user.id, "tea"))[0].id == m.id
    assert await mem.search_memories(session, user.id, "secret") == []  # isolation
    assert await mem.get_memory(session, other.id, m.id) is None
    updated = await mem.update_memory(session, user.id, m.id, "User likes black tea")
    assert updated.content == "User likes black tea"
    assert await mem.delete_memory(session, other.id, m.id) is False
    assert await mem.delete_memory(session, user.id, m.id) is True


async def test_tasks_and_history(session, user, other):
    task = await svc.create_task(session, user.id, "Buy books")
    assert (await svc.list_tasks(session, other.id)) == []
    done = await svc.complete_task(session, user.id, task.id)
    assert done.is_done and done.completed_at is not None
    assert await svc.complete_task(session, other.id, task.id) is None
    assert await svc.delete_task(session, user.id, task.id) is True

    await svc.add_message(session, user.id, "user", "hello")
    await svc.add_message(session, user.id, "assistant", "hi")
    history = await svc.recent_history(session, user.id)
    assert [h["role"] for h in history] == ["user", "assistant"]
    assert await svc.clear_history(session, user.id) == 2
    assert await svc.recent_history(session, user.id) == []


async def test_admin_stats_and_suspend(session, user, other):
    stats = await svc.admin_stats(session)
    assert stats["users"] == 2
    assert await svc.set_user_active(session, other.telegram_id, False) is True
    users = await svc.list_users(session)
    assert [u.is_active for u in users if u.id == other.id] == [False]
    assert await svc.prune_old_data(session, 0) == {"messages": 0, "memories": 0}
