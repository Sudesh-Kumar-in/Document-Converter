"""
PDF tools handlers: merge, split, rotate, compress, password protect,
unlock, extract images, extract text.

Triggered from the "PDF Tools" button attached to any PDF upload.
Operations with fixed choices (rotate degrees, compress mode) run
directly from a callback. Operations needing free-text input (password,
custom page ranges) or multiple files (merge) use a short-lived FSM
state to collect that input on the next message before running.
"""
from __future__ import annotations

import logging
from pathlib import Path

from aiogram import F, Router
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, FSInputFile, Message

from app.bot.keyboards.main_menu import back_to_menu_keyboard
from app.bot.keyboards.pdf_tools import (
    PdfToolsCallback,
    merge_collection_keyboard,
    pdf_tools_menu_keyboard,
)
from app.bot.states.pdf_tools_states import PdfToolStates
from app.db.database import Database
from app.utils.pdf_tools import (
    PdfToolError,
    compress_pdf,
    extract_images,
    extract_text,
    merge_pdfs,
    protect_pdf,
    rotate_pdf,
    split_pdf,
    unlock_pdf,
)
from app.utils.temp_storage import temp_storage

logger = logging.getLogger(__name__)
router = Router(name="pdf_tools")


async def _fetch_file_row(db: Database, file_db_id: int, user_id: int):
    async with db.connect() as conn:
        cursor = await conn.execute(
            "SELECT * FROM uploaded_files WHERE id = ? AND user_id = ?",
            (file_db_id, user_id),
        )
        return await cursor.fetchone()


def _output_name(row, suffix: str, extension: str = ".pdf") -> str:
    base = Path(row["file_name"] or "document").stem
    return f"{base}{suffix}{extension}"


# ------------------------------------------------------------------ menu

@router.callback_query(F.data.startswith(PdfToolsCallback.MENU_PREFIX))
async def cb_pdf_tools_menu(callback: CallbackQuery, db: Database) -> None:
    file_db_id_str = callback.data.removeprefix(PdfToolsCallback.MENU_PREFIX)
    if not file_db_id_str.isdigit():
        await callback.answer("Invalid request.", show_alert=True)
        return

    file_db_id = int(file_db_id_str)
    row = await _fetch_file_row(db, file_db_id, callback.from_user.id)
    if row is None or not row["local_path"] or not Path(row["local_path"]).exists():
        await callback.answer("File not found or has expired.", show_alert=True)
        return

    await callback.message.edit_text(
        "🛠️ <b>PDF Tools</b>\n\nWhat would you like to do with this PDF?",
        reply_markup=pdf_tools_menu_keyboard(file_db_id),
    )
    await callback.answer()


# ----------------------------------------------------------------- split

@router.callback_query(F.data.startswith(PdfToolsCallback.SPLIT_ALL_PREFIX))
async def cb_split_all(callback: CallbackQuery, db: Database) -> None:
    file_db_id = int(callback.data.removeprefix(PdfToolsCallback.SPLIT_ALL_PREFIX))
    row = await _fetch_file_row(db, file_db_id, callback.from_user.id)
    if row is None or not row["local_path"] or not Path(row["local_path"]).exists():
        await callback.answer("File not found or has expired.", show_alert=True)
        return

    await callback.answer("Splitting…")
    await callback.message.edit_text("✂️ Splitting into one PDF per page…")

    source_path = Path(row["local_path"])
    dest_stem = source_path.stem
    try:
        result_paths = await split_pdf(source_path, source_path.parent, dest_stem, page_ranges=None)
    except PdfToolError as exc:
        await callback.message.edit_text(f"❌ {exc}", reply_markup=back_to_menu_keyboard())
        return
    except Exception:
        logger.exception("Unexpected error splitting PDF (file_db_id=%s)", file_db_id)
        await callback.message.edit_text(
            "❌ An unexpected error occurred.", reply_markup=back_to_menu_keyboard()
        )
        return

    await _send_multi_and_cleanup(callback, result_paths, "✅ Split complete.")


