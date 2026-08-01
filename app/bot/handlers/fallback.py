"""Catch-all handler for messages that don't match anything else."""
from __future__ import annotations

from aiogram import Router
from aiogram.types import Message

from app.bot.keyboards.main_menu import main_menu_keyboard

router = Router(name="fallback")


@router.message()
async def handle_unrecognized(message: Message) -> None:
    await message.answer(
        "🤔 I'm not sure how to handle that. Send me a file, or use /help "
        "to see what I can do.",
        reply_markup=main_menu_keyboard(),
    )
