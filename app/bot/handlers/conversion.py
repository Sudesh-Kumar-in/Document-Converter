"""
Image <-> PDF, PDF <-> DOCX, DOCX <-> image (PNG/JPG), spreadsheet
(XLS/XLSX/ODS/CSV) <-> PDF, and document
(DOC/DOCX/ODT/RTF/TXT/MD/HTML/PDF) conversion handlers.

Triggered by inline keyboard callbacks attached to a file upload
confirmation message. Looks up the stored local file, runs the
conversion off the event loop, and sends the result back to the user
as a document. Converted files are cleaned up from temp storage right
after sending.
"""
from __future__ import annotations

import logging
from pathlib import Path

from aiogram import F, Router
from aiogram.types import CallbackQuery, FSInputFile

from app.bot.keyboards.conversion import ConversionCallback
from app.bot.keyboards.main_menu import back_to_menu_keyboard
from app.db.database import Database
from app.utils.converter import (
    ConversionError,
    convert_docx_to_image,
    convert_docx_to_pdf,
    convert_image_to_docx,
    convert_image_to_pdf,
    convert_pdf_to_docx,
    convert_pdf_to_image,
    convert_pdf_to_spreadsheet,
    convert_spreadsheet_to_pdf,
)
from app.utils.document_converter import convert_document
from app.utils.temp_storage import temp_storage

logger = logging.getLogger(__name__)
router = Router(name="conversion")


async def _fetch_file_row(db: Database, file_db_id: int, user_id: int):
    async with db.connect() as conn:
        cursor = await conn.execute(
            "SELECT * FROM uploaded_files WHERE id = ? AND user_id = ?",
            (file_db_id, user_id),
        )
        return await cursor.fetchone()


@router.callback_query(F.data.startswith(ConversionCallback.IMAGE_TO_PDF_PREFIX))
async def cb_convert_image_to_pdf(callback: CallbackQuery, db: Database) -> None:
    file_db_id = int(callback.data.removeprefix(ConversionCallback.IMAGE_TO_PDF_PREFIX))
    user_id = callback.from_user.id

    row = await _fetch_file_row(db, file_db_id, user_id)
    if row is None or not row["local_path"] or not Path(row["local_path"]).exists():
        await callback.answer("File not found or has expired.", show_alert=True)
        return

    await callback.answer("Converting…")
    await callback.message.edit_text("🔄 Converting image to PDF…")

    source_path = Path(row["local_path"])
    dest_path = source_path.with_suffix(".pdf")

    try:
        result_path = await convert_image_to_pdf(source_path, dest_path)
    except ConversionError as exc:
        await callback.message.edit_text(f"❌ {exc}", reply_markup=back_to_menu_keyboard())
        return
    except Exception:
        logger.exception("Unexpected error converting image to PDF (file_db_id=%s)", file_db_id)
        await callback.message.edit_text(
            "❌ An unexpected error occurred during conversion.",
            reply_markup=back_to_menu_keyboard(),
        )
        return

    try:
        output_name = Path(row["file_name"] or "converted").stem + ".pdf"
        await callback.message.answer_document(
            FSInputFile(result_path, filename=output_name),
            caption="✅ Here's your converted PDF.",
        )
        await callback.message.edit_text("✅ Conversion complete — see the file above.")
    finally:
        temp_storage.cleanup_file(result_path)


@router.callback_query(F.data.startswith(ConversionCallback.PDF_TO_IMAGE_PREFIX))
async def cb_convert_pdf_to_image(callback: CallbackQuery, db: Database) -> None:
    # callback_data format: conv:pdf2img:<ext>:<file_db_id>
    payload = callback.data.removeprefix(ConversionCallback.PDF_TO_IMAGE_PREFIX)
    target_ext, _, id_part = payload.rpartition(":")
    if not target_ext or not id_part.isdigit():
        await callback.answer("Invalid request.", show_alert=True)
        return

    file_db_id = int(id_part)
    user_id = callback.from_user.id

    row = await _fetch_file_row(db, file_db_id, user_id)
    if row is None or not row["local_path"] or not Path(row["local_path"]).exists():
        await callback.answer("File not found or has expired.", show_alert=True)
        return

    await callback.answer("Converting…")
    await callback.message.edit_text(f"🔄 Converting PDF to {target_ext.upper().lstrip('.')}…")

    source_path = Path(row["local_path"])
    dest_path = source_path.with_suffix(target_ext)

    try:
        result_paths = await convert_pdf_to_image(source_path, dest_path, target_ext)
    except ConversionError as exc:
        await callback.message.edit_text(f"❌ {exc}", reply_markup=back_to_menu_keyboard())
        return
    except Exception:
        logger.exception("Unexpected error converting PDF to image (file_db_id=%s)", file_db_id)
        await callback.message.edit_text(
            "❌ An unexpected error occurred during conversion.",
            reply_markup=back_to_menu_keyboard(),
        )
        return

    try:
        base_name = Path(row["file_name"] or "converted").stem
        if len(result_paths) == 1:
            out_name = f"{base_name}{target_ext}"
            await callback.message.answer_document(
                FSInputFile(result_paths[0], filename=out_name),
                caption="✅ Here's your converted image.",
            )
        else:
            for idx, path in enumerate(result_paths, start=1):
                out_name = f"{base_name}_page{idx}{target_ext}"
                await callback.message.answer_document(
                    FSInputFile(path, filename=out_name),
                    caption=f"✅ Page {idx}/{len(result_paths)}",
                )
        await callback.message.edit_text("✅ Conversion complete — see the file(s) above.")
    finally:
        for path in result_paths:
            temp_storage.cleanup_file(path)