@router.callback_query(F.data.startswith(PdfToolsCallback.SPLIT_CUSTOM_PREFIX))
async def cb_split_custom_prompt(callback: CallbackQuery, db: Database, state: FSMContext) -> None:
    file_db_id = int(callback.data.removeprefix(PdfToolsCallback.SPLIT_CUSTOM_PREFIX))
    row = await _fetch_file_row(db, file_db_id, callback.from_user.id)
    if row is None or not row["local_path"] or not Path(row["local_path"]).exists():
        await callback.answer("File not found or has expired.", show_alert=True)
        return

    await state.update_data(file_db_id=file_db_id)
    await state.set_state(PdfToolStates.waiting_for_split_range)
    await callback.message.edit_text(
        "✂️ Send the page ranges to split, e.g. <code>1-3,5,7-9</code> "
        "(1-indexed). Each range becomes its own PDF."
    )
    await callback.answer()


@router.message(PdfToolStates.waiting_for_split_range)
async def handle_split_range_input(message: Message, db: Database, state: FSMContext) -> None:
    data = await state.get_data()
    file_db_id = data.get("file_db_id")
    await state.clear()

    if file_db_id is None:
        await message.answer("⚠️ Something went wrong. Please start over.")
        return

    row = await _fetch_file_row(db, file_db_id, message.from_user.id)
    if row is None or not row["local_path"] or not Path(row["local_path"]).exists():
        await message.answer("⚠️ File not found or has expired.")
        return

    spec = (message.text or "").strip()
    status_msg = await message.answer(f"✂️ Splitting using range(s) <code>{spec}</code>…")

    source_path = Path(row["local_path"])
    try:
        result_paths = await split_pdf(source_path, source_path.parent, source_path.stem, spec)
    except PdfToolError as exc:
        await status_msg.edit_text(f"❌ {exc}", reply_markup=back_to_menu_keyboard())
        return
    except Exception:
        logger.exception("Unexpected error splitting PDF with custom range (file_db_id=%s)", file_db_id)
        await status_msg.edit_text(
            "❌ An unexpected error occurred.", reply_markup=back_to_menu_keyboard()
        )
        return

    await _send_multi_and_cleanup_msg(message, status_msg, result_paths, "✅ Split complete.")


# ---------------------------------------------------------------- rotate

@router.callback_query(F.data.startswith(PdfToolsCallback.ROTATE_PREFIX))
async def cb_rotate(callback: CallbackQuery, db: Database) -> None:
    payload = callback.data.removeprefix(PdfToolsCallback.ROTATE_PREFIX)
    degrees_str, _, id_part = payload.partition(":")
    if not degrees_str.isdigit() or not id_part.isdigit():
        await callback.answer("Invalid request.", show_alert=True)
        return

    degrees = int(degrees_str)
    file_db_id = int(id_part)
    row = await _fetch_file_row(db, file_db_id, callback.from_user.id)
    if row is None or not row["local_path"] or not Path(row["local_path"]).exists():
        await callback.answer("File not found or has expired.", show_alert=True)
        return

    await callback.answer("Rotating…")
    await callback.message.edit_text(f"↻ Rotating {degrees}°…")

    source_path = Path(row["local_path"])
    dest_path = source_path.with_name(f"{source_path.stem}_rotated.pdf")
    try:
        result_path = await rotate_pdf(source_path, dest_path, degrees)
    except PdfToolError as exc:
        await callback.message.edit_text(f"❌ {exc}", reply_markup=back_to_menu_keyboard())
        return
    except Exception:
        logger.exception("Unexpected error rotating PDF (file_db_id=%s)", file_db_id)
        await callback.message.edit_text(
            "❌ An unexpected error occurred.", reply_markup=back_to_menu_keyboard()
        )
        return

    await _send_single_and_cleanup(
        callback, result_path, _output_name(row, "_rotated"), "✅ Rotated."
    )


