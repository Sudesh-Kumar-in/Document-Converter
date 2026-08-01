"""Handlers for listing a user's uploaded files and acting on them."""
from __future__ import annotations

import logging
from pathlib import Path

from aiogram import F, Router
from aiogram.filters import Command
from aiogram.types import CallbackQuery, Message

from app.bot.keyboards.file_actions import FileActionCallback
from app.bot.keyboards.main_menu import MainMenuCallback, back_to_menu_keyboard
from app.db.database import Database
from app.utils.formatting import human_readable_size

logger = logging.getLogger(__name__)
router = Router(name="my_files")


async def _render_file_list(user_id: int, db: Database) -> str:
    files = await db.get_user_files(user_id, limit=10)
    if not files:
        return "You haven't uploaded any files yet. Just send me one!"

    lines = ["<b>Your recent files</b>\n"]
    for row in files:
        name = row["file_name"] or f"{row['file_type']} file"
        size = human_readable_size(row["file_size"])
        lines.append(f"• {name} — {row['file_type']}, {size}")
    return "\n".join(lines)


@router.message(Command("myfiles"))
async def handle_myfiles(message: Message, db: Database) -> None:
    text = await _render_file_list(message.from_user.id, db)
    await message.answer(text, reply_markup=back_to_menu_keyboard())


@router.callback_query(F.data == MainMenuCallback.MY_FILES)
async def cb_myfiles(callback: CallbackQuery, db: Database) -> None:
    text = await _render_file_list(callback.from_user.id, db)
    await callback.message.edit_text(text, reply_markup=back_to_menu_keyboard())
    await callback.answer()


@router.callback_query(F.data.startswith(FileActionCallback.DELETE_PREFIX))
async def cb_delete_file(callback: CallbackQuery, db: Database) -> None:
    file_db_id = int(callback.data.removeprefix(FileActionCallback.DELETE_PREFIX))

    async with db.connect() as conn:
        cursor = await conn.execute(
            "SELECT * FROM uploaded_files WHERE id = ? AND user_id = ?",
            (file_db_id, callback.from_user.id),
        )
        row = await cursor.fetchone()
        if row is None:
            await callback.answer("File not found.", show_alert=True)
            return

        if row["local_path"]:
            path = Path(row["local_path"])
            if path.exists():
                path.unlink(missing_ok=True)

        await conn.execute("DELETE FROM uploaded_files WHERE id = ?", (file_db_id,))
        await conn.commit()

    await callback.message.edit_text("🗑️ File deleted.", reply_markup=back_to_menu_keyboard())
    await callback.answer("Deleted")


@router.callback_query(F.data.startswith(FileActionCallback.INFO_PREFIX))
async def cb_file_info(callback: CallbackQuery, db: Database) -> None:
    file_db_id = int(callback.data.removeprefix(FileActionCallback.INFO_PREFIX))

    async with db.connect() as conn:
        cursor = await conn.execute(
            "SELECT * FROM uploaded_files WHERE id = ? AND user_id = ?",
            (file_db_id, callback.from_user.id),
        )
        row = await cursor.fetchone()

    if row is None:
        await callback.answer("File not found.", show_alert=True)
        return

    details = (
        f"Name: {row['file_name'] or 'n/a'}\n"
        f"Type: {row['file_type']}\n"
        f"MIME: {row['mime_type'] or 'n/a'}\n"
        f"Size: {human_readable_size(row['file_size'])}\n"
        f"Uploaded: {row['created_at']}"
    )
    await callback.answer(details, show_alert=True)
