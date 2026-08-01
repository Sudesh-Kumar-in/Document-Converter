"""
File type detection helpers.

Classifies incoming Telegram files (document, photo, video, audio, voice,
etc.) into a simple category string, and extracts a best-guess extension
and mime type. No conversion logic lives here - detection only.
"""
from __future__ import annotations

import mimetypes
from dataclasses import dataclass
from enum import Enum


class FileCategory(str, Enum):
    PHOTO = "photo"
    VIDEO = "video"
    AUDIO = "audio"
    VOICE = "voice"
    DOCUMENT = "document"
    ANIMATION = "animation"
    STICKER = "sticker"
    VIDEO_NOTE = "video_note"
    UNKNOWN = "unknown"


# Extensions/mime types recognized as convertible images (JPG, JPEG, PNG,
# WEBP, BMP, TIFF <-> PDF feature). Kept here alongside FileCategory since
# convertibility is a detection concern, not a conversion concern.
CONVERTIBLE_IMAGE_EXTENSIONS = {".jpg", ".jpeg", ".png", ".webp", ".bmp", ".tiff", ".tif"}
CONVERTIBLE_IMAGE_MIME_TYPES = {
    "image/jpeg",
    "image/png",
    "image/webp",
    "image/bmp",
    "image/x-ms-bmp",
    "image/tiff",
}
PDF_MIME_TYPE = "application/pdf"
PDF_EXTENSION = ".pdf"

DOCX_MIME_TYPE = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
DOCX_EXTENSION = ".docx"

# Spreadsheet formats for the XLS/XLSX/ODS/CSV <-> PDF feature.
SPREADSHEET_EXTENSIONS = {".xls", ".xlsx", ".ods", ".csv"}
SPREADSHEET_MIME_TYPES = {
    "application/vnd.ms-excel",  # .xls
    "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",  # .xlsx
    "application/vnd.oasis.opendocument.spreadsheet",  # .ods
    "text/csv",
    "application/csv",
    "text/comma-separated-values",
}

# Additional document formats for the DOC/DOCX/ODT/RTF/TXT/MD/HTML/PDF
# conversion matrix. DOCX and PDF already have their own detection
# (is_docx / is_pdf above); this covers the rest of that format set.
DOC_EXTENSIONS = {".doc"}
DOC_MIME_TYPES = {"application/msword"}

ODT_EXTENSIONS = {".odt"}
ODT_MIME_TYPES = {"application/vnd.oasis.opendocument.text"}

RTF_EXTENSIONS = {".rtf"}
RTF_MIME_TYPES = {"application/rtf", "text/rtf"}

TXT_EXTENSIONS = {".txt"}
TXT_MIME_TYPES = {"text/plain"}

MD_EXTENSIONS = {".md", ".markdown"}
MD_MIME_TYPES = {"text/markdown", "text/x-markdown"}

HTML_EXTENSIONS = {".html", ".htm"}
HTML_MIME_TYPES = {"text/html"}

# Union used by is_office_document / the upload handler to decide whether
# to show the full document-conversion keyboard.
OFFICE_DOCUMENT_EXTENSIONS = (
    DOC_EXTENSIONS | ODT_EXTENSIONS | RTF_EXTENSIONS | TXT_EXTENSIONS | MD_EXTENSIONS | HTML_EXTENSIONS
)
OFFICE_DOCUMENT_MIME_TYPES = (
    DOC_MIME_TYPES | ODT_MIME_TYPES | RTF_MIME_TYPES | TXT_MIME_TYPES | MD_MIME_TYPES | HTML_MIME_TYPES
)