# -------------------------------------------------------------- compress

@router.callback_query(F.data.startswith(PdfToolsCallback.COMPRESS_LOSSLESS_PREFIX))
async def cb_compress_lossless(callback: CallbackQuery, db: Database) -> None:
    await _run_compress(callback, db, aggressive=False)


@router.callback_query(F.data.startswith(PdfToolsCallback.COMPRESS_AGGRESSIVE_PREFIX))
async def cb_compress_aggressive(callback: CallbackQuery, db: Database) -> None:
    await _run_compress(callback, db, aggressive=True)


async def _run_compress(callback: CallbackQuery, db: Database, aggressive: bool) -> None:
    prefix = (
        PdfToolsCallback.COMPRESS_AGGRESSIVE_PREFIX
        if aggressive
        else PdfToolsCallback.COMPRESS_LOSSLESS_PREFIX
    )
    file_db_id = int(callback.data.removeprefix(prefix))
    row = await _fetch_file_row(db, file_db_id, callback.from_user.id)
    if row is None or not row["local_path"] or not Path(row["local_path"]).exists():
        await callback.answer("File not found or has expired.", show_alert=True)
        return

    await callback.answer("Compressing…")
    await callback.message.edit_text(
        "📉 Compressing (smaller, re-encoding images)…"
        if aggressive
        else "📉 Compressing (safe, lossless)…"
    )

    source_path = Path(row["local_path"])
    dest_path = source_path.with_name(f"{source_path.stem}_compressed.pdf")
    try:
        result_path = await compress_pdf(source_path, dest_path, aggressive=aggressive)
    except PdfToolError as exc:
        await callback.message.edit_text(f"❌ {exc}", reply_markup=back_to_menu_keyboard())
        return
    except Exception:
        logger.exception("Unexpected error compressing PDF (file_db_id=%s)", file_db_id)
        await callback.message.edit_text(
            "❌ An unexpected error occurred.", reply_markup=back_to_menu_keyboard()
        )
        return

    original_kb = Path(row["local_path"]).stat().st_size / 1024
    new_kb = result_path.stat().st_size / 1024
    await _send_single_and_cleanup(
        callback,
        result_path,
        _output_name(row, "_compressed"),
        f"✅ Compressed: {original_kb:.0f} KB → {new_kb:.0f} KB.",
    )


# -------------------------------------------------------------- protect

@router.callback_query(F.data.startswith(PdfToolsCallback.PROTECT_PREFIX))
async def cb_protect_prompt(callback: CallbackQuery, db: Database, state: FSMContext) -> None:
    file_db_id = int(callback.data.removeprefix(PdfToolsCallback.PROTECT_PREFIX))
    row = await _fetch_file_row(db, file_db_id, callback.from_user.id)
    if row is None or not row["local_path"] or not Path(row["local_path"]).exists():
        await callback.answer("File not found or has expired.", show_alert=True)
        return

    await state.update_data(file_db_id=file_db_id)
    await state.set_state(PdfToolStates.waiting_for_protect_password)
    await callback.message.edit_text(
        "🔒 Send the password to protect this PDF with.\n\n"
        "⚠️ Please delete your message afterward for privacy — Telegram "
        "chat history isn't a safe place to keep passwords long-term."
    )
    await callback.answer()


