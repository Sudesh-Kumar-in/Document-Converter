"""
Image <-> PDF, PDF <-> DOCX, DOCX <-> image (PNG/JPG), and spreadsheet
(XLS/XLSX/ODS/CSV) <-> PDF conversion engine.

Image <-> PDF: JPG, JPEG, PNG, WEBP, BMP, TIFF <-> PDF, via Pillow +
PyMuPDF (fitz) - no external system dependencies.

PDF -> DOCX: via pdf2docx (built on PyMuPDF), which reconstructs text,
tables, and layout into an editable Word document. Fastest available
pure-Python option with real layout reconstruction.

DOCX -> PDF: via headless LibreOffice (soffice), invoked as a
subprocess. No pure-Python library renders Word styles/layout with
real fidelity, so this is the fastest path that still produces a
faithful, production-quality PDF. Requires LibreOffice in the runtime
environment (see Dockerfile).

DOCX -> PNG/JPG: composed from the two conversions above (DOCX -> PDF,
then PDF -> image), since no direct renderer exists that's faster or
more faithful than LibreOffice's own rendering pipeline. Multi-page
DOCX files produce one image per page.

PNG/JPG -> DOCX: via python-docx, embedding the image into a new Word
document scaled to fit the page width while preserving aspect ratio.

XLS/XLSX/ODS/CSV -> PDF: via headless LibreOffice Calc, which faithfully
reproduces the spreadsheet's print layout (page breaks, print area,
column widths) - no pure-Python library can replicate that layout
engine, so this is the fastest path that preserves formatting.

PDF -> XLS/XLSX/ODS/CSV: PDF has no cell/formula structure to recover,
so this extracts each page's detected table(s) via PyMuPDF's built-in
find_tables() (no extra dependency) into structured row data, one
table per page (or per table, if a page has more than one). This
preserves tabular *data* faithfully; there is no original spreadsheet
formatting to recover from a PDF, so none is fabricated.
  - XLSX/XLS/ODS targets: all extracted tables are written into a single
    workbook (one worksheet per table) via openpyxl, then - for XLS/ODS -
    converted via the LibreOffice pipeline used elsewhere.
  - CSV target: written directly via Python's stdlib csv module rather
    than routed through LibreOffice, because headless LibreOffice's
    --convert-to csv only ever exports a workbook's first sheet, which
    would silently drop every table after the first on a multi-page
    PDF. Each detected table becomes its own .csv file, and multiple
    tables are sent as a batch - the same pattern already used for
    multi-page PDF -> image and DOCX -> image conversions.

Conversion is CPU-bound (and, for LibreOffice-based paths, involves an
external process), so every public function offloads work to a thread
via asyncio.to_thread() / asyncio.create_subprocess_exec(), keeping the
event loop free for other users while a conversion runs.
"""
from __future__ import annotations

import asyncio
import csv
import logging
import shutil
import uuid
from pathlib import Path

import fitz  # PyMuPDF
import openpyxl
from docx import Document
from docx.shared import Inches
from PIL import Image

logger = logging.getLogger(__name__)

# Pillow save-format name for each supported extension
IMAGE_FORMATS: dict[str, str] = {
    ".jpg": "JPEG",
    ".jpeg": "JPEG",
    ".png": "PNG",
    ".webp": "WEBP",
    ".bmp": "BMP",
    ".tiff": "TIFF",
    ".tif": "TIFF",
}

SUPPORTED_IMAGE_EXTENSIONS = set(IMAGE_FORMATS.keys())

# Render resolution for PDF -> image (150 DPI is a good speed/quality tradeoff)
PDF_RENDER_DPI = 150

DOCX_EXTENSION = ".docx"

# LibreOffice --convert-to filter name for each spreadsheet extension we
# accept as a conversion target/source. ':' suffix selects a specific
# export filter where the bare extension is ambiguous (e.g. plain "xls"
# would otherwise pick LibreOffice's default, which can vary by version).
SPREADSHEET_LIBREOFFICE_FILTERS: dict[str, str] = {
    ".xlsx": "xlsx:Calc MS Excel 2007 XML",
    ".xls": "xls:MS Excel 97",
    ".ods": "ods:calc8",
    ".csv": "csv:Text - txt - csv (StarCalc)",
}
SUPPORTED_SPREADSHEET_EXTENSIONS = set(SPREADSHEET_LIBREOFFICE_FILTERS.keys())

