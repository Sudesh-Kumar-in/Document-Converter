"""
Inline keyboards for the image <-> PDF, PDF <-> DOCX, DOCX <-> image
(PNG/JPG), spreadsheet (XLS/XLSX/ODS/CSV) <-> PDF, and document
(DOC/DOCX/ODT/RTF/TXT/MD/HTML/PDF) conversion features.
"""
from __future__ import annotations

from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup
from aiogram.utils.keyboard import InlineKeyboardBuilder

# Image formats offered when converting FROM a PDF
PDF_TARGET_FORMATS: list[tuple[str, str]] = [
    ("JPG", ".jpg"),
    ("PNG", ".png"),
    ("WEBP", ".webp"),
    ("BMP", ".bmp"),
    ("TIFF", ".tiff"),
]

# Image formats offered when converting FROM a DOCX (kept separate from
# PDF_TARGET_FORMATS since only PNG/JPG are requested for this direction)
DOCX_TARGET_IMAGE_FORMATS: list[tuple[str, str]] = [
    ("JPG", ".jpg"),
    ("PNG", ".png"),
]

# Spreadsheet formats offered when converting FROM a PDF, and target
# formats offered when converting a spreadsheet TO PDF just needs one button.
SPREADSHEET_TARGET_FORMATS: list[tuple[str, str]] = [
    ("XLSX", ".xlsx"),
    ("XLS", ".xls"),
    ("ODS", ".ods"),
    ("CSV", ".csv"),
]

# The full DOC/DOCX/ODT/RTF/TXT/MD/HTML/PDF document conversion matrix.
# Order controls button layout.
ALL_DOCUMENT_FORMATS: list[tuple[str, str]] = [
    ("DOC", ".doc"),
    ("DOCX", ".docx"),
    ("ODT", ".odt"),
    ("RTF", ".rtf"),
    ("TXT", ".txt"),
    ("MD", ".md"),
    ("HTML", ".html"),
    ("PDF", ".pdf"),
]


class ConversionCallback:
    IMAGE_TO_PDF_PREFIX = "conv:img2pdf:"
    PDF_TO_IMAGE_PREFIX = "conv:pdf2img:"  # + format + ':' + file_db_id
    PDF_TO_DOCX_PREFIX = "conv:pdf2docx:"
    DOCX_TO_PDF_PREFIX = "conv:docx2pdf:"
    DOCX_TO_IMAGE_PREFIX = "conv:docx2img:"  # + format + ':' + file_db_id
    IMAGE_TO_DOCX_PREFIX = "conv:img2docx:"
    PDF_TO_SHEET_PREFIX = "conv:pdf2sheet:"  # + format + ':' + file_db_id
    SHEET_TO_PDF_PREFIX = "conv:sheet2pdf:"
    DOC_CONVERT_PREFIX = "conv:doc2x:"  # + format + ':' + file_db_id


def image_to_pdf_keyboard(file_db_id: int, include_docx: bool = True) -> InlineKeyboardMarkup:
    """
    Shown after uploading a convertible image: offer PDF, and DOCX when
    the format supports it (PNG/JPG only).
    """
    builder = InlineKeyboardBuilder()
    builder.row(
        InlineKeyboardButton(
            text="📄 Convert to PDF",
            callback_data=f"{ConversionCallback.IMAGE_TO_PDF_PREFIX}{file_db_id}",
        )
    )
    if include_docx:
        builder.row(
            InlineKeyboardButton(
                text="📝 Convert to DOCX",
                callback_data=f"{ConversionCallback.IMAGE_TO_DOCX_PREFIX}{file_db_id}",
            )
        )
    return builder.as_markup()


