"""
File upload handler.

Detects the type of any media message, downloads it into temporary
storage, records metadata in the database, and confirms to the user.
No conversion happens here - storage and detection only.
"""
from __future__ import annotations

import logging

from aiogram import F, Router
from aiogram.types import InlineKeyboardButton, Message

from app.bot.keyboards.conversion import (
    docx_conversion_keyboard,
    document_conversion_keyboard,
    image_to_pdf_keyboard,
    pdf_conversion_keyboard,
    spreadsheet_to_pdf_keyboard,
)
from app.bot.keyboards.file_actions import file_actions_keyboard
from app.bot.keyboards.ocr import OcrCallback
from app.bot.keyboards.pdf_tools import PdfToolsCallback
from app.db.database import Database
from app.utils.file_detection import detect_file
from app.utils.formatting import human_readable_size
from app.utils.temp_storage import FileSizeExceededError, temp_storage

logger = logging.getLogger(__name__)
router = Router(name="file_upload")

MEDIA_FILTER = (
    F.document
    | F.photo
    | F.video
    | F.audio
    | F.voice
    | F.animation
    | F.sticker
    | F.video_note
)


def _append_row(keyboard, button: InlineKeyboardButton):
    """Append a single-button row onto an existing inline keyboard's rows."""
    keyboard.inline_keyboard.append([button])
    return keyboard


@router.message(MEDIA_FILTER)
async def handle_file_upload(message: Message, db: Database) -> None:
    detected = detect_file(message)
    if detected is None:
        # Shouldn't happen given the filter, but guard anyway.
        await message.answer("⚠️ I couldn't recognize that as a file.")
        return

    user_id = message.from_user.id
    status_msg = await message.answer(
        f"⏳ Receiving <b>{detected.display_name}</b> ({detected.category.value})…"
    )

    try:
        local_path = await temp_storage.save(message.bot, user_id, detected)
    except FileSizeExceededError:
        await status_msg.edit_text(
            "🚫 That file is too large. Please send a smaller file."
        )
        return
    except Exception:
        logger.exception("Failed to download file from user %s", user_id)
        await status_msg.edit_text(
            "❌ Something went wrong while saving your file. Please try again."
        )
        return

    try:
        file_db_id = await db.save_uploaded_file(
            user_id=user_id,
            file_id=detected.file_id,
            file_unique_id=detected.file_unique_id,
            file_name=detected.file_name,
            file_type=detected.category.value,
            mime_type=detected.mime_type,
            file_size=detected.file_size,
            local_path=str(local_path),
        )
    except Exception:
        logger.exception("Failed to save file metadata for user %s", user_id)
        await status_msg.edit_text(
            "⚠️ File was saved, but I couldn't record its details. Please try again later."
        )
        return

    size_text = human_readable_size(detected.file_size)

    if detected.is_convertible_image:
        keyboard = image_to_pdf_keyboard(
            file_db_id, include_docx=detected.is_docx_convertible_image
        )
        hint = (
            "\n\nTap below to convert this image to PDF or DOCX."
            if detected.is_docx_convertible_image
            else "\n\nTap below to convert this image to PDF."
        )
    elif detected.is_pdf:
        keyboard = pdf_conversion_keyboard(file_db_id)
        hint = "\n\nTap a format below to convert this PDF (image, DOCX, or spreadsheet)."
    elif detected.is_docx:
        keyboard = docx_conversion_keyboard(file_db_id)
        hint = "\n\nTap below to convert this document to PDF or an image."
    elif detected.is_spreadsheet:
        keyboard = spreadsheet_to_pdf_keyboard(file_db_id)
        hint = "\n\nTap below to convert this spreadsheet to PDF."
    elif detected.is_office_document:
        keyboard = document_conversion_keyboard(file_db_id, detected.extension)
        hint = "\n\nTap a format below to convert this document."
    else:
        keyboard = file_actions_keyboard(file_db_id)
        hint = ""

    if detected.is_pdf:
        keyboard = _append_row(
            keyboard,
            InlineKeyboardButton(
                text="🛠️ PDF Tools",
                callback_data=f"{PdfToolsCallback.MENU_PREFIX}{file_db_id}",
            ),
        )
        hint += "\n\nOr open PDF Tools for merge, split, rotate, compress, and more."

    if detected.is_ocr_eligible:
        keyboard = _append_row(
            keyboard,
            InlineKeyboardButton(
                text="🔎 Run OCR",
                callback_data=f"{OcrCallback.START_PREFIX}{file_db_id}",
            ),
        )
        hint += "\n\nYou can also run OCR to get a searchable PDF and extracted text."

    await status_msg.edit_text(
        f"✅ <b>File received</b>\n\n"
        f"Name: {detected.display_name}\n"
        f"Type: {detected.category.value}\n"
        f"Size: {size_text}"
        f"{hint}",
        reply_markup=keyboard,
    )
    logger.info("Stored file %s for user %s at %s", file_db_id, user_id, local_path)