# Timeout for the LibreOffice subprocess. Headless soffice has real
# per-invocation startup overhead; generous ceiling for large files.
LIBREOFFICE_TIMEOUT_SECONDS = 120


class ConversionError(Exception):
    """Raised when a conversion fails for a recoverable, user-facing reason."""


def is_supported_image_extension(extension: str) -> bool:
    return extension.lower() in SUPPORTED_IMAGE_EXTENSIONS


def _image_to_pdf_sync(source_path: Path, dest_path: Path) -> None:
    with Image.open(source_path) as img:
        # Flatten transparency/paletted modes onto white, since PDF has no alpha channel
        if img.mode in ("RGBA", "LA", "P"):
            rgb_img = Image.new("RGB", img.size, (255, 255, 255))
            converted = img.convert("RGBA") if img.mode != "RGBA" else img
            rgb_img.paste(converted, mask=converted.split()[-1])
            img_to_save = rgb_img
        elif img.mode != "RGB":
            img_to_save = img.convert("RGB")
        else:
            img_to_save = img

        img_to_save.save(dest_path, "PDF", resolution=100.0)


def _pdf_to_image_sync(source_path: Path, dest_path: Path, target_format: str) -> list[Path]:
    """
    Render each page of a PDF to a separate image file.
    Returns the list of output paths (one per page). Single-page PDFs
    produce a single file at dest_path; multi-page PDFs produce
    dest_path stem suffixed with _pageN.
    """
    pillow_format = IMAGE_FORMATS[target_format.lower()]
    zoom = PDF_RENDER_DPI / 72.0
    matrix = fitz.Matrix(zoom, zoom)

    output_paths: list[Path] = []
    with fitz.open(source_path) as doc:
        if doc.page_count == 0:
            raise ConversionError("The PDF has no pages to convert.")

        multi_page = doc.page_count > 1
        for index, page in enumerate(doc):
            pix = page.get_pixmap(matrix=matrix)
            if multi_page:
                out_path = dest_path.with_name(
                    f"{dest_path.stem}_page{index + 1}{dest_path.suffix}"
                )
            else:
                out_path = dest_path

            # Pixmap.save handles PNG natively; for other formats go via Pillow
            if pillow_format == "PNG":
                pix.save(out_path)
            else:
                mode = "RGB" if pix.n < 4 else "RGBA"
                img = Image.frombytes(mode, (pix.width, pix.height), pix.samples)
                if pillow_format == "JPEG" and mode == "RGBA":
                    img = img.convert("RGB")
                img.save(out_path, pillow_format)

            output_paths.append(out_path)

    return output_paths


async def convert_image_to_pdf(source_path: Path, dest_path: Path) -> Path:
    """Convert a single image file to a single-page PDF."""
    try:
        await asyncio.to_thread(_image_to_pdf_sync, source_path, dest_path)
    except FileNotFoundError as exc:
        raise ConversionError("Source file could not be found.") from exc
    except Exception as exc:
        logger.exception("Image -> PDF conversion failed for %s", source_path)
        raise ConversionError(
            "This image could not be converted to PDF. It may be corrupted "
            "or in an unsupported format."
        ) from exc
    return dest_path


async def convert_pdf_to_image(
    source_path: Path, dest_path: Path, target_format: str
) -> list[Path]:
    """
    Convert a PDF to one image per page in the requested format.
    target_format should be an extension like '.png', '.jpg', etc.
    """
    if target_format.lower() not in IMAGE_FORMATS:
        raise ConversionError(f"Unsupported target image format: {target_format}")

    try:
        return await asyncio.to_thread(
            _pdf_to_image_sync, source_path, dest_path, target_format
        )
    except ConversionError:
        raise
    except Exception as exc:
        logger.exception("PDF -> image conversion failed for %s", source_path)
        raise ConversionError(
            "This PDF could not be converted to an image. It may be corrupted, "
            "password-protected, or in an unsupported format."
        ) from exc


