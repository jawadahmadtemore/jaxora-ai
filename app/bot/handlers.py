"""Telegram handlers (aiogram 3). All AI access is allowlist-gated."""
from __future__ import annotations

import base64
import logging

from aiogram import Bot, F, Router
from aiogram.filters import Command, CommandStart
from aiogram.types import (CallbackQuery, InlineKeyboardButton,
                           InlineKeyboardMarkup, Message)

from app import __version__
from app.agents.registry import AGENTS
from app.ai.client import AIClient
from app.core.config import Settings
from app.core.i18n import LANGUAGES, t
from app.memory import service as memory_service
from app.plugins.registry import plugin_statuses, web_search
from app.security.auth import RateLimiter, authorization_state
from app.services import core as svc
from app.utils.text import chunk_text, extract_document_text

logger = logging.getLogger("jaxora.bot")


def language_keyboard() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[[
        InlineKeyboardButton(text="پښتو", callback_data="lang:ps"),
        InlineKeyboardButton(text="دری", callback_data="lang:fa"),
        InlineKeyboardButton(text="English", callback_data="lang:en"),
    ]])


def confirm_keyboard(lang: str, action: str) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[[
        InlineKeyboardButton(text=t(lang, "yes"), callback_data=f"confirm:{action}"),
        InlineKeyboardButton(text=t(lang, "no"), callback_data="confirm:cancel"),
    ]])


def _button(lang: str, key: str, callback_data: str) -> InlineKeyboardButton:
    return InlineKeyboardButton(text=t(lang, key), callback_data=callback_data)


def main_menu_keyboard(lang: str, is_admin: bool = False) -> InlineKeyboardMarkup:
    rows = [
        [_button(lang, "btn_chat", "menu:chat"),
         _button(lang, "btn_agents", "menu:agents")],
        [_button(lang, "btn_memory", "menu:memory"),
         _button(lang, "btn_tasks", "menu:tasks")],
        [_button(lang, "btn_search", "menu:search"),
         _button(lang, "btn_status", "menu:status")],
        [_button(lang, "btn_settings", "menu:settings"),
         _button(lang, "btn_help", "menu:help")],
    ]
    if is_admin:
        rows.append([_button(lang, "btn_admin", "menu:admin")])
    return InlineKeyboardMarkup(inline_keyboard=rows)


def home_keyboard(lang: str) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[[
        _button(lang, "btn_home", "menu:home"),
    ]])


def settings_keyboard(lang: str) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[
        language_keyboard().inline_keyboard[0],
        [_button(lang, "btn_home", "menu:home")],
    ])


def admin_keyboard(lang: str) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[
        [_button(lang, "admin_stats", "admin:stats"),
         _button(lang, "admin_users", "admin:users")],
        [_button(lang, "admin_plugins", "admin:plugins"),
         _button(lang, "admin_system", "admin:system")],
        [_button(lang, "btn_home", "menu:home")],
    ])


def admin_back_keyboard(lang: str) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[[
        _button(lang, "btn_back", "menu:admin"),
        _button(lang, "btn_home", "menu:home"),
    ]])


class Context:
    """Shared dependencies injected into handlers via dispatcher workflow data."""

    def __init__(self, settings: Settings, session_factory, ai: AIClient):
        self.settings = settings
        self.session_factory = session_factory
        self.ai = ai
        self.limiter = RateLimiter(settings.rate_limit_per_minute, settings)


async def _gate_user(tg, ctx: Context, reply_to: Message):
    """Return (user, lang) or None after replying with the reason."""
    state = authorization_state(ctx.settings, tg.id)
    lang = ctx.settings.default_language
    if state == "setup_needed":
        await reply_to.answer(t(lang, "setup_needed", id=tg.id))
        return None
    if state == "denied":
        await reply_to.answer(t(lang, "not_authorized", id=tg.id))
        return None
    async with ctx.session_factory() as session:
        user = await svc.get_or_create_user(session, tg.id, tg.username,
                                            tg.first_name, ctx.settings)
    if not user.is_active:
        await reply_to.answer(t(user.language, "suspended"))
        return None
    return user, user.language


async def _gate(message: Message, ctx: Context):
    return await _gate_user(message.from_user, ctx, message)


def _is_admin(ctx: Context, user) -> bool:
    return ctx.settings.is_admin(user.telegram_id)