def pdf_conversion_keyboard(file_db_id: int) -> InlineKeyboardMarkup:
    """Shown after uploading a PDF: offer image, DOCX, spreadsheet, and other document formats."""
    builder = InlineKeyboardBuilder()
    image_buttons = [
        InlineKeyboardButton(
            text=label,
            callback_data=f"{ConversionCallback.PDF_TO_IMAGE_PREFIX}{ext}:{file_db_id}",
        )
        for label, ext in PDF_TARGET_FORMATS
    ]
    builder.row(*image_buttons, width=3)
    builder.row(
        InlineKeyboardButton(
            text="📝 Convert to DOCX",
            callback_data=f"{ConversionCallback.PDF_TO_DOCX_PREFIX}{file_db_id}",
        )
    )
    sheet_buttons = [
        InlineKeyboardButton(
            text=f"📊 {label}",
            callback_data=f"{ConversionCallback.PDF_TO_SHEET_PREFIX}{ext}:{file_db_id}",
        )
        for label, ext in SPREADSHEET_TARGET_FORMATS
    ]
    builder.row(*sheet_buttons, width=2)
    # Other document formats (DOCX already has its own button above, and
    # PDF is the source, so both are excluded here).
    doc_buttons = [
        InlineKeyboardButton(
            text=f"📃 {label}",
            callback_data=f"{ConversionCallback.DOC_CONVERT_PREFIX}{ext}:{file_db_id}",
        )
        for label, ext in ALL_DOCUMENT_FORMATS
        if ext not in (".pdf", ".docx")
    ]
    builder.row(*doc_buttons, width=3)
    return builder.as_markup()


def docx_conversion_keyboard(file_db_id: int) -> InlineKeyboardMarkup:
    """Shown after uploading a DOCX: offer PDF, PNG/JPG image export, and other document formats."""
    builder = InlineKeyboardBuilder()
    builder.row(
        InlineKeyboardButton(
            text="📄 Convert to PDF",
            callback_data=f"{ConversionCallback.DOCX_TO_PDF_PREFIX}{file_db_id}",
        )
    )
    image_buttons = [
        InlineKeyboardButton(
            text=f"🖼️ {label}",
            callback_data=f"{ConversionCallback.DOCX_TO_IMAGE_PREFIX}{ext}:{file_db_id}",
        )
        for label, ext in DOCX_TARGET_IMAGE_FORMATS
    ]
    builder.row(*image_buttons, width=2)
    # Other document formats (PDF already has its own button above, and
    # DOCX is the source, so both are excluded here).
    doc_buttons = [
        InlineKeyboardButton(
            text=f"📃 {label}",
            callback_data=f"{ConversionCallback.DOC_CONVERT_PREFIX}{ext}:{file_db_id}",
        )
        for label, ext in ALL_DOCUMENT_FORMATS
        if ext not in (".pdf", ".docx")
    ]
    builder.row(*doc_buttons, width=3)
    return builder.as_markup()


def spreadsheet_to_pdf_keyboard(file_db_id: int) -> InlineKeyboardMarkup:
    """Shown after uploading an XLS/XLSX/ODS/CSV file: offer to turn it into a PDF."""
    builder = InlineKeyboardBuilder()
    builder.row(
        InlineKeyboardButton(
            text="📄 Convert to PDF",
            callback_data=f"{ConversionCallback.SHEET_TO_PDF_PREFIX}{file_db_id}",
        )
    )
    return builder.as_markup()


def document_conversion_keyboard(file_db_id: int, source_extension: str) -> InlineKeyboardMarkup:
    """
    Shown after uploading a DOC, ODT, RTF, TXT, MD, or HTML file: offer
    every other format in the DOC/DOCX/ODT/RTF/TXT/MD/HTML/PDF matrix as
    a conversion target (excluding the source format itself).
    """
    builder = InlineKeyboardBuilder()
    source_ext = source_extension.lower()
    buttons = [
        InlineKeyboardButton(
            text=label,
            callback_data=f"{ConversionCallback.DOC_CONVERT_PREFIX}{ext}:{file_db_id}",
        )
        for label, ext in ALL_DOCUMENT_FORMATS
        if ext != source_ext
    ]
    builder.row(*buttons, width=3)
    return builder.as_markup()