def _pdf_to_docx_sync(source_path: Path, dest_path: Path) -> int:
    """
    Convert a PDF to DOCX using pdf2docx, preserving text, tables, and
    layout across all pages. Returns the page count converted.

    Multi-processing is enabled for multi-page documents (pdf2docx
    parallelizes independent pages across CPU cores), which meaningfully
    speeds up larger files; single-page files skip that overhead.
    """
    from pdf2docx import Converter  # imported lazily: heavy import, only needed here

    with fitz.open(source_path) as doc:
        page_count = doc.page_count
    if page_count == 0:
        raise ConversionError("The PDF has no pages to convert.")

    converter = Converter(str(source_path))
    try:
        converter.convert(str(dest_path), multi_processing=page_count > 3)
    finally:
        converter.close()

    return page_count


async def convert_pdf_to_docx(source_path: Path, dest_path: Path) -> Path:
    """Convert a (potentially multi-page) PDF into an editable DOCX file."""
    try:
        page_count = await asyncio.to_thread(_pdf_to_docx_sync, source_path, dest_path)
    except ConversionError:
        raise
    except Exception as exc:
        logger.exception("PDF -> DOCX conversion failed for %s", source_path)
        raise ConversionError(
            "This PDF could not be converted to DOCX. It may be corrupted, "
            "scanned/image-only, password-protected, or use an unsupported layout."
        ) from exc

    logger.info("Converted %s (%d pages) -> %s", source_path, page_count, dest_path)
    return dest_path


async def _run_libreoffice_convert(source_path: Path, out_dir: Path, target_filter: str) -> None:
    """Run headless LibreOffice as a subprocess to convert a file to `target_filter`."""
    soffice = shutil.which("soffice") or shutil.which("libreoffice")
    if soffice is None:
        raise ConversionError(
            "This conversion is unavailable: LibreOffice is not installed "
            "on the server."
        )

    # Isolated user profile dir per conversion avoids lock/profile contention
    # when multiple conversions run concurrently.
    profile_dir = out_dir / f".lo_profile_{uuid.uuid4().hex[:8]}"
    profile_dir.mkdir(parents=True, exist_ok=True)

    cmd = [
        soffice,
        "--headless",
        "--norestore",
        "--nolockcheck",
        f"-env:UserInstallation=file://{profile_dir}",
        "--convert-to",
        target_filter,
        "--outdir",
        str(out_dir),
        str(source_path),
    ]

    try:
        process = await asyncio.create_subprocess_exec(
            *cmd,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )
        try:
            stdout, stderr = await asyncio.wait_for(
                process.communicate(), timeout=LIBREOFFICE_TIMEOUT_SECONDS
            )
        except asyncio.TimeoutError as exc:
            process.kill()
            await process.wait()
            raise ConversionError(
                "Conversion timed out. The document may be too large or complex."
            ) from exc

        if process.returncode != 0:
            logger.error(
                "LibreOffice conversion failed (rc=%s): %s",
                process.returncode,
                stderr.decode(errors="replace"),
            )
            raise ConversionError("The document could not be converted.")
    finally:
        shutil.rmtree(profile_dir, ignore_errors=True)


async def _libreoffice_convert_to(
    source_path: Path, dest_path: Path, target_filter: str, produced_extension: str
) -> Path:
    """
    Shared helper: run LibreOffice to convert source_path into
    `produced_extension` inside dest_path's directory, then move the
    result to dest_path. Used by every LibreOffice-backed conversion
    (DOCX -> PDF, spreadsheet -> PDF) to avoid duplicating the
    "find LibreOffice's output, rename to what the caller wants" logic.
    """
    out_dir = dest_path.parent
    await _run_libreoffice_convert(source_path, out_dir, target_filter)

    produced_path = out_dir / f"{source_path.stem}{produced_extension}"
    if not produced_path.exists():
        raise ConversionError("The document could not be converted.")

    if produced_path != dest_path:
        produced_path.replace(dest_path)

    return dest_path


async def convert_docx_to_pdf(source_path: Path, dest_path: Path) -> Path:
    """
    Convert a (potentially multi-page) DOCX into a PDF using headless
    LibreOffice, which faithfully renders Word styles and layout.
    """
    return await _libreoffice_convert_to(source_path, dest_path, "pdf", ".pdf")