@router.message(PdfToolStates.waiting_for_protect_password)
async def handle_protect_password_input(message: Message, db: Database, state: FSMContext) -> None:
    data = await state.get_data()
    file_db_id = data.get("file_db_id")
    await state.clear()

    if file_db_id is None:
        await message.answer("⚠️ Something went wrong. Please start over.")
        return

    row = await _fetch_file_row(db, file_db_id, message.from_user.id)
    if row is None or not row["local_path"] or not Path(row["local_path"]).exists():
        await message.answer("⚠️ File not found or has expired.")
        return

    password = (message.text or "").strip()
    status_msg = await message.answer("🔒 Applying password protection…")

    source_path = Path(row["local_path"])
    dest_path = source_path.with_name(f"{source_path.stem}_protected.pdf")
    try:
        result_path = await protect_pdf(source_path, dest_path, password)
    except PdfToolError as exc:
        await status_msg.edit_text(f"❌ {exc}", reply_markup=back_to_menu_keyboard())
        return
    except Exception:
        logger.exception("Unexpected error protecting PDF (file_db_id=%s)", file_db_id)
        await status_msg.edit_text(
            "❌ An unexpected error occurred.", reply_markup=back_to_menu_keyboard()
        )
        return

    await _send_single_and_cleanup_msg(
        message,
        status_msg,
        result_path,
        _output_name(row, "_protected"),
        "✅ Password-protected PDF ready.",
    )


# --------------------------------------------------------------- unlock

@router.callback_query(F.data.startswith(PdfToolsCallback.UNLOCK_PREFIX))
async def cb_unlock_prompt(callback: CallbackQuery, db: Database, state: FSMContext) -> None:
    file_db_id = int(callback.data.removeprefix(PdfToolsCallback.UNLOCK_PREFIX))
    row = await _fetch_file_row(db, file_db_id, callback.from_user.id)
    if row is None or not row["local_path"] or not Path(row["local_path"]).exists():
        await callback.answer("File not found or has expired.", show_alert=True)
        return

    await state.update_data(file_db_id=file_db_id)
    await state.set_state(PdfToolStates.waiting_for_unlock_password)
    await callback.message.edit_text("🔓 Send this PDF's current password to unlock it.")
    await callback.answer()


@router.message(PdfToolStates.waiting_for_unlock_password)
async def handle_unlock_password_input(message: Message, db: Database, state: FSMContext) -> None:
    data = await state.get_data()
    file_db_id = data.get("file_db_id")
    await state.clear()

    if file_db_id is None:
        await message.answer("⚠️ Something went wrong. Please start over.")
        return

    row = await _fetch_file_row(db, file_db_id, message.from_user.id)
    if row is None or not row["local_path"] or not Path(row["local_path"]).exists():
        await message.answer("⚠️ File not found or has expired.")
        return

    password = (message.text or "").strip()
    status_msg = await message.answer("🔓 Unlocking…")

    source_path = Path(row["local_path"])
    dest_path = source_path.with_name(f"{source_path.stem}_unlocked.pdf")
    try:
        result_path = await unlock_pdf(source_path, dest_path, password)
    except PdfToolError as exc:
        await status_msg.edit_text(f"❌ {exc}", reply_markup=back_to_menu_keyboard())
        return
    except Exception:
        logger.exception("Unexpected error unlocking PDF (file_db_id=%s)", file_db_id)
        await status_msg.edit_text(
            "❌ An unexpected error occurred.", reply_markup=back_to_menu_keyboard()
        )
        return

    await _send_single_and_cleanup_msg(
        message, status_msg, result_path, _output_name(row, "_unlocked"), "✅ Unlocked."
    )


# ---------------------------------------------------------- extract images

@router.callback_query(F.data.startswith(PdfToolsCallback.EXTRACT_IMAGES_PREFIX))
async def cb_extract_images(callback: CallbackQuery, db: Database) -> None:
    file_db_id = int(callback.data.removeprefix(PdfToolsCallback.EXTRACT_IMAGES_PREFIX))
    row = await _fetch_file_row(db, file_db_id, callback.from_user.id)
    if row is None or not row["local_path"] or not Path(row["local_path"]).exists():
        await callback.answer("File not found or has expired.", show_alert=True)
        return

    await callback.answer("Extracting…")
    await callback.message.edit_text("🖼️ Extracting images…")

    source_path = Path(row["local_path"])
    try:
        result_paths = await extract_images(source_path, source_path.parent, source_path.stem)
    except PdfToolError as exc:
        await callback.message.edit_text(f"❌ {exc}", reply_markup=back_to_menu_keyboard())
        return
    except Exception:
        logger.exception("Unexpected error extracting images (file_db_id=%s)", file_db_id)
        await callback.message.edit_text(
            "❌ An unexpected error occurred.", reply_markup=back_to_menu_keyboard()
        )
        return

    await _send_multi_and_cleanup(
        callback, result_paths, f"✅ Extracted {len(result_paths)} image(s)."
    )


