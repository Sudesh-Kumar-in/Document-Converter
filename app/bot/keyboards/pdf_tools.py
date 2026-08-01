"""Inline keyboards for the PDF tools feature."""
from __future__ import annotations

from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup
from aiogram.utils.keyboard import InlineKeyboardBuilder


class PdfToolsCallback:
    MENU_PREFIX = "pdftool:menu:"  # + file_db_id (shows the tools menu)
    SPLIT_ALL_PREFIX = "pdftool:split_all:"  # + file_db_id
    SPLIT_CUSTOM_PREFIX = "pdftool:split_custom:"  # + file_db_id
    ROTATE_PREFIX = "pdftool:rotate:"  # + degrees + ':' + file_db_id
    COMPRESS_LOSSLESS_PREFIX = "pdftool:compress_ll:"  # + file_db_id
    COMPRESS_AGGRESSIVE_PREFIX = "pdftool:compress_agg:"  # + file_db_id
    PROTECT_PREFIX = "pdftool:protect:"  # + file_db_id
    UNLOCK_PREFIX = "pdftool:unlock:"  # + file_db_id
    EXTRACT_IMAGES_PREFIX = "pdftool:extract_img:"  # + file_db_id
    EXTRACT_TEXT_PREFIX = "pdftool:extract_text:"  # + file_db_id
    MERGE_START_PREFIX = "pdftool:merge_start:"  # + file_db_id (first file in the merge)
    MERGE_FINISH = "pdftool:merge_finish"
    MERGE_CANCEL = "pdftool:merge_cancel"


def pdf_tools_menu_keyboard(file_db_id: int) -> InlineKeyboardMarkup:
    """The main PDF tools menu, shown as its own screen (not attached to every upload)."""
    builder = InlineKeyboardBuilder()
    builder.row(
        InlineKeyboardButton(
            text="🔗 Merge with more PDFs",
            callback_data=f"{PdfToolsCallback.MERGE_START_PREFIX}{file_db_id}",
        )
    )
    builder.row(
        InlineKeyboardButton(
            text="✂️ Split (all pages)",
            callback_data=f"{PdfToolsCallback.SPLIT_ALL_PREFIX}{file_db_id}",
        ),
        InlineKeyboardButton(
            text="✂️ Split (custom)",
            callback_data=f"{PdfToolsCallback.SPLIT_CUSTOM_PREFIX}{file_db_id}",
        ),
    )
    builder.row(
        InlineKeyboardButton(
            text="↻ Rotate 90°",
            callback_data=f"{PdfToolsCallback.ROTATE_PREFIX}90:{file_db_id}",
        ),
        InlineKeyboardButton(
            text="↻ Rotate 180°",
            callback_data=f"{PdfToolsCallback.ROTATE_PREFIX}180:{file_db_id}",
        ),
        InlineKeyboardButton(
            text="↻ Rotate 270°",
            callback_data=f"{PdfToolsCallback.ROTATE_PREFIX}270:{file_db_id}",
        ),
    )
    builder.row(
        InlineKeyboardButton(
            text="📉 Compress (safe)",
            callback_data=f"{PdfToolsCallback.COMPRESS_LOSSLESS_PREFIX}{file_db_id}",
        ),
        InlineKeyboardButton(
            text="📉 Compress (smaller)",
            callback_data=f"{PdfToolsCallback.COMPRESS_AGGRESSIVE_PREFIX}{file_db_id}",
        ),
    )
    builder.row(
        InlineKeyboardButton(
            text="🔒 Password protect",
            callback_data=f"{PdfToolsCallback.PROTECT_PREFIX}{file_db_id}",
        ),
        InlineKeyboardButton(
            text="🔓 Unlock",
            callback_data=f"{PdfToolsCallback.UNLOCK_PREFIX}{file_db_id}",
        ),
    )
    builder.row(
        InlineKeyboardButton(
            text="🖼️ Extract images",
            callback_data=f"{PdfToolsCallback.EXTRACT_IMAGES_PREFIX}{file_db_id}",
        ),
        InlineKeyboardButton(
            text="📝 Extract text",
            callback_data=f"{PdfToolsCallback.EXTRACT_TEXT_PREFIX}{file_db_id}",
        ),
    )
    return builder.as_markup()


def pdf_tools_entry_keyboard(file_db_id: int) -> InlineKeyboardMarkup:
    """Single-button entry point shown alongside other actions on a PDF upload."""
    builder = InlineKeyboardBuilder()
    builder.row(
        InlineKeyboardButton(
            text="🛠️ PDF Tools",
            callback_data=f"{PdfToolsCallback.MENU_PREFIX}{file_db_id}",
        )
    )
    return builder.as_markup()


def merge_collection_keyboard() -> InlineKeyboardMarkup:
    """Shown while collecting additional PDFs to merge."""
    builder = InlineKeyboardBuilder()
    builder.row(
        InlineKeyboardButton(text="✅ Done, merge now", callback_data=PdfToolsCallback.MERGE_FINISH),
        InlineKeyboardButton(text="✖️ Cancel", callback_data=PdfToolsCallback.MERGE_CANCEL),
    )
    return builder.as_markup()
