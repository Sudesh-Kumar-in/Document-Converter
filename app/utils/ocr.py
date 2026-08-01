"""
OCR: images and scanned PDFs -> searchable PDF + extracted text.

Supported languages: English, Hindi, Urdu, Arabic (individually or in
combination - Tesseract can OCR a mixed-language page by passing
multiple language codes).

Engine: ocrmypdf (a subprocess call to its CLI, not its Python API -
the API changed shape in v17 to prefer an OcrOptions object while still
supporting the old keyword style; calling the CLI directly avoids
depending on which API generation happens to be installed, and matches
this project's existing pattern of shelling out to well-tested CLI
tools like LibreOffice and pandoc rather than depending on their
in-process APIs). ocrmypdf itself wraps Tesseract (the actual OCR
engine) plus Ghostscript/QPDF (PDF handling) and accepts both scanned
PDFs and plain images as input directly - it converts a bare image to a
one-page PDF internally before running OCR.

Output: a searchable PDF (original page images preserved, invisible
text layer added so the content becomes selectable/searchable) plus a
plain-text sidecar file with the same OCR'd text, via ocrmypdf's
--sidecar option.

Scanned PDFs may be entirely image-based or already have some text
(e.g. a mix of native and scanned pages); --skip-text tells ocrmypdf to
leave already-textual pages alone and only OCR the image-only ones,
rather than erroring out (its default behavior when it detects
existing text it wasn't asked to replace).

Runs off the event loop via asyncio.create_subprocess_exec(), keeping
the event loop free for other users while OCR runs.
"""
from __future__ import annotations

import asyncio
import logging
import shutil
from pathlib import Path

logger = logging.getLogger(__name__)


class OcrError(Exception):
    """Raised when OCR fails for a recoverable, user-facing reason."""


# Tesseract/ocrmypdf language codes (ISO 639-2) for each language this
# bot offers. Keys are what the bot's UI shows; values are what gets
# passed to `ocrmypdf -l`.
SUPPORTED_OCR_LANGUAGES: dict[str, str] = {
    "english": "eng",
    "hindi": "hin",
    "urdu": "urd",
    "arabic": "ara",
}

# Extensions OCR can be run on directly. ocrmypdf accepts both scanned
# PDFs and single images (JPG/PNG/TIFF/BMP - anything Leptonica reads).
OCR_IMAGE_EXTENSIONS = {".jpg", ".jpeg", ".png", ".bmp", ".tiff", ".tif", ".webp"}
OCR_SUPPORTED_EXTENSIONS = OCR_IMAGE_EXTENSIONS | {".pdf"}

OCRMYPDF_TIMEOUT_SECONDS = 180


def is_ocr_supported_extension(extension: str) -> bool:
    return extension.lower() in OCR_SUPPORTED_EXTENSIONS


def is_supported_ocr_language(language_key: str) -> bool:
    return language_key.lower() in SUPPORTED_OCR_LANGUAGES


def to_tesseract_code(language_keys: list[str]) -> str:
    """Convert UI language keys (e.g. ['english', 'hindi']) to a Tesseract '+'-joined code string."""
    codes = [SUPPORTED_OCR_LANGUAGES[key.lower()] for key in language_keys if is_supported_ocr_language(key)]
    if not codes:
        raise OcrError("No valid OCR language was selected.")
    return "+".join(codes)


async def run_ocr(
    source_path: Path,
    output_pdf_path: Path,
    output_text_path: Path,
    languages: list[str],
) -> tuple[Path, Path]:
    """
    Run OCR on an image or scanned PDF, producing a searchable PDF at
    output_pdf_path and a plain-text file with the extracted content at
    output_text_path. Returns (output_pdf_path, output_text_path).

    languages is a list of UI language keys, e.g. ["english", "arabic"].
    """
    source_ext = source_path.suffix.lower()
    if source_ext not in OCR_SUPPORTED_EXTENSIONS:
        raise OcrError(f"Unsupported file type for OCR: {source_ext}")

    tesseract_langs = to_tesseract_code(languages)

    ocrmypdf = shutil.which("ocrmypdf")
    if ocrmypdf is None:
        raise OcrError("OCR is unavailable: ocrmypdf is not installed on the server.")

    cmd = [
        ocrmypdf,
        "--language",
        tesseract_langs,
        "--sidecar",
        str(output_text_path),
        "--output-type",
        "pdf",  # skip PDF/A conversion - faster, and avoids extra Ghostscript/verapdf work
        "--skip-text",  # OCR only image-only pages; leave pages that already have text alone
        "--rotate-pages",  # auto-correct page orientation for scanned documents
        "--optimize",
        "1",
        str(source_path),
        str(output_pdf_path),
    ]

    try:
        process = await asyncio.create_subprocess_exec(
            *cmd,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )
        try:
            _, stderr = await asyncio.wait_for(
                process.communicate(), timeout=OCRMYPDF_TIMEOUT_SECONDS
            )
        except asyncio.TimeoutError as exc:
            process.kill()
            await process.wait()
            raise OcrError(
                "OCR timed out. The document may be too large or complex."
            ) from exc

        stderr_text = stderr.decode(errors="replace")

        # ocrmypdf returns exit code 6 (ExitCode.already_done_ocr / similar
        # "nothing to do" codes) for input that's already fully OCR'd or
        # entirely text with nothing to process. Treat as a soft failure
        # with a clear message rather than a crash.
        if process.returncode != 0:
            logger.error(
                "ocrmypdf failed (rc=%s) for %s: %s",
                process.returncode,
                source_path,
                stderr_text,
            )
            if process.returncode == 6:
                raise OcrError(
                    "This file appears to already contain a text layer with "
                    "nothing left to OCR."
                )
            if process.returncode == 8:
                raise OcrError(
                    "This PDF is password-protected. Please remove the "
                    "encryption before running OCR."
                )
            raise OcrError(
                "OCR could not be completed on this file. It may be corrupted, "
                "password-protected, or in an unsupported format."
            )
    except FileNotFoundError as exc:
        raise OcrError("OCR is unavailable: ocrmypdf is not installed on the server.") from exc

    if not output_pdf_path.exists():
        raise OcrError("OCR could not be completed on this file.")

    if not output_text_path.exists():
        # Sidecar should always be created alongside a successful run, but
        # guard defensively rather than crash the caller if it's missing.
        output_text_path.write_text("", encoding="utf-8")

    logger.info(
        "OCR complete for %s (languages=%s) -> %s + %s",
        source_path,
        tesseract_langs,
        output_pdf_path,
        output_text_path,
    )
    return output_pdf_path, output_text_path