async def convert_docx_to_image(
    source_path: Path, dest_path: Path, target_format: str
) -> list[Path]:
    """
    Convert a (potentially multi-page) DOCX to one image per page.

    Composed from the existing DOCX -> PDF (LibreOffice) and PDF -> image
    (PyMuPDF) pipelines rather than duplicating rendering logic - this
    reuses LibreOffice's own layout engine, which is the most faithful
    renderer available for Word documents, and PyMuPDF's fast rasterizer
    for the page -> image step.
    """
    if target_format.lower() not in IMAGE_FORMATS:
        raise ConversionError(f"Unsupported target image format: {target_format}")

    intermediate_pdf = source_path.with_suffix(".pdf")
    try:
        await convert_docx_to_pdf(source_path, intermediate_pdf)
        return await convert_pdf_to_image(intermediate_pdf, dest_path, target_format)
    except ConversionError:
        raise
    except Exception as exc:
        logger.exception("DOCX -> image conversion failed for %s", source_path)
        raise ConversionError(
            "This document could not be converted to an image. It may be "
            "corrupted or use an unsupported layout."
        ) from exc
    finally:
        if intermediate_pdf.exists():
            try:
                intermediate_pdf.unlink()
            except OSError:
                logger.warning("Failed to remove intermediate PDF %s", intermediate_pdf)


# Usable page width for an image embedded in a new DOCX (Letter/A4-ish
# default margins of 1 inch each side on a standard 8.5" wide page).
DOCX_IMAGE_PAGE_WIDTH_INCHES = 6.5


def _image_to_docx_sync(source_path: Path, dest_path: Path) -> None:
    with Image.open(source_path) as img:
        width_px, height_px = img.size

    document = Document()
    # Scale to fit the page width; python-docx auto-scales height to
    # preserve aspect ratio when only width is given.
    if width_px > 0:
        target_width = min(
            Inches(DOCX_IMAGE_PAGE_WIDTH_INCHES),
            Inches(width_px / 96),  # don't upscale small images past ~96 DPI equivalent
        )
    else:
        target_width = Inches(DOCX_IMAGE_PAGE_WIDTH_INCHES)

    document.add_picture(str(source_path), width=target_width)
    document.save(str(dest_path))


async def convert_image_to_docx(source_path: Path, dest_path: Path) -> Path:
    """Embed a single image into a new DOCX file, scaled to fit the page."""
    try:
        await asyncio.to_thread(_image_to_docx_sync, source_path, dest_path)
    except FileNotFoundError as exc:
        raise ConversionError("Source file could not be found.") from exc
    except Exception as exc:
        logger.exception("Image -> DOCX conversion failed for %s", source_path)
        raise ConversionError(
            "This image could not be converted to DOCX. It may be corrupted "
            "or in an unsupported format."
        ) from exc
    return dest_path


def is_supported_spreadsheet_extension(extension: str) -> bool:
    return extension.lower() in SUPPORTED_SPREADSHEET_EXTENSIONS


async def convert_spreadsheet_to_pdf(source_path: Path, dest_path: Path) -> Path:
    """
    Convert an XLS/XLSX/ODS/CSV file into a PDF using headless
    LibreOffice Calc, which reproduces the sheet's print layout (page
    breaks, print area, column widths) faithfully - no pure-Python
    library can replicate that layout engine.
    """
    return await _libreoffice_convert_to(source_path, dest_path, "pdf", ".pdf")


def _extract_tables_sync(source_path: Path) -> list[tuple[str, list[list]]]:
    """
    Extract every detected table from each PDF page.

    Returns a list of (table_name, rows) tuples, one entry per detected
    table across the whole document (a page with two tables yields two
    entries). `rows` is a list of row lists as returned by PyMuPDF's
    Table.extract(). Raises ConversionError if the PDF has no pages or
    no tables are found anywhere in it - callers should not silently
    produce an empty output file.

    Uses PyMuPDF's built-in find_tables() (no extra dependency beyond
    what's already required for PDF handling) rather than pandas/Camelot,
    keeping the dependency footprint minimal while still giving solid
    table-structure recognition on native (non-scanned) PDFs.
    """
    extracted: list[tuple[str, list[list]]] = []

    with fitz.open(source_path) as doc:
        if doc.page_count == 0:
            raise ConversionError("The PDF has no pages to convert.")

        for page_index, page in enumerate(doc):
            found = page.find_tables()
            if not found.tables:
                continue

            for table_index, table in enumerate(found.tables):
                rows = table.extract()
                if not rows:
                    continue

                name = f"Page{page_index + 1}"
                if table_index > 0:
                    name += f"_T{table_index + 1}"
                extracted.append((name, rows))

    if not extracted:
        raise ConversionError(
            "No tables were detected in this PDF, so it can't be converted "
            "to a spreadsheet."
        )

    return extracted