@dataclass(slots=True)
class DetectedFile:
    category: FileCategory
    file_id: str
    file_unique_id: str
    file_name: str | None
    mime_type: str | None
    file_size: int | None

    @property
    def extension(self) -> str:
        """Best-effort file extension, including the leading dot."""
        if self.file_name and "." in self.file_name:
            return "." + self.file_name.rsplit(".", 1)[-1].lower()
        if self.mime_type:
            guessed = mimetypes.guess_extension(self.mime_type)
            if guessed:
                return guessed
        return ""

    @property
    def display_name(self) -> str:
        return self.file_name or f"{self.category.value}{self.extension or ''}"

    @property
    def is_convertible_image(self) -> bool:
        """True if this file is an image in a format we can turn into a PDF."""
        if self.category == FileCategory.PHOTO:
            return True
        if self.category != FileCategory.DOCUMENT:
            return False
        ext = self.extension.lower()
        if ext in CONVERTIBLE_IMAGE_EXTENSIONS:
            return True
        if self.mime_type and self.mime_type.lower() in CONVERTIBLE_IMAGE_MIME_TYPES:
            return True
        return False

    @property
    def is_docx_convertible_image(self) -> bool:
        """True if this image format also supports conversion to DOCX (PNG/JPG only)."""
        if not self.is_convertible_image:
            return False
        if self.category == FileCategory.PHOTO:
            return True  # Telegram photos are always JPEG
        return self.extension.lower() in {".jpg", ".jpeg", ".png"}

    @property
    def is_pdf(self) -> bool:
        """True if this file is a PDF document."""
        if self.category != FileCategory.DOCUMENT:
            return False
        if self.extension.lower() == PDF_EXTENSION:
            return True
        if self.mime_type and self.mime_type.lower() == PDF_MIME_TYPE:
            return True
        return False

    @property
    def is_docx(self) -> bool:
        """True if this file is a Word .docx document."""
        if self.category != FileCategory.DOCUMENT:
            return False
        if self.extension.lower() == DOCX_EXTENSION:
            return True
        if self.mime_type and self.mime_type.lower() == DOCX_MIME_TYPE:
            return True
        return False

    @property
    def is_spreadsheet(self) -> bool:
        """True if this file is an XLS, XLSX, ODS, or CSV spreadsheet."""
        if self.category != FileCategory.DOCUMENT:
            return False
        ext = self.extension.lower()
        if ext in SPREADSHEET_EXTENSIONS:
            return True
        if self.mime_type and self.mime_type.lower() in SPREADSHEET_MIME_TYPES:
            return True
        return False

    @property
    def is_office_document(self) -> bool:
        """
        True if this file is DOC, ODT, RTF, TXT, MD, or HTML - i.e. part
        of the DOC/DOCX/ODT/RTF/TXT/MD/HTML/PDF conversion matrix but not
        already covered by is_docx / is_pdf.
        """
        if self.category != FileCategory.DOCUMENT:
            return False
        ext = self.extension.lower()
        if ext in OFFICE_DOCUMENT_EXTENSIONS:
            return True
        if self.mime_type and self.mime_type.lower() in OFFICE_DOCUMENT_MIME_TYPES:
            return True
        return False

    @property
    def is_convertible(self) -> bool:
        return (
            self.is_convertible_image
            or self.is_pdf
            or self.is_docx
            or self.is_spreadsheet
            or self.is_office_document
        )

    @property
    def is_ocr_eligible(self) -> bool:
        """True if this file is an image or a PDF, i.e. something OCR can run on directly."""
        return self.is_pdf or self.is_convertible_image


def detect_file(message) -> DetectedFile | None:
    """
    Inspect an aiogram Message and return a DetectedFile describing
    whichever media attachment it carries, or None if there isn't one.
    """
    if message.document:
        doc = message.document
        return DetectedFile(
            category=FileCategory.DOCUMENT,
            file_id=doc.file_id,
            file_unique_id=doc.file_unique_id,
            file_name=doc.file_name,
            mime_type=doc.mime_type,
            file_size=doc.file_size,
        )

    if message.photo:
        # Telegram sends multiple sizes; take the largest.
        photo = message.photo[-1]
        return DetectedFile(
            category=FileCategory.PHOTO,
            file_id=photo.file_id,
            file_unique_id=photo.file_unique_id,
            file_name=None,
            mime_type="image/jpeg",
            file_size=photo.file_size,
        )

    if message.video:
        video = message.video
        return DetectedFile(
            category=FileCategory.VIDEO,
            file_id=video.file_id,
            file_unique_id=video.file_unique_id,
            file_name=video.file_name,
            mime_type=video.mime_type,
            file_size=video.file_size,
        )

    if message.audio:
        audio = message.audio
        return DetectedFile(
            category=FileCategory.AUDIO,
            file_id=audio.file_id,
            file_unique_id=audio.file_unique_id,
            file_name=audio.file_name,
            mime_type=audio.mime_type,
            file_size=audio.file_size,
        )

    if message.voice:
        voice = message.voice
        return DetectedFile(
            category=FileCategory.VOICE,
            file_id=voice.file_id,
            file_unique_id=voice.file_unique_id,
            file_name=None,
            mime_type=voice.mime_type,
            file_size=voice.file_size,
        )

    if message.animation:
        anim = message.animation
        return DetectedFile(
            category=FileCategory.ANIMATION,
            file_id=anim.file_id,
            file_unique_id=anim.file_unique_id,
            file_name=anim.file_name,
            mime_type=anim.mime_type,
            file_size=anim.file_size,
        )

    if message.sticker:
        sticker = message.sticker
        return DetectedFile(
            category=FileCategory.STICKER,
            file_id=sticker.file_id,
            file_unique_id=sticker.file_unique_id,
            file_name=None,
            mime_type=None,
            file_size=sticker.file_size,
        )

    if message.video_note:
        vn = message.video_note
        return DetectedFile(
            category=FileCategory.VIDEO_NOTE,
            file_id=vn.file_id,
            file_unique_id=vn.file_unique_id,
            file_name=None,
            mime_type="video/mp4",
            file_size=vn.file_size,
        )

    return None
