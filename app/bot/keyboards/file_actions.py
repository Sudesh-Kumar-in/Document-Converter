"""Inline keyboards shown after a file upload."""
from __future__ import annotations

from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup
from aiogram.utils.keyboard import InlineKeyboardBuilder


class FileActionCallback:
    DELETE_PREFIX = "file:delete:"
    INFO_PREFIX = "file:info:"


def file_actions_keyboard(file_db_id: int) -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    builder.row(
        InlineKeyboardButton(
            text="ℹ️ Details",
            callback_data=f"{FileActionCallback.INFO_PREFIX}{file_db_id}",
        ),
        InlineKeyboardButton(
            text="🗑️ Delete",
            callback_data=f"{FileActionCallback.DELETE_PREFIX}{file_db_id}",
        ),
    )
    return builder.as_markup()
