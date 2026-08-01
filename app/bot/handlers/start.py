"""Handlers for /start, /help, and the main menu callback navigation."""
from __future__ import annotations

import logging

from aiogram import F, Router
from aiogram.filters import CommandStart, Command
from aiogram.types import CallbackQuery, Message

from app.bot.keyboards.main_menu import MainMenuCallback, back_to_menu_keyboard, main_menu_keyboard

logger = logging.getLogger(__name__)
router = Router(name="start")

WELCOME_TEXT = (
    "👋 <b>Welcome!</b>\n\n"
    "I'm your file-handling assistant. Send me any file, photo, video, "
    "audio, or voice message and I'll store it safely for you.\n\n"
    "Use the menu below to get started."
)

HELP_TEXT = (
    "<b>Available commands</b>\n\n"
    "/start — Show the welcome message and main menu\n"
    "/help — Show this help message\n"
    "/myfiles — List your recently uploaded files\n\n"
    "<b>Uploading files</b>\n"
    "Just send me a document, photo, video, audio, or voice message "
    "directly in the chat. I'll detect the file type and store it."
)

ABOUT_TEXT = (
    "<b>About this bot</b>\n\n"
    "Built with Python 3.12 and aiogram 3.x.\n"
    "Handles file uploads, detects file types, and stores them "
    "temporarily for further processing."
)


@router.message(CommandStart())
async def handle_start(message: Message) -> None:
    await message.answer(WELCOME_TEXT, reply_markup=main_menu_keyboard())


@router.message(Command("help"))
async def handle_help(message: Message) -> None:
    await message.answer(HELP_TEXT, reply_markup=back_to_menu_keyboard())


@router.callback_query(F.data == MainMenuCallback.HELP)
async def cb_help(callback: CallbackQuery) -> None:
    await callback.message.edit_text(HELP_TEXT, reply_markup=back_to_menu_keyboard())
    await callback.answer()


@router.callback_query(F.data == MainMenuCallback.ABOUT)
async def cb_about(callback: CallbackQuery) -> None:
    await callback.message.edit_text(ABOUT_TEXT, reply_markup=back_to_menu_keyboard())
    await callback.answer()


@router.callback_query(F.data == MainMenuCallback.BACK)
async def cb_back(callback: CallbackQuery) -> None:
    await callback.message.edit_text(WELCOME_TEXT, reply_markup=main_menu_keyboard())
    await callback.answer()