def _status_text(ctx: Context, lang: str) -> str:
    plugins = {p["name"]: p["status"] for p in plugin_statuses(ctx.settings)}
    return t(
        lang, "status", version=__version__, provider=ctx.settings.ai_provider,
        model=ctx.settings.effective_model,
        ai=t(lang, "yes" if ctx.ai.configured else "no"),
        search=plugins.get("web_search", "not_configured"),
        db=ctx.settings.database_url.split("://")[0])


def _agents_text(lang: str) -> str:
    lines = [t(lang, "agents_title")]
    for agent in AGENTS.values():
        name = {"ps": agent.name_ps, "fa": agent.name_fa}.get(lang, agent.name_en)
        desc = {"ps": agent.description_ps,
                "fa": agent.description_fa}.get(lang, agent.description_en)
        lines.append(f"• {name} ({agent.key}) — {desc}")
    return "\n".join(lines)


async def _memory_text(ctx: Context, user, lang: str) -> str:
    async with ctx.session_factory() as session:
        mems = await memory_service.list_memories(session, user.id)
    if not mems:
        return t(lang, "memory_empty")
    items = "\n".join(f"#{m.id} {m.content}" for m in mems)
    return t(lang, "memory_list", items=items)


async def _tasks_text(ctx: Context, user, lang: str) -> str:
    async with ctx.session_factory() as session:
        tasks = await svc.list_tasks(session, user.id)
    if not tasks:
        return t(lang, "tasks_empty")
    items = "\n".join(
        f"{'✅' if x.is_done else '⬜'} #{x.id} {x.title}" for x in tasks)
    return t(lang, "tasks_list", items=items)


async def _admin_stats_text(ctx: Context, lang: str) -> str:
    async with ctx.session_factory() as session:
        stats = await svc.admin_stats(session)
    labels = {
        "en": {"users": "Users", "messages": "Messages", "memories": "Memories",
               "tasks": "Tasks", "usage_events": "Usage events"},
        "ps": {"users": "کاروونکي", "messages": "پیغامونه", "memories": "حافظې",
               "tasks": "دندې", "usage_events": "د کارونې پېښې"},
        "fa": {"users": "کاربران", "messages": "پیام‌ها", "memories": "حافظه‌ها",
               "tasks": "کارها", "usage_events": "رویدادهای استفاده"},
    }.get(lang, {})
    lines = [t(lang, "admin_stats")]
    lines.extend(f"• {labels.get(k, k)}: {v}" for k, v in stats.items())
    return "\n".join(lines)


def _admin_plugins_text(ctx: Context, lang: str) -> str:
    lines = [t(lang, "admin_plugins")]
    lines.extend(f"• {p['name']}: {p['status']}"
                 for p in plugin_statuses(ctx.settings))
    return "\n".join(lines)


async def _admin_users_view(ctx: Context, lang: str,
                            current_admin_id: int | None = None):
    async with ctx.session_factory() as session:
        users = await svc.list_users(session)
    if not users:
        return t(lang, "admin_no_users"), admin_back_keyboard(lang)
    lines = [t(lang, "admin_users")]
    rows = []
    for u in users[:20]:
        state = "active" if u.is_active else "suspended"
        lines.append(f"• {u.telegram_id} @{u.username or '-'} — {u.role} — {state}")
        if u.telegram_id == current_admin_id:
            continue
        key = "btn_suspend" if u.is_active else "btn_activate"
        action = "0" if u.is_active else "1"
        rows.append([InlineKeyboardButton(
            text=t(lang, key, id=u.telegram_id),
            callback_data=f"admin:toggle:{u.telegram_id}:{action}")])
    rows.append(admin_back_keyboard(lang).inline_keyboard[0])
    return "\n".join(lines), InlineKeyboardMarkup(inline_keyboard=rows)


async def _show(callback: CallbackQuery, text: str, keyboard=None):
    """Edit the menu message in place; fall back to new message(s)."""
    if len(text) <= 4000:
        try:
            await callback.message.edit_text(text, reply_markup=keyboard)
            return
        except Exception:
            pass
    chunks = chunk_text(text)
    for index, chunk in enumerate(chunks):
        await callback.message.answer(
            chunk, reply_markup=keyboard if index == len(chunks) - 1 else None)


async def _reply(message: Message, text: str):
    for chunk in chunk_text(text):
        await message.answer(chunk)


