"""JAXORA AI entry point.

  python main.py             # Telegram bot polling + FastAPI health API together
  python main.py --bot-only  # Telegram bot only
  python main.py --api-only  # FastAPI only (health/status; V2 panels mount here)
"""
from __future__ import annotations

import argparse
import asyncio
import logging
import sys

from app.ai.client import AIClient
from app.core.config import get_settings
from app.database.session import init_db, make_engine, make_session_factory


async def run_api(settings):
    import uvicorn
    from app.api.main import create_app
    config = uvicorn.Config(create_app(settings), host=settings.api_host,
                            port=settings.api_port, log_level="info")
    await uvicorn.Server(config).serve()


async def run_bot(settings, session_factory):
    from aiogram import Bot, Dispatcher
    from app.bot.handlers import Context, build_router
    if not settings.telegram_bot_token:
        raise SystemExit("TELEGRAM_BOT_TOKEN is missing. Copy .env.example to .env and fill it in.")
    bot = Bot(token=settings.telegram_bot_token)
    dispatcher = Dispatcher()
    dispatcher["ctx"] = Context(settings, session_factory, AIClient(settings))
    dispatcher.include_router(build_router())
    await bot.delete_webhook(drop_pending_updates=True)
    await dispatcher.start_polling(bot)


async def main_async(args) -> None:
    settings = get_settings()
    from app.core.observability import configure_logging
    configure_logging(settings)  # text or JSON (LOG_FORMAT), Sentry if set
    engine = make_engine(settings)
    await init_db(engine)  # quick-start tables; production: alembic upgrade head
    session_factory = make_session_factory(engine)
    if args.api_only:
        await run_api(settings)
    elif args.bot_only:
        await run_bot(settings, session_factory)
    else:
        await asyncio.gather(run_api(settings), run_bot(settings, session_factory))


def main() -> None:
    parser = argparse.ArgumentParser(description="JAXORA AI")
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--api-only", action="store_true", help="run FastAPI only")
    group.add_argument("--bot-only", action="store_true", help="run Telegram bot only")
    args = parser.parse_args()
    try:
        asyncio.run(main_async(args))
    except KeyboardInterrupt:
        sys.exit(0)


if __name__ == "__main__":
    main()
