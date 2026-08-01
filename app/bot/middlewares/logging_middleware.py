"""Middleware that logs every incoming update with basic user context."""
from __future__ import annotations

import logging
from typing import Any, Awaitable, Callable, Dict

from aiogram import BaseMiddleware
from aiogram.types import TelegramObject, Update

logger = logging.getLogger(__name__)


class LoggingMiddleware(BaseMiddleware):
    async def __call__(
        self,
        handler: Callable[[TelegramObject, Dict[str, Any]], Awaitable[Any]],
        event: TelegramObject,
        data: Dict[str, Any],
    ) -> Any:
        user = data.get("event_from_user")
        user_repr = f"user_id={user.id} (@{user.username})" if user else "unknown user"

        if isinstance(event, Update):
            kind = event.event_type
        else:
            kind = type(event).__name__

        logger.info("Incoming %s from %s", kind, user_repr)
        try:
            return await handler(event, data)
        except Exception:
            logger.exception("Unhandled exception while processing %s from %s", kind, user_repr)
            raise
