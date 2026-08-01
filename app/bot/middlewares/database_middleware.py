"""
Middleware that:
1. Injects the shared Database instance into handler data.
2. Upserts the current user into the `users` table on every update,
   so we always have an up-to-date user record without handlers
   needing to do it themselves.
"""
from __future__ import annotations

import logging
from typing import Any, Awaitable, Callable, Dict

from aiogram import BaseMiddleware
from aiogram.types import TelegramObject

from app.core.config import settings
from app.db.database import Database

logger = logging.getLogger(__name__)


class DatabaseMiddleware(BaseMiddleware):
    def __init__(self, db: Database) -> None:
        super().__init__()
        self.db = db

    async def __call__(
        self,
        handler: Callable[[TelegramObject, Dict[str, Any]], Awaitable[Any]],
        event: TelegramObject,
        data: Dict[str, Any],
    ) -> Any:
        data["db"] = self.db

        user = data.get("event_from_user")
        if user is not None:
            try:
                await self.db.upsert_user(
                    user_id=user.id,
                    username=user.username,
                    first_name=user.first_name,
                    last_name=user.last_name,
                    is_admin=user.id in settings.admin_id_list,
                )
            except Exception:
                logger.exception("Failed to upsert user %s", user.id)

        return await handler(event, data)
