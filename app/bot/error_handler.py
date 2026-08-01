"""
Global error handler registered on the Dispatcher.

Catches any exception that bubbles up out of handler/middleware chains,
logs it with full context, and (best-effort) informs the user something
went wrong without leaking internals.
"""
from __future__ import annotations

import logging

from aiogram import Router
from aiogram.types import ErrorEvent

logger = logging.getLogger(__name__)
error_router = Router(name="errors")


@error_router.error()
async def handle_global_error(event: ErrorEvent) -> bool:
    logger.error(
        "Update %s caused error: %s",
        event.update.update_id if event.update else "unknown",
        event.exception,
        exc_info=event.exception,
    )

    update = event.update
    message = update.message or (update.callback_query.message if update.callback_query else None)

    if message is not None:
        try:
            await message.answer(
                "⚠️ Something went wrong processing your request. Please try again."
            )
        except Exception:
            logger.exception("Failed to notify user about error")

    return True