# ------------------------------------------------------------ extract text

@router.callback_query(F.data.startswith(PdfToolsCallback.EXTRACT_TEXT_PREFIX))
async def cb_extract_text(callback: CallbackQuery, db: Database) -> None:
    file_db_id = int(callback.data.removeprefix(PdfToolsCallback.EXTRACT_TEXT_PREFIX))
    row = await _fetch_file_row(db, file_db_id, callback.from_user.id)
    if row is None or not row["local_path"] or not Path(row["local_path"]).exists():
        await callback.answer("File not found or has expired.", show_alert=True)
        return

    await callback.answer("Extracting…")
    await callback.message.edit_text("📝 Extracting text…")

    source_path = Path(row["local_path"])
    dest_path = source_path.with_name(f"{source_path.stem}_text.txt")
    try:
        result_path = await extract_text(source_path, dest_path)
    except PdfToolError as exc:
        await callback.message.edit_text(f"❌ {exc}", reply_markup=back_to_menu_keyboard())
        return
    except Exception:
        logger.exception("Unexpected error extracting text (file_db_id=%s)", file_db_id)
        await callback.message.edit_text(
            "❌ An unexpected error occurred.", reply_markup=back_to_menu_keyboard()
        )
        return

    await _send_single_and_cleanup(
        callback, result_path, _output_name(row, "_text", ".txt"), "✅ Text extracted."
    )


# ----------------------------------------------------------------- merge

@router.callback_query(F.data.startswith(PdfToolsCallback.MERGE_START_PREFIX))
async def cb_merge_start(callback: CallbackQuery, db: Database, state: FSMContext) -> None:
    file_db_id = int(callback.data.removeprefix(PdfToolsCallback.MERGE_START_PREFIX))
    row = await _fetch_file_row(db, file_db_id, callback.from_user.id)
    if row is None or not row["local_path"] or not Path(row["local_path"]).exists():
        await callback.answer("File not found or has expired.", show_alert=True)
        return

    await state.update_data(merge_paths=[row["local_path"]])
    await state.set_state(PdfToolStates.collecting_merge_files)
    await callback.message.edit_text(
        "🔗 Send more PDFs to merge with this one, in the order you want "
        "them combined. Tap 'Done' when finished.",
        reply_markup=merge_collection_keyboard(),
    )
    await callback.answer()


@router.message(PdfToolStates.collecting_merge_files, F.document)
async def handle_merge_file_added(message: Message, state: FSMContext) -> None:
    doc = message.document
    if not (doc.file_name or "").lower().endswith(".pdf") and doc.mime_type != "application/pdf":
        await message.answer(
            "⚠️ That doesn't look like a PDF. Send another PDF, or tap 'Done'.",
            reply_markup=merge_collection_keyboard(),
        )
        return

    status_msg = await message.answer("⏳ Receiving PDF…")
    try:
        destination = temp_storage.base_path / (
            f"{message.from_user.id}_{doc.file_unique_id}_merge.pdf"
        )
        file_info = await message.bot.get_file(doc.file_id)
        await message.bot.download_file(file_info.file_path, destination=destination)
    except Exception:
        logger.exception("Failed to download PDF for merge from user %s", message.from_user.id)
        await status_msg.edit_text("❌ Couldn't download that file. Try again, or tap 'Done'.")
        return

    data = await state.get_data()
    merge_paths = data.get("merge_paths", [])
    merge_paths.append(str(destination))
    await state.update_data(merge_paths=merge_paths)

    await status_msg.edit_text(
        f"✅ Added ({len(merge_paths)} PDF(s) so far). Send another, or tap 'Done'.",
        reply_markup=merge_collection_keyboard(),
    )