def _tables_to_xlsx_sync(source_path: Path, dest_path: Path) -> int:
    """Extract all tables and write them into a single XLSX workbook, one sheet each."""
    tables = _extract_tables_sync(source_path)

    workbook = openpyxl.Workbook()
    workbook.remove(workbook.active)  # remove the default blank sheet

    for name, rows in tables:
        # Excel worksheet names are capped at 31 characters
        sheet = workbook.create_sheet(title=name[:31])
        for row in rows:
            # Normalize None cells to empty string so openpyxl doesn't
            # choke on mixed types in a row.
            sheet.append(["" if cell is None else cell for cell in row])

    workbook.save(str(dest_path))
    return len(tables)


def _tables_to_csv_sync(source_path: Path, dest_path: Path) -> list[Path]:
    """
    Extract all tables and write each one to its own CSV file next to
    dest_path. A single table is written directly to dest_path; multiple
    tables get dest_path's stem suffixed per table (mirroring how
    multi-page PDF -> image conversion names its output files).

    CSV has no concept of multiple sheets, and headless LibreOffice's
    CSV export only ever emits a workbook's first sheet - routing
    multi-table PDFs through it would silently drop every table after
    the first, so this writes CSV directly instead.
    """
    tables = _extract_tables_sync(source_path)

    output_paths: list[Path] = []
    multi_table = len(tables) > 1
    for name, rows in tables:
        if multi_table:
            out_path = dest_path.with_name(f"{dest_path.stem}_{name}{dest_path.suffix}")
        else:
            out_path = dest_path

        with open(out_path, "w", newline="", encoding="utf-8-sig") as fh:
            writer = csv.writer(fh)
            for row in rows:
                writer.writerow(["" if cell is None else cell for cell in row])

        output_paths.append(out_path)

    return output_paths


async def convert_pdf_to_spreadsheet(
    source_path: Path, dest_path: Path, target_format: str
) -> list[Path]:
    """
    Convert a PDF into one or more spreadsheet files by extracting each
    page's detected table(s) automatically.

    - CSV: each detected table becomes its own .csv file (written
      directly; see module docstring for why LibreOffice is not used
      here). Returns one path per table.
    - XLSX: all tables go into a single workbook, one sheet per table.
      Returns a single-element list.
    - XLS/ODS: same as XLSX, then converted to the final format via the
      LibreOffice pipeline used elsewhere. Returns a single-element list.

    PDFs have no cell/formula structure, so this preserves the
    underlying tabular data faithfully; there is no original spreadsheet
    "formatting" to recover, so none is invented.
    """
    target_format = target_format.lower()
    if target_format not in SUPPORTED_SPREADSHEET_EXTENSIONS:
        raise ConversionError(f"Unsupported target spreadsheet format: {target_format}")

    try:
        if target_format == ".csv":
            return await asyncio.to_thread(_tables_to_csv_sync, source_path, dest_path)

        if target_format == ".xlsx":
            await asyncio.to_thread(_tables_to_xlsx_sync, source_path, dest_path)
            return [dest_path]

        # .xls / .ods: build an intermediate XLSX, then let LibreOffice
        # convert that to the final format.
        intermediate_xlsx = source_path.with_suffix(".xlsx")
        try:
            sheet_count = await asyncio.to_thread(
                _tables_to_xlsx_sync, source_path, intermediate_xlsx
            )
            logger.info(
                "Extracted %d table sheet(s) from %s -> %s",
                sheet_count,
                source_path,
                intermediate_xlsx,
            )
            lo_filter = SPREADSHEET_LIBREOFFICE_FILTERS[target_format]
            result = await _libreoffice_convert_to(
                intermediate_xlsx, dest_path, lo_filter, target_format
            )
            return [result]
        finally:
            if intermediate_xlsx.exists():
                try:
                    intermediate_xlsx.unlink()
                except OSError:
                    logger.warning(
                        "Failed to remove intermediate XLSX %s", intermediate_xlsx
                    )
    except ConversionError:
        raise
    except Exception as exc:
        logger.exception("PDF -> spreadsheet conversion failed for %s", source_path)
        raise ConversionError(
            "This PDF could not be converted to a spreadsheet. It may be "
            "corrupted, scanned/image-only, or contain no detectable tables."
        ) from exc