@router.callback_query(F.data.startswith(ConversionCallback.PDF_TO_DOCX_PREFIX))
async def cb_convert_pdf_to_docx(callback: CallbackQuery, db: Database) -> None:
    file_db_id = int(callback.data.removeprefix(ConversionCallback.PDF_TO_DOCX_PREFIX))
    user_id = callback.from_user.id

    row = await _fetch_file_row(db, file_db_id, user_id)
    if row is None or not row["local_path"] or not Path(row["local_path"]).exists():
        await callback.answer("File not found or has expired.", show_alert=True)
        return

    await callback.answer("Converting…")
    await callback.message.edit_text(
        "🔄 Converting PDF to DOCX… this can take a moment for larger files."
    )

    source_path = Path(row["local_path"])
    dest_path = source_path.with_suffix(".docx")

    try:
        result_path = await convert_pdf_to_docx(source_path, dest_path)
    except ConversionError as exc:
        await callback.message.edit_text(f"❌ {exc}", reply_markup=back_to_menu_keyboard())
        return
    except Exception:
        logger.exception("Unexpected error converting PDF to DOCX (file_db_id=%s)", file_db_id)
        await callback.message.edit_text(
            "❌ An unexpected error occurred during conversion.",
            reply_markup=back_to_menu_keyboard(),
        )
        return

    try:
        output_name = Path(row["file_name"] or "converted").stem + ".docx"
        await callback.message.answer_document(
            FSInputFile(result_path, filename=output_name),
            caption="✅ Here's your converted DOCX.",
        )
        await callback.message.edit_text("✅ Conversion complete — see the file above.")
    finally:
        temp_storage.cleanup_file(result_path)


@router.callback_query(F.data.startswith(ConversionCallback.DOCX_TO_PDF_PREFIX))
async def cb_convert_docx_to_pdf(callback: CallbackQuery, db: Database) -> None:
    file_db_id = int(callback.data.removeprefix(ConversionCallback.DOCX_TO_PDF_PREFIX))
    user_id = callback.from_user.id

    row = await _fetch_file_row(db, file_db_id, user_id)
    if row is None or not row["local_path"] or not Path(row["local_path"]).exists():
        await callback.answer("File not found or has expired.", show_alert=True)
        return

    await callback.answer("Converting…")
    await callback.message.edit_text("🔄 Converting DOCX to PDF…")

    source_path = Path(row["local_path"])
    dest_path = source_path.with_suffix(".pdf")

    try:
        result_path = await convert_docx_to_pdf(source_path, dest_path)
    except ConversionError as exc:
        await callback.message.edit_text(f"❌ {exc}", reply_markup=back_to_menu_keyboard())
        return
    except Exception:
        logger.exception("Unexpected error converting DOCX to PDF (file_db_id=%s)", file_db_id)
        await callback.message.edit_text(
            "❌ An unexpected error occurred during conversion.",
            reply_markup=back_to_menu_keyboard(),
        )
        return

    try:
        output_name = Path(row["file_name"] or "converted").stem + ".pdf"
        await callback.message.answer_document(
            FSInputFile(result_path, filename=output_name),
            caption="✅ Here's your converted PDF.",
        )
        await callback.message.edit_text("✅ Conversion complete — see the file above.")
    finally:
        temp_storage.cleanup_file(result_path)


