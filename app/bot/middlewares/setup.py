"""Central place to register all middlewares on a Dispatcher."""
from __future__ import annotations

from aiogram import Dispatcher

from app.bot.middlewares.database_middleware import DatabaseMiddleware
from app.bot.middlewares.logging_middleware import LoggingMiddleware
from app.db.database import Database


def setup_middlewares(dp: Dispatcher, db: Database) -> None:
    """Register outer middlewares that should run for every update type."""
    dp.update.outer_middleware(LoggingMiddleware())
    dp.update.outer_middleware(DatabaseMiddleware(db))
