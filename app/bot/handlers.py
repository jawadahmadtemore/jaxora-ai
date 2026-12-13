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


class Context:
    """Shared dependencies injected into handlers via dispatcher workflow data."""

    def __init__(self, settings: Settings, session_factory, ai: AIClient):
        self.settings = settings
        self.session_factory = session_factory
        self.ai = ai
        self.limiter = RateLimiter(settings.rate_limit_per_minute, settings)


async def _gate(message: Message, ctx: Context):
    """Return (user, lang) or None after replying with the reason."""
    tg = message.from_user
    state = authorization_state(ctx.settings, tg.id)
    lang = ctx.settings.default_language
    if state == "setup_needed":
        await message.answer(t(lang, "setup_needed", id=tg.id))
        return None
    if state == "denied":
        await message.answer(t(lang, "not_authorized", id=tg.id))
        return None
    async with ctx.session_factory() as session:
        user = await svc.get_or_create_user(session, tg.id, tg.username,
                                            tg.first_name, ctx.settings)
    if not user.is_active:
        await message.answer(t(user.language, "suspended"))
        return None
    return user, user.language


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
        await svc.log_usage(session, user.id, kind, ctx.settings.openai_model,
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
        await message.answer(t(lang, "welcome"), reply_markup=language_keyboard())

    @router.message(Command("help"))
    async def help_cmd(message: Message, ctx: Context):
        gated = await _gate(message, ctx)
        if gated:
            await message.answer(t(gated[1], "help"))

    @router.message(Command("agents"))
    async def agents_cmd(message: Message, ctx: Context):
        gated = await _gate(message, ctx)
        if not gated:
            return
        _, lang = gated
        lines = [t(lang, "agents_title")]
        for agent in AGENTS.values():
            name = {"ps": agent.name_ps, "fa": agent.name_fa}.get(lang, agent.name_en)
            desc = {"ps": agent.description_ps,
                    "fa": agent.description_fa}.get(lang, agent.description_en)
            lines.append(f"• {name} ({agent.key}) — {desc}")
        await _reply(message, "\n".join(lines))

    @router.message(Command("status"))
    async def status_cmd(message: Message, ctx: Context):
        gated = await _gate(message, ctx)
        if not gated:
            return
        _, lang = gated
        plugins = {p["name"]: p["status"] for p in plugin_statuses(ctx.settings)}
        await message.answer(t(
            lang, "status", version=__version__, model=ctx.settings.openai_model,
            ai=t(lang, "yes" if ctx.ai.configured else "no"),
            search=plugins.get("web_search", "not_configured"),
            db=ctx.settings.database_url.split("://")[0]))

    @router.message(Command("settings"))
    async def settings_cmd(message: Message, ctx: Context):
        gated = await _gate(message, ctx)
        if gated:
            user, lang = gated
            await message.answer(
                t(lang, "settings", language=LANGUAGES.get(lang, lang))
                + "\n\n" + t(lang, "choose_language"),
                reply_markup=language_keyboard())

    @router.callback_query(F.data.startswith("lang:"))
    async def set_language(callback: CallbackQuery, ctx: Context):
        lang = callback.data.split(":", 1)[1]
        if lang not in LANGUAGES:
            await callback.answer()
            return
        async with ctx.session_factory() as session:
            user = await svc.get_or_create_user(
                session, callback.from_user.id, callback.from_user.username,
                callback.from_user.first_name, ctx.settings)
            user.language = lang
            await session.commit()
        await callback.message.answer(t(lang, "language_set"))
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
                mems = await memory_service.list_memories(session, user.id)
                if not mems:
                    await message.answer(t(lang, "memory_empty"))
                else:
                    items = "\n".join(f"#{m.id} {m.content}" for m in mems)
                    await _reply(message, t(lang, "memory_list", items=items))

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
                tasks = await svc.list_tasks(session, user.id)
                if not tasks:
                    await message.answer(t(lang, "tasks_empty"))
                else:
                    items = "\n".join(
                        f"{'✅' if x.is_done else '⬜'} #{x.id} {x.title}" for x in tasks)
                    await _reply(message, t(lang, "tasks_list", items=items))

    @router.message(Command("reset"))
    async def reset_cmd(message: Message, ctx: Context):
        gated = await _gate(message, ctx)
        if gated:
            await message.answer(t(gated[1], "reset_confirm"),
                                 reply_markup=confirm_keyboard(gated[1], "reset"))

    @router.callback_query(F.data.startswith("confirm:"))
    async def confirm(callback: CallbackQuery, ctx: Context):
        action = callback.data.split(":", 1)[1]
        async with ctx.session_factory() as session:
            user = await svc.get_or_create_user(
                session, callback.from_user.id, callback.from_user.username,
                callback.from_user.first_name, ctx.settings)
            lang = user.language
            if action == "cancel":
                await callback.message.answer(t(lang, "cancelled"))
            elif action == "reset":
                await svc.clear_history(session, user.id)
                await svc.audit(session, user.telegram_id, "reset")
                await callback.message.answer(t(lang, "reset_done"))
            elif action.startswith("memdel:"):
                mid = int(action.split(":", 1)[1])
                ok = await memory_service.delete_memory(session, user.id, mid)
                await svc.audit(session, user.telegram_id, "memory_delete", str(mid))
                await callback.message.answer(
                    t(lang, "memory_deleted", id=mid) if ok else t(lang, "memory_not_found"))
        await callback.answer()

    @router.message(Command("admin"))
    async def admin_cmd(message: Message, ctx: Context):
        gated = await _gate(message, ctx)
        if not gated:
            return
        user, lang = gated
        if not ctx.settings.is_admin(user.telegram_id):
            await message.answer(t(lang, "admin_only"))
            return
        parts = (message.text or "").split()
        async with ctx.session_factory() as session:
            if len(parts) >= 3 and parts[1] in ("suspend", "activate") and parts[2].lstrip("-").isdigit():
                ok = await svc.set_user_active(session, int(parts[2]), parts[1] == "activate")
                await svc.audit(session, user.telegram_id, f"admin_{parts[1]}", parts[2])
                await message.answer("✅" if ok else "⚠️ user not found")
            elif len(parts) >= 2 and parts[1] == "users":
                users = await svc.list_users(session)
                await _reply(message, "\n".join(
                    f"{u.telegram_id} @{u.username or '-'} {u.role} "
                    f"{'active' if u.is_active else 'suspended'}" for u in users) or "—")
            elif len(parts) >= 2 and parts[1] == "plugins":
                await _reply(message, "\n".join(
                    f"{p['name']}: {p['status']}" for p in plugin_statuses(ctx.settings)))
            else:
                stats = await svc.admin_stats(session)
                await message.answer(
                    "🛠 Admin\n" + "\n".join(f"{k}: {v}" for k, v in stats.items())
                    + "\n\n/admin users\n/admin suspend <telegram_id>"
                      "\n/admin activate <telegram_id>\n/admin plugins")

    @router.message(F.voice)
    async def voice_msg(message: Message, ctx: Context, bot: Bot):
        gated = await _gate(message, ctx)
        if not gated:
            return
        user, lang = gated
        if (message.voice.file_size or 0) > ctx.settings.max_voice_bytes:
            await message.answer(t(lang, "voice_too_big"))
            return
        if not ctx.ai.configured:
            await message.answer(t(lang, "ai_not_configured"))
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