@router.callback_query(F.data.startswith(ConversionCallback.DOCX_TO_IMAGE_PREFIX))
async def cb_convert_docx_to_image(callback: CallbackQuery, db: Database) -> None:
    # callback_data format: conv:docx2img:<ext>:<file_db_id>
    payload = callback.data.removeprefix(ConversionCallback.DOCX_TO_IMAGE_PREFIX)
    target_ext, _, id_part = payload.rpartition(":")
    if not target_ext or not id_part.isdigit():
        await callback.answer("Invalid request.", show_alert=True)
        return

    file_db_id = int(id_part)
    user_id = callback.from_user.id

    row = await _fetch_file_row(db, file_db_id, user_id)
    if row is None or not row["local_path"] or not Path(row["local_path"]).exists():
        await callback.answer("File not found or has expired.", show_alert=True)
        return

    await callback.answer("Converting…")
    await callback.message.edit_text(
        f"🔄 Converting DOCX to {target_ext.upper().lstrip('.')}… this can take a moment."
    )

    source_path = Path(row["local_path"])
    dest_path = source_path.with_suffix(target_ext)

    try:
        result_paths = await convert_docx_to_image(source_path, dest_path, target_ext)
    except ConversionError as exc:
        await callback.message.edit_text(f"❌ {exc}", reply_markup=back_to_menu_keyboard())
        return
    except Exception:
        logger.exception(
            "Unexpected error converting DOCX to image (file_db_id=%s)", file_db_id
        )
        await callback.message.edit_text(
            "❌ An unexpected error occurred during conversion.",
            reply_markup=back_to_menu_keyboard(),
        )
        return

    try:
        base_name = Path(row["file_name"] or "converted").stem
        if len(result_paths) == 1:
            out_name = f"{base_name}{target_ext}"
            await callback.message.answer_document(
                FSInputFile(result_paths[0], filename=out_name),
                caption="✅ Here's your converted image.",
            )
        else:
            for idx, path in enumerate(result_paths, start=1):
                out_name = f"{base_name}_page{idx}{target_ext}"
                await callback.message.answer_document(
                    FSInputFile(path, filename=out_name),
                    caption=f"✅ Page {idx}/{len(result_paths)}",
                )
        await callback.message.edit_text("✅ Conversion complete — see the file(s) above.")
    finally:
        for path in result_paths:
            temp_storage.cleanup_file(path)


@router.callback_query(F.data.startswith(ConversionCallback.IMAGE_TO_DOCX_PREFIX))
async def cb_convert_image_to_docx(callback: CallbackQuery, db: Database) -> None:
    file_db_id = int(callback.data.removeprefix(ConversionCallback.IMAGE_TO_DOCX_PREFIX))
    user_id = callback.from_user.id

    row = await _fetch_file_row(db, file_db_id, user_id)
    if row is None or not row["local_path"] or not Path(row["local_path"]).exists():
        await callback.answer("File not found or has expired.", show_alert=True)
        return

    await callback.answer("Converting…")
    await callback.message.edit_text("🔄 Converting image to DOCX…")

    source_path = Path(row["local_path"])
    dest_path = source_path.with_suffix(".docx")

    try:
        result_path = await convert_image_to_docx(source_path, dest_path)
    except ConversionError as exc:
        await callback.message.edit_text(f"❌ {exc}", reply_markup=back_to_menu_keyboard())
        return
    except Exception:
        logger.exception(
            "Unexpected error converting image to DOCX (file_db_id=%s)", file_db_id
        )
        await callback.message.edit_text(
            "❌ An unexpected error occurred during conversion.",
            reply_markup=back_to_menu_keyboard(),
        )
        return

    try:
        output_name = Path(row["file_name"] or "converted").stem + ".docx"
        await callback.message.answer_document(
            FSInputFile(result_path, filename=output_name),
            caption="✅ Here's your converted DOCX.",
        )
        await callback.message.edit_text("✅ Conversion complete — see the file above.")
    finally:
        temp_storage.cleanup_file(result_path)


@router.callback_query(F.data.startswith(ConversionCallback.PDF_TO_SHEET_PREFIX))
async def cb_convert_pdf_to_spreadsheet(callback: CallbackQuery, db: Database) -> None:
    # callback_data format: conv:pdf2sheet:<ext>:<file_db_id>
    payload = callback.data.removeprefix(ConversionCallback.PDF_TO_SHEET_PREFIX)
    target_ext, _, id_part = payload.rpartition(":")
    if not target_ext or not id_part.isdigit():
        await callback.answer("Invalid request.", show_alert=True)
        return

    file_db_id = int(id_part)
    user_id = callback.from_user.id

    row = await _fetch_file_row(db, file_db_id, user_id)
    if row is None or not row["local_path"] or not Path(row["local_path"]).exists():
        await callback.answer("File not found or has expired.", show_alert=True)
        return

    await callback.answer("Converting…")
    await callback.message.edit_text(
        f"🔄 Converting PDF to {target_ext.upper().lstrip('.')}… extracting tables."
    )

    source_path = Path(row["local_path"])
    dest_path = source_path.with_suffix(target_ext)

    try:
        result_paths = await convert_pdf_to_spreadsheet(source_path, dest_path, target_ext)
    except ConversionError as exc:
        await callback.message.edit_text(f"❌ {exc}", reply_markup=back_to_menu_keyboard())
        return
    except Exception:
        logger.exception(
            "Unexpected error converting PDF to spreadsheet (file_db_id=%s)", file_db_id
        )
        await callback.message.edit_text(
            "❌ An unexpected error occurred during conversion.",
            reply_markup=back_to_menu_keyboard(),
        )
        return

    try:
        base_name = Path(row["file_name"] or "converted").stem
        if len(result_paths) == 1:
            out_name = f"{base_name}{target_ext}"
            await callback.message.answer_document(
                FSInputFile(result_paths[0], filename=out_name),
                caption="✅ Here's your converted spreadsheet.",
            )
        else:
            # Multiple tables extracted (e.g. one per page) into
            # separate CSV files - send each as its own document.
            for idx, path in enumerate(result_paths, start=1):
                out_name = f"{base_name}_table{idx}{target_ext}"
                await callback.message.answer_document(
                    FSInputFile(path, filename=out_name),
                    caption=f"✅ Table {idx}/{len(result_paths)}",
                )
        await callback.message.edit_text("✅ Conversion complete — see the file(s) above.")
    finally:
        for path in result_paths:
            temp_storage.cleanup_file(path)