async def _ai_turn(message: Message, ctx: Context, user, lang: str, text: str,
                   kind: str = "chat", image_data_url: str | None = None):
    if not await ctx.limiter.allow_async(user.telegram_id):
        await message.answer(t(lang, "rate_limited"))
        return
    if len(text) > ctx.settings.max_input_chars:
        await message.answer(t(lang, "too_long", max=ctx.settings.max_input_chars))
        return
    if not ctx.ai.configured:
        await message.answer(t(lang, "ai_not_configured"))
        return
    async with ctx.session_factory() as session:
        history = await svc.recent_history(session, user.id, ctx.settings.ai_history_limit)
        memories = [m.content for m in await memory_service.list_memories(session, user.id, 20)]
        try:
            result = await ctx.ai.chat(session=session, user_id=user.id, language=lang,
                                       history=history, user_text=text, memories=memories,
                                       image_data_url=image_data_url)
        except Exception as exc:
            logger.exception("AI turn failed")
            await svc.audit(session, user.telegram_id, "ai_error", str(exc)[:300])
            await message.answer(t(lang, "error", detail=type(exc).__name__))
            return
        await svc.add_message(session, user.id, "user", text)
        await svc.add_message(session, user.id, "assistant", result["text"])
        await svc.log_usage(session, user.id, kind, ctx.settings.effective_model,
                            result.get("input_tokens"), result.get("output_tokens"))
    await _reply(message, result["text"])


