"""
Application entrypoint.

Wires together config, logging, database, middlewares, routers, and
starts long polling. Run with: python -m app.main
"""
from __future__ import annotations

import asyncio
import logging

from aiogram import Bot, Dispatcher
from aiogram.client.default import DefaultBotProperties
from aiogram.enums import ParseMode

from app.bot.error_handler import error_router
from app.bot.middlewares.setup import setup_middlewares
from app.bot.routers.root_router import get_root_router
from app.core.config import settings
from app.core.logging_config import setup_logging
from app.db.database import db
from app.utils.temp_storage import temp_storage

logger = logging.getLogger(__name__)


async def on_startup(bot: Bot) -> None:
    await db.init()
    temp_storage.cleanup_old_files()
    bot_info = await bot.get_me()
    logger.info("Bot started as @%s (id=%s)", bot_info.username, bot_info.id)


async def on_shutdown(bot: Bot) -> None:
    logger.info("Bot shutting down…")
    await bot.session.close()


async def main() -> None:
    setup_logging()
    logger.info("Starting bot in %s mode", settings.environment)

    bot = Bot(
        token=settings.bot_token,
        default=DefaultBotProperties(parse_mode=ParseMode.HTML),
    )
    dp = Dispatcher()

    setup_middlewares(dp, db)
    dp.include_router(error_router)
    dp.include_router(get_root_router())

    dp.startup.register(on_startup)
    dp.shutdown.register(on_shutdown)

    try:
        await bot.delete_webhook(drop_pending_updates=True)
        await dp.start_polling(bot)
    finally:
        await bot.session.close()


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except (KeyboardInterrupt, SystemExit):
        logger.info("Bot stopped.")
