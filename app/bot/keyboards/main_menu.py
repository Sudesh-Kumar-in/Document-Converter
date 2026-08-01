"""Inline keyboards for the main menu and general navigation."""
from __future__ import annotations

from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup
from aiogram.utils.keyboard import InlineKeyboardBuilder


class MainMenuCallback:
    HELP = "menu:help"
    ABOUT = "menu:about"
    MY_FILES = "menu:my_files"
    BACK = "menu:back"


def main_menu_keyboard() -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    builder.row(
        InlineKeyboardButton(text="📄 My Files", callback_data=MainMenuCallback.MY_FILES),
    )
    builder.row(
        InlineKeyboardButton(text="ℹ️ Help", callback_data=MainMenuCallback.HELP),
        InlineKeyboardButton(text="🤖 About", callback_data=MainMenuCallback.ABOUT),
    )
    return builder.as_markup()


def back_to_menu_keyboard() -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    builder.row(
        InlineKeyboardButton(text="⬅️ Back", callback_data=MainMenuCallback.BACK),
    )
    return builder.as_markup()
