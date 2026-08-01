"""
Pairwise document conversion among DOC, DOCX, ODT, RTF, TXT, MD, HTML,
and PDF.

Two engines are used, chosen per-pair based on what each format actually
needs:

LibreOffice (headless soffice) handles DOC, DOCX, ODT, RTF, TXT, HTML,
and PDF natively - Writer has long-standing, stable import/export
filters for all six. This is reused from `converter.py`
(`_libreoffice_convert_to`) rather than duplicated here.

Markdown is deliberately NOT routed through LibreOffice. LibreOffice
only gained native CommonMark import/export in version 26.2 (March
2026); the `libreoffice-writer` package pulled from Debian's apt
repositories (the base image used here) ships an older version without
it, so depending on LibreOffice for Markdown would silently produce
wrong or empty output depending on which LibreOffice build happens to
be installed. Markdown is instead handled by `pandoc`, which has
supported Markdown as a first-class format for its entire existence and
converts directly to/from DOCX, ODT, RTF, HTML, and plain text without
needing a LaTeX engine (a LaTeX toolchain is only required for pandoc's
*own* PDF export, which this module avoids - see below).

Formats that have no direct engine path are composed from two hops:
  - MD <-> PDF: MD <-> HTML (pandoc) + HTML <-> PDF (LibreOffice).
    This avoids installing a multi-GB LaTeX toolchain just to let
    pandoc write PDF directly.
  - PDF -> {DOC, ODT, RTF, TXT, MD}: PDF -> DOCX (pdf2docx, already used
    elsewhere for its layout-reconstruction quality) -> target format
    (LibreOffice for DOC/ODT/RTF/TXT, pandoc for MD).

All conversions run off the event loop via asyncio.to_thread() /
asyncio.create_subprocess_exec(), consistent with the rest of the
conversion engine.
"""
from __future__ import annotations

import asyncio
import logging
import shutil
from pathlib import Path

from app.utils.converter import (
    ConversionError,
    _libreoffice_convert_to,
    convert_pdf_to_docx,
)

logger = logging.getLogger(__name__)

# Formats handled natively by LibreOffice Writer (both import and export).
LIBREOFFICE_DOC_FILTERS: dict[str, str] = {
    ".doc": "doc:MS Word 97",
    ".docx": "docx:MS Word 2007 XML",
    ".odt": "odt:writer8",
    ".rtf": "rtf:Rich Text Format",
    ".txt": "txt:Text",
    ".html": "html:HTML (StarWriter)",
}

# Formats handled by pandoc (Markdown plus everything pandoc can emit
# directly without a PDF/LaTeX engine).
PANDOC_FORMATS: dict[str, str] = {
    ".md": "markdown",
    ".docx": "docx",
    ".odt": "odt",
    ".rtf": "rtf",
    ".txt": "plain",
    ".html": "html",
}

# Every format this module claims to support, for validation purposes.
ALL_DOCUMENT_EXTENSIONS = {".doc", ".docx", ".odt", ".rtf", ".txt", ".md", ".html", ".pdf"}

PANDOC_TIMEOUT_SECONDS = 60


def is_supported_document_extension(extension: str) -> bool:
    return extension.lower() in ALL_DOCUMENT_EXTENSIONS


async def _run_pandoc(source_path: Path, dest_path: Path, from_fmt: str, to_fmt: str) -> None:
    """Run pandoc as a subprocess to convert between two pandoc-supported formats."""
    pandoc = shutil.which("pandoc")
    if pandoc is None:
        raise ConversionError(
            "This conversion is unavailable: pandoc is not installed on the server."
        )

    cmd = [
        pandoc,
        "-f",
        from_fmt,
        "-t",
        to_fmt,
        "-o",
        str(dest_path),
        "--standalone",
        str(source_path),
    ]

    try:
        process = await asyncio.create_subprocess_exec(
            *cmd,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )
        try:
            _, stderr = await asyncio.wait_for(
                process.communicate(), timeout=PANDOC_TIMEOUT_SECONDS
            )
        except asyncio.TimeoutError as exc:
            process.kill()
            await process.wait()
            raise ConversionError(
                "Conversion timed out. The document may be too large or complex."
            ) from exc

        if process.returncode != 0:
            logger.error(
                "pandoc conversion failed (rc=%s): %s",
                process.returncode,
                stderr.decode(errors="replace"),
            )
            raise ConversionError("The document could not be converted.")
    except FileNotFoundError as exc:
        raise ConversionError(
            "This conversion is unavailable: pandoc is not installed on the server."
        ) from exc

    if not dest_path.exists():
        raise ConversionError("The document could not be converted.")