@router.callback_query(
    PdfToolStates.collecting_merge_files, F.data == PdfToolsCallback.MERGE_CANCEL
)
async def cb_merge_cancel(callback: CallbackQuery, state: FSMContext) -> None:
    data = await state.get_data()
    for path_str in data.get("merge_paths", [])[1:]:  # keep the original upload's file
        temp_storage.cleanup_file(path_str)
    await state.clear()
    await callback.message.edit_text("✖️ Merge cancelled.", reply_markup=back_to_menu_keyboard())
    await callback.answer()


@router.callback_query(
    PdfToolStates.collecting_merge_files, F.data == PdfToolsCallback.MERGE_FINISH
)
async def cb_merge_finish(callback: CallbackQuery, state: FSMContext) -> None:
    data = await state.get_data()
    merge_paths = [Path(p) for p in data.get("merge_paths", [])]
    await state.clear()

    if len(merge_paths) < 2:
        await callback.message.edit_text(
            "⚠️ Need at least two PDFs to merge. Nothing was done.",
            reply_markup=back_to_menu_keyboard(),
        )
        await callback.answer()
        return

    await callback.answer("Merging…")
    await callback.message.edit_text(f"🔗 Merging {len(merge_paths)} PDFs…")

    dest_path = merge_paths[0].with_name(f"{merge_paths[0].stem}_merged.pdf")
    try:
        result_path = await merge_pdfs(merge_paths, dest_path)
    except PdfToolError as exc:
        await callback.message.edit_text(f"❌ {exc}", reply_markup=back_to_menu_keyboard())
        return
    except Exception:
        logger.exception("Unexpected error merging PDFs")
        await callback.message.edit_text(
            "❌ An unexpected error occurred.", reply_markup=back_to_menu_keyboard()
        )
        return
    finally:
        # Clean up the extra PDFs collected during the merge session
        # (not the original upload, which the normal upload flow owns).
        for path in merge_paths[1:]:
            temp_storage.cleanup_file(path)

    await _send_single_and_cleanup(callback, result_path, "merged.pdf", "✅ Merged.")


# ------------------------------------------------------------- send helpers

async def _send_single_and_cleanup(
    callback: CallbackQuery, result_path: Path, filename: str, success_text: str
) -> None:
    try:
        await callback.message.answer_document(
            FSInputFile(result_path, filename=filename), caption=success_text
        )
        await callback.message.edit_text(f"{success_text} See the file above.")
    finally:
        temp_storage.cleanup_file(result_path)


async def _send_single_and_cleanup_msg(
    message: Message, status_msg: Message, result_path: Path, filename: str, success_text: str
) -> None:
    try:
        await message.answer_document(
            FSInputFile(result_path, filename=filename), caption=success_text
        )
        await status_msg.edit_text(f"{success_text} See the file above.")
    finally:
        temp_storage.cleanup_file(result_path)


async def _send_multi_and_cleanup(
    callback: CallbackQuery, result_paths: list[Path], success_text: str
) -> None:
    try:
        for path in result_paths:
            await callback.message.answer_document(FSInputFile(path, filename=path.name))
        await callback.message.edit_text(f"{success_text} See the file(s) above.")
    finally:
        for path in result_paths:
            temp_storage.cleanup_file(path)


async def _send_multi_and_cleanup_msg(
    message: Message, status_msg: Message, result_paths: list[Path], success_text: str
) -> None:
    try:
        for path in result_paths:
            await message.answer_document(FSInputFile(path, filename=path.name))
        await status_msg.edit_text(f"{success_text} See the file(s) above.")
    finally:
        for path in result_paths:
            temp_storage.cleanup_file(path)