def build_router() -> Router:
    router = Router(name="jaxora")

    @router.message(CommandStart())
    async def start(message: Message, ctx: Context):
        gated = await _gate(message, ctx)
        if not gated:
            return
        user, lang = gated
        await message.answer(
            t(lang, "welcome") + "\n\n" + t(lang, "menu_title"),
            reply_markup=main_menu_keyboard(lang, _is_admin(ctx, user)))

    @router.message(Command("menu"))
    async def menu_cmd(message: Message, ctx: Context):
        gated = await _gate(message, ctx)
        if gated:
            user, lang = gated
            await message.answer(
                t(lang, "menu_title"),
                reply_markup=main_menu_keyboard(lang, _is_admin(ctx, user)))

    @router.message(Command("help"))
    async def help_cmd(message: Message, ctx: Context):
        gated = await _gate(message, ctx)
        if gated:
            user, lang = gated
            await message.answer(
                t(lang, "help"),
                reply_markup=main_menu_keyboard(lang, _is_admin(ctx, user)))

    @router.message(Command("agents"))
    async def agents_cmd(message: Message, ctx: Context):
        gated = await _gate(message, ctx)
        if gated:
            _, lang = gated
            await message.answer(_agents_text(lang), reply_markup=home_keyboard(lang))

    @router.message(Command("status"))
    async def status_cmd(message: Message, ctx: Context):
        gated = await _gate(message, ctx)
        if gated:
            _, lang = gated
            await message.answer(_status_text(ctx, lang),
                                 reply_markup=home_keyboard(lang))

    @router.message(Command("settings"))
    async def settings_cmd(message: Message, ctx: Context):
        gated = await _gate(message, ctx)
        if gated:
            user, lang = gated
            await message.answer(
                t(lang, "settings", language=LANGUAGES.get(lang, lang))
                + "\n\n" + t(lang, "choose_language"),
                reply_markup=settings_keyboard(lang))

    @router.callback_query(F.data.startswith("lang:"))
    async def set_language(callback: CallbackQuery, ctx: Context):
        lang = callback.data.split(":", 1)[1]
        if lang not in LANGUAGES:
            await callback.answer()
            return
        gated = await _gate_user(callback.from_user, ctx, callback.message)
        if not gated:
            await callback.answer()
            return
        user, _ = gated
        async with ctx.session_factory() as session:
            db_user = await svc.get_or_create_user(
                session, callback.from_user.id, callback.from_user.username,
                callback.from_user.first_name, ctx.settings)
            db_user.language = lang
            await session.commit()
        await _show(
            callback,
            t(lang, "language_set") + "\n\n" + t(lang, "menu_title"),
            main_menu_keyboard(lang, _is_admin(ctx, user)))
        await callback.answer()

    @router.callback_query(F.data.startswith("menu:"))
    async def menu_callback(callback: CallbackQuery, ctx: Context):
        gated = await _gate_user(callback.from_user, ctx, callback.message)
        if not gated:
            await callback.answer()
            return
        user, lang = gated
        action = callback.data.split(":", 1)[1]
        if action == "home":
            await _show(callback, t(lang, "menu_title"),
                        main_menu_keyboard(lang, _is_admin(ctx, user)))
        elif action == "chat":
            await _show(callback, t(lang, "chat_prompt"), home_keyboard(lang))
        elif action == "agents":
            await _show(callback, _agents_text(lang), home_keyboard(lang))
        elif action == "memory":
            await _show(callback, await _memory_text(ctx, user, lang),
                        home_keyboard(lang))
        elif action == "tasks":
            await _show(callback, await _tasks_text(ctx, user, lang),
                        home_keyboard(lang))
        elif action == "search":
            text = (t(lang, "search_prompt") if ctx.settings.tavily_api_key
                    else t(lang, "search_not_configured"))
            await _show(callback, text, home_keyboard(lang))
        elif action == "status":
            await _show(callback, _status_text(ctx, lang), home_keyboard(lang))
        elif action == "settings":
            await _show(
                callback,
                t(lang, "settings", language=LANGUAGES.get(lang, lang))
                + "\n\n" + t(lang, "choose_language"),
                settings_keyboard(lang))
        elif action == "help":
            await _show(callback, t(lang, "help"),
                        main_menu_keyboard(lang, _is_admin(ctx, user)))
        elif action == "admin":
            if not _is_admin(ctx, user):
                await callback.answer(t(lang, "admin_only"), show_alert=True)
                return
            await _show(callback, t(lang, "admin_title"), admin_keyboard(lang))
        await callback.answer()

    @router.callback_query(F.data.startswith("admin:"))
    async def admin_callback(callback: CallbackQuery, ctx: Context):
        gated = await _gate_user(callback.from_user, ctx, callback.message)
        if not gated:
            await callback.answer()
            return
        user, lang = gated
        if not _is_admin(ctx, user):
            await callback.answer(t(lang, "admin_only"), show_alert=True)
            return
        action = callback.data.split(":", 1)[1]
        if action == "stats":
            await _show(callback, await _admin_stats_text(ctx, lang),
                        admin_back_keyboard(lang))
        elif action == "users":
            text, keyboard = await _admin_users_view(ctx, lang, user.telegram_id)
            await _show(callback, text, keyboard)
        elif action == "plugins":
            await _show(callback, _admin_plugins_text(ctx, lang),
                        admin_back_keyboard(lang))
        elif action == "system":
            await _show(callback, _status_text(ctx, lang),
                        admin_back_keyboard(lang))
        elif action.startswith("toggle:"):
            _, raw_id, raw_active = action.split(":", 2)
            target_id = int(raw_id)
            if target_id == user.telegram_id and raw_active == "0":
                await callback.answer(
                    t(lang, "admin_cannot_suspend_self"), show_alert=True)
                return
            async with ctx.session_factory() as session:
                ok = await svc.set_user_active(
                    session, target_id, raw_active == "1")
                await svc.audit(
                    session, user.telegram_id,
                    "admin_activate" if raw_active == "1" else "admin_suspend",
                    str(target_id))
            text, keyboard = await _admin_users_view(ctx, lang, user.telegram_id)
            await _show(callback, text, keyboard)
            await callback.answer(
                t(lang, "admin_user_updated") if ok else "⚠️ user not found")
            return
        await callback.answer()

    @router.message(Command("ask"))
    async def ask_cmd(message: Message, ctx: Context):
        gated = await _gate(message, ctx)
        if not gated:
            return
        user, lang = gated
        text = (message.text or "").partition(" ")[2].strip()
        if not text:
            await message.answer(t(lang, "usage", usage="/ask <question>"))
            return
        await _ai_turn(message, ctx, user, lang, text)

    @router.message(Command("search"))
    async def search_cmd(message: Message, ctx: Context):
        gated = await _gate(message, ctx)
        if not gated:
            return
        user, lang = gated
        query = (message.text or "").partition(" ")[2].strip()
        if not query:
            await message.answer(t(lang, "usage", usage="/search <query>"))
            return
        if not ctx.settings.tavily_api_key:
            await message.answer(t(lang, "search_not_configured"))
            return
        try:
            results = await web_search(ctx.settings, query)
        except Exception as exc:
            await message.answer(t(lang, "error", detail=type(exc).__name__))
            return
        async with ctx.session_factory() as session:
            await svc.log_usage(session, user.id, "search")
        lines = [f"🔎 {query}"]
        for r in results:
            lines.append(f"\n• {r['title']}\n{r['snippet']}" + (f"\n{r['url']}" if r["url"] else ""))
        await _reply(message, "\n".join(lines))

    @router.message(Command("memory"))
    async def memory_cmd(message: Message, ctx: Context):
        gated = await _gate(message, ctx)
        if not gated:
            return
        user, lang = gated
        parts = (message.text or "").split(maxsplit=2)
        action = parts[1].lower() if len(parts) > 1 else "list"
        arg = parts[2].strip() if len(parts) > 2 else ""
        async with ctx.session_factory() as session:
            if action == "add" and arg:
                mem = await memory_service.save_memory(session, user.id, arg)
                await svc.audit(session, user.telegram_id, "memory_add", str(mem.id))
                await message.answer(t(lang, "memory_added", id=mem.id))
            elif action == "delete" and arg.isdigit():
                mem = await memory_service.get_memory(session, user.id, int(arg))
                if mem is None:
                    await message.answer(t(lang, "memory_not_found"))
                else:
                    await message.answer(t(lang, "memory_delete_confirm", id=mem.id),
                                         reply_markup=confirm_keyboard(lang, f"memdel:{mem.id}"))
            elif action == "search" and arg:
                mems = await memory_service.search_memories(session, user.id, arg)
                items = "\n".join(f"#{m.id} {m.content}" for m in mems) or "—"
                await _reply(message, t(lang, "memory_list", items=items))
            else:
                await message.answer(await _memory_text(ctx, user, lang),
                                     reply_markup=home_keyboard(lang))

    @router.message(Command("tasks"))
    async def tasks_cmd(message: Message, ctx: Context):
        gated = await _gate(message, ctx)
        if not gated:
            return
        user, lang = gated
        parts = (message.text or "").split(maxsplit=2)
        action = parts[1].lower() if len(parts) > 1 else "list"
        arg = parts[2].strip() if len(parts) > 2 else ""
        async with ctx.session_factory() as session:
            if action == "add" and arg:
                task = await svc.create_task(session, user.id, arg)
                await message.answer(t(lang, "task_added", id=task.id, title=task.title))
            elif action == "done" and arg.isdigit():
                task = await svc.complete_task(session, user.id, int(arg))
                await message.answer(t(lang, "task_done", id=task.id) if task
                                     else t(lang, "task_not_found"))
            elif action == "delete" and arg.isdigit():
                ok = await svc.delete_task(session, user.id, int(arg))
                await message.answer(t(lang, "task_deleted", id=arg) if ok
                                     else t(lang, "task_not_found"))
            else:
                await message.answer(await _tasks_text(ctx, user, lang),
                                     reply_markup=home_keyboard(lang))

    @router.message(Command("reset"))
    async def reset_cmd(message: Message, ctx: Context):
        gated = await _gate(message, ctx)
        if gated:
            await message.answer(t(gated[1], "reset_confirm"),
                                 reply_markup=confirm_keyboard(gated[1], "reset"))

    @router.callback_query(F.data.startswith("confirm:"))
    async def confirm(callback: CallbackQuery, ctx: Context):
        gated = await _gate_user(callback.from_user, ctx, callback.message)
        if not gated:
            await callback.answer()
            return
        user, lang = gated
        action = callback.data.split(":", 1)[1]
        async with ctx.session_factory() as session:
            if action == "cancel":
                await _show(callback, t(lang, "cancelled"), home_keyboard(lang))
            elif action == "reset":
                await svc.clear_history(session, user.id)
                await svc.audit(session, user.telegram_id, "reset")
                await _show(callback, t(lang, "reset_done"), home_keyboard(lang))
            elif action.startswith("memdel:"):
                mid = int(action.split(":", 1)[1])
                ok = await memory_service.delete_memory(session, user.id, mid)
                await svc.audit(session, user.telegram_id, "memory_delete", str(mid))
                await _show(
                    callback,
                    t(lang, "memory_deleted", id=mid) if ok
                    else t(lang, "memory_not_found"),
                    home_keyboard(lang))
        await callback.answer()

    @router.message(Command("admin"))
    async def admin_cmd(message: Message, ctx: Context):
        gated = await _gate(message, ctx)
        if not gated:
            return
        user, lang = gated
        if not _is_admin(ctx, user):
            await message.answer(t(lang, "admin_only"))
            return
        parts = (message.text or "").split()
        if len(parts) >= 3 and parts[1] in ("suspend", "activate") \
                and parts[2].lstrip("-").isdigit():
            target_id = int(parts[2])
            if target_id == user.telegram_id and parts[1] == "suspend":
                await message.answer(t(lang, "admin_cannot_suspend_self"),
                                     reply_markup=admin_keyboard(lang))
                return
            async with ctx.session_factory() as session:
                ok = await svc.set_user_active(
                    session, target_id, parts[1] == "activate")
                await svc.audit(session, user.telegram_id,
                                f"admin_{parts[1]}", parts[2])
            await message.answer(
                t(lang, "admin_user_updated") if ok else "⚠️ user not found",
                reply_markup=admin_keyboard(lang))
        elif len(parts) >= 2 and parts[1] == "users":
            text, keyboard = await _admin_users_view(ctx, lang, user.telegram_id)
            await message.answer(text, reply_markup=keyboard)
        elif len(parts) >= 2 and parts[1] == "plugins":
            await message.answer(_admin_plugins_text(ctx, lang),
                                 reply_markup=admin_back_keyboard(lang))
        elif len(parts) >= 2 and parts[1] == "stats":
            await message.answer(await _admin_stats_text(ctx, lang),
                                 reply_markup=admin_back_keyboard(lang))
        else:
            await message.answer(t(lang, "admin_title"),
                                 reply_markup=admin_keyboard(lang))

    @router.message(F.voice)
    async def voice_msg(message: Message, ctx: Context, bot: Bot):
        gated = await _gate(message, ctx)
        if not gated:
            return
        user, lang = gated
        if (message.voice.file_size or 0) > ctx.settings.max_voice_bytes:
            await message.answer(t(lang, "voice_too_big"))
            return
        if not ctx.ai.transcription_configured:
            await message.answer(t(lang, "voice_not_configured"))
            return
        try:
            file = await bot.get_file(message.voice.file_id)
            buf = await bot.download_file(file.file_path)
            text = await ctx.ai.transcribe(buf.read(), "voice.ogg")
        except Exception as exc:
            logger.exception("voice failed")
            await message.answer(t(lang, "error", detail=type(exc).__name__))
            return
        if not text:
            await message.answer(t(lang, "error", detail="empty transcription"))
            return
        await message.answer(t(lang, "transcribed", text=text))
        await _ai_turn(message, ctx, user, lang, text, kind="voice")

    @router.message(F.document)
    async def document_msg(message: Message, ctx: Context, bot: Bot):
        gated = await _gate(message, ctx)
        if not gated:
            return
        user, lang = gated
        doc = message.document
        if (doc.file_size or 0) > ctx.settings.max_document_bytes:
            await message.answer(t(lang, "doc_too_big",
                                   max=ctx.settings.max_document_bytes // (1024 * 1024)))
            return
        try:
            file = await bot.get_file(doc.file_id)
            buf = await bot.download_file(file.file_path)
            extracted = extract_document_text(doc.file_name or "", buf.read())
        except ValueError:
            await message.answer(t(lang, "doc_unsupported"))
            return
        except Exception as exc:
            logger.exception("document failed")
            await message.answer(t(lang, "error", detail=type(exc).__name__))
            return
        caption = (message.caption or "Summarize and explain this document.").strip()
        prompt = f"{caption}\n\n--- Document: {doc.file_name} ---\n{extracted[:6000]}"
        await _ai_turn(message, ctx, user, lang, prompt[:ctx.settings.max_input_chars],
                       kind="document")

    @router.message(F.photo)
    async def photo_msg(message: Message, ctx: Context, bot: Bot):
        gated = await _gate(message, ctx)
        if not gated:
            return
        user, lang = gated
        try:
            photo = message.photo[-1]
            file = await bot.get_file(photo.file_id)
            buf = await bot.download_file(file.file_path)
            data_url = "data:image/jpeg;base64," + base64.b64encode(buf.read()).decode()
        except Exception as exc:
            await message.answer(t(lang, "error", detail=type(exc).__name__))
            return
        caption = (message.caption or "Describe and explain this image.").strip()
        await _ai_turn(message, ctx, user, lang, caption, kind="image",
                       image_data_url=data_url)

    @router.message(F.text)
    async def chat_msg(message: Message, ctx: Context):
        gated = await _gate(message, ctx)
        if gated:
            user, lang = gated
            await _ai_turn(message, ctx, user, lang, message.text)

    return router