async def _md_to_html(source_path: Path, dest_path: Path) -> Path:
    await _run_pandoc(source_path, dest_path, "markdown", "html")
    return dest_path


async def convert_document(source_path: Path, dest_path: Path, target_extension: str) -> Path:
    """
    Convert a document between any two of DOC, DOCX, ODT, RTF, TXT, MD,
    HTML, PDF, choosing the shortest reliable path between the source
    and target formats. Raises ConversionError with a user-facing
    message on any failure.
    """
    source_ext = source_path.suffix.lower()
    target_ext = target_extension.lower()

    if source_ext not in ALL_DOCUMENT_EXTENSIONS:
        raise ConversionError(f"Unsupported source document format: {source_ext}")
    if target_ext not in ALL_DOCUMENT_EXTENSIONS:
        raise ConversionError(f"Unsupported target document format: {target_ext}")
    if source_ext == target_ext:
        raise ConversionError("The source and target formats are the same.")

    try:
        return await _convert_document_inner(source_path, dest_path, source_ext, target_ext)
    except ConversionError:
        raise
    except Exception as exc:
        logger.exception(
            "Document conversion failed for %s (%s -> %s)", source_path, source_ext, target_ext
        )
        raise ConversionError(
            "This document could not be converted. It may be corrupted, "
            "password-protected, or use an unsupported layout."
        ) from exc


async def _convert_document_inner(
    source_path: Path, dest_path: Path, source_ext: str, target_ext: str
) -> Path:
    # --- Markdown as source ---
    if source_ext == ".md":
        if target_ext == ".pdf":
            # MD -> HTML (pandoc) -> PDF (LibreOffice)
            intermediate_html = source_path.with_suffix(".html")
            try:
                await _md_to_html(source_path, intermediate_html)
                return await _libreoffice_convert_to(intermediate_html, dest_path, "pdf", ".pdf")
            finally:
                _cleanup(intermediate_html)
        if target_ext in PANDOC_FORMATS:
            await _run_pandoc(source_path, dest_path, "markdown", PANDOC_FORMATS[target_ext])
            return dest_path
        raise ConversionError(f"Converting Markdown to {target_ext} isn't supported.")

    # --- Markdown as target ---
    if target_ext == ".md":
        if source_ext == ".pdf":
            # PDF -> DOCX (pdf2docx, best layout fidelity) -> MD (pandoc)
            intermediate_docx = source_path.with_suffix(".docx")
            try:
                await convert_pdf_to_docx(source_path, intermediate_docx)
                await _run_pandoc(intermediate_docx, dest_path, "docx", "markdown")
                return dest_path
            finally:
                _cleanup(intermediate_docx)
        if source_ext in PANDOC_FORMATS:
            await _run_pandoc(source_path, dest_path, PANDOC_FORMATS[source_ext], "markdown")
            return dest_path
        raise ConversionError(f"Converting {source_ext} to Markdown isn't supported.")

    # --- PDF as source, non-MD target: go via DOCX (pdf2docx) then LibreOffice ---
    if source_ext == ".pdf":
        if target_ext == ".docx":
            return await convert_pdf_to_docx(source_path, dest_path)
        intermediate_docx = source_path.with_suffix(".docx")
        try:
            await convert_pdf_to_docx(source_path, intermediate_docx)
            lo_filter = LIBREOFFICE_DOC_FILTERS[target_ext]
            return await _libreoffice_convert_to(
                intermediate_docx, dest_path, lo_filter, target_ext
            )
        finally:
            _cleanup(intermediate_docx)

    # --- Everything else (non-MD source, non-MD target): LibreOffice direct ---
    # This covers DOC/DOCX/ODT/RTF/TXT/HTML -> {DOC, DOCX, ODT, RTF, TXT, HTML, PDF}.
    if target_ext == ".pdf":
        return await _libreoffice_convert_to(source_path, dest_path, "pdf", ".pdf")

    lo_filter = LIBREOFFICE_DOC_FILTERS[target_ext]
    return await _libreoffice_convert_to(source_path, dest_path, lo_filter, target_ext)


def _cleanup(path: Path) -> None:
    if path.exists():
        try:
            path.unlink()
        except OSError:
            logger.warning("Failed to remove intermediate file %s", path)
