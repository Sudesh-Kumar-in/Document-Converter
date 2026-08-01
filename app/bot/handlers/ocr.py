"""
OCR handlers.

Triggered by inline keyboard callbacks attached to a file upload
confirmation message (for OCR-eligible files: images and PDFs). Shows a
language picker, then runs OCR off the event loop and sends back both
the searchable PDF and the extracted plain-text sidecar.
"""
from __future__ import annotations

import logging
from pathlib import Path

from aiogram import F, Router
from aiogram.types import CallbackQuery, FSInputFile

from app.bot.keyboards.main_menu import back_to_menu_keyboard
from app.bot.keyboards.ocr import OcrCallback, decode_languages, ocr_language_keyboard
from app.db.database import Database
from app.utils.ocr import OcrError, run_ocr
from app.utils.temp_storage import temp_storage

logger = logging.getLogger(__name__)
router = Router(name="ocr")


async def _fetch_file_row(db: Database, file_db_id: int, user_id: int):
    async with db.connect() as conn:
        cursor = await conn.execute(
            "SELECT * FROM uploaded_files WHERE id = ? AND user_id = ?",
            (file_db_id, user_id),
        )
        return await cursor.fetchone()


@router.callback_query(F.data.startswith(OcrCallback.START_PREFIX))
async def cb_ocr_start(callback: CallbackQuery, db: Database) -> None:
    file_db_id_str = callback.data.removeprefix(OcrCallback.START_PREFIX)
    if not file_db_id_str.isdigit():
        await callback.answer("Invalid request.", show_alert=True)
        return

    file_db_id = int(file_db_id_str)
    row = await _fetch_file_row(db, file_db_id, callback.from_user.id)
    if row is None or not row["local_path"] or not Path(row["local_path"]).exists():
        await callback.answer("File not found or has expired.", show_alert=True)
        return

    await callback.message.edit_text(
        "🔎 Which language(s) should I recognize?",
        reply_markup=ocr_language_keyboard(file_db_id),
    )
    await callback.answer()


@router.callback_query(F.data.startswith(OcrCallback.RUN_PREFIX))
async def cb_ocr_run(callback: CallbackQuery, db: Database) -> None:
    # callback_data format: ocr:run:<lang_codes>:<file_db_id>
    payload = callback.data.removeprefix(OcrCallback.RUN_PREFIX)
    lang_codes, _, id_part = payload.rpartition(":")
    if not lang_codes or not id_part.isdigit():
        await callback.answer("Invalid request.", show_alert=True)
        return

    languages = decode_languages(lang_codes)
    if not languages:
        await callback.answer("Invalid language selection.", show_alert=True)
        return

    file_db_id = int(id_part)
    user_id = callback.from_user.id

    row = await _fetch_file_row(db, file_db_id, user_id)
    if row is None or not row["local_path"] or not Path(row["local_path"]).exists():
        await callback.answer("File not found or has expired.", show_alert=True)
        return

    await callback.answer("Running OCR…")
    await callback.message.edit_text(
        f"🔎 Running OCR ({', '.join(lang.capitalize() for lang in languages)})… "
        "this can take a moment for larger files."
    )

    source_path = Path(row["local_path"])
    output_pdf_path = source_path.with_name(f"{source_path.stem}_ocr.pdf")
    output_text_path = source_path.with_name(f"{source_path.stem}_ocr.txt")

    try:
        await run_ocr(source_path, output_pdf_path, output_text_path, languages)
    except OcrError as exc:
        await callback.message.edit_text(f"❌ {exc}", reply_markup=back_to_menu_keyboard())
        return
    except Exception:
        logger.exception("Unexpected error running OCR (file_db_id=%s)", file_db_id)
        await callback.message.edit_text(
            "❌ An unexpected error occurred during OCR.",
            reply_markup=back_to_menu_keyboard(),
        )
        return

    try:
        base_name = Path(row["file_name"] or "document").stem
        await callback.message.answer_document(
            FSInputFile(output_pdf_path, filename=f"{base_name}_searchable.pdf"),
            caption="✅ Searchable PDF ready.",
        )
        await callback.message.answer_document(
            FSInputFile(output_text_path, filename=f"{base_name}_ocr.txt"),
            caption="📝 Extracted text.",
        )
        await callback.message.edit_text("✅ OCR complete — see the files above.")
    finally:
        temp_storage.cleanup_file(output_pdf_path)
        temp_storage.cleanup_file(output_text_path)