@router.callback_query(F.data.startswith(ConversionCallback.SHEET_TO_PDF_PREFIX))
async def cb_convert_spreadsheet_to_pdf(callback: CallbackQuery, db: Database) -> None:
    file_db_id = int(callback.data.removeprefix(ConversionCallback.SHEET_TO_PDF_PREFIX))
    user_id = callback.from_user.id

    row = await _fetch_file_row(db, file_db_id, user_id)
    if row is None or not row["local_path"] or not Path(row["local_path"]).exists():
        await callback.answer("File not found or has expired.", show_alert=True)
        return

    await callback.answer("Converting…")
    await callback.message.edit_text("🔄 Converting spreadsheet to PDF…")

    source_path = Path(row["local_path"])
    dest_path = source_path.with_suffix(".pdf")

    try:
        result_path = await convert_spreadsheet_to_pdf(source_path, dest_path)
    except ConversionError as exc:
        await callback.message.edit_text(f"❌ {exc}", reply_markup=back_to_menu_keyboard())
        return
    except Exception:
        logger.exception(
            "Unexpected error converting spreadsheet to PDF (file_db_id=%s)", file_db_id
        )
        await callback.message.edit_text(
            "❌ An unexpected error occurred during conversion.",
            reply_markup=back_to_menu_keyboard(),
        )
        return

    try:
        output_name = Path(row["file_name"] or "converted").stem + ".pdf"
        await callback.message.answer_document(
            FSInputFile(result_path, filename=output_name),
            caption="✅ Here's your converted PDF.",
        )
        await callback.message.edit_text("✅ Conversion complete — see the file above.")
    finally:
        temp_storage.cleanup_file(result_path)


@router.callback_query(F.data.startswith(ConversionCallback.DOC_CONVERT_PREFIX))
async def cb_convert_document(callback: CallbackQuery, db: Database) -> None:
    # callback_data format: conv:doc2x:<ext>:<file_db_id>
    payload = callback.data.removeprefix(ConversionCallback.DOC_CONVERT_PREFIX)
    target_ext, _, id_part = payload.rpartition(":")
    if not target_ext or not id_part.isdigit():
        await callback.answer("Invalid request.", show_alert=True)
        return

    file_db_id = int(id_part)
    user_id = callback.from_user.id

    row = await _fetch_file_row(db, file_db_id, user_id)
    if row is None or not row["local_path"] or not Path(row["local_path"]).exists():
        await callback.answer("File not found or has expired.", show_alert=True)
        return

    await callback.answer("Converting…")
    await callback.message.edit_text(
        f"🔄 Converting document to {target_ext.upper().lstrip('.')}…"
    )

    source_path = Path(row["local_path"])
    dest_path = source_path.with_suffix(target_ext)

    try:
        result_path = await convert_document(source_path, dest_path, target_ext)
    except ConversionError as exc:
        await callback.message.edit_text(f"❌ {exc}", reply_markup=back_to_menu_keyboard())
        return
    except Exception:
        logger.exception(
            "Unexpected error converting document (file_db_id=%s, target=%s)",
            file_db_id,
            target_ext,
        )
        await callback.message.edit_text(
            "❌ An unexpected error occurred during conversion.",
            reply_markup=back_to_menu_keyboard(),
        )
        return

    try:
        output_name = Path(row["file_name"] or "converted").stem + target_ext
        await callback.message.answer_document(
            FSInputFile(result_path, filename=output_name),
            caption="✅ Here's your converted document.",
        )
        await callback.message.edit_text("✅ Conversion complete — see the file above.")
    finally:
        temp_storage.cleanup_file(result_path)
