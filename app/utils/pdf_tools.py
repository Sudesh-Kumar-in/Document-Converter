"""
PDF utility toolbox: merge, split, rotate, compress, password protect,
unlock, extract images, extract text.

Everything here is built on PyMuPDF (fitz), already a dependency for
the rest of this project's PDF handling - no new dependency was needed
for any of these eight operations.

All functions are synchronous internally (PyMuPDF has no async API) but
are exposed as async wrappers via asyncio.to_thread(), consistent with
the rest of the conversion engine, so a heavy operation on one user's
PDF never blocks the event loop for everyone else.
"""
from __future__ import annotations

import asyncio
import logging
from pathlib import Path

import fitz  # PyMuPDF

logger = logging.getLogger(__name__)


class PdfToolError(Exception):
    """Raised when a PDF operation fails for a recoverable, user-facing reason."""


# ---------------------------------------------------------------- merge

def _merge_sync(source_paths: list[Path], dest_path: Path) -> int:
    if len(source_paths) < 2:
        raise PdfToolError("Please provide at least two PDFs to merge.")

    merged = fitz.open()
    try:
        for path in source_paths:
            with fitz.open(path) as doc:
                if doc.needs_pass:
                    raise PdfToolError(
                        f"'{path.name}' is password-protected. Unlock it first, then merge."
                    )
                merged.insert_pdf(doc)
        if merged.page_count == 0:
            raise PdfToolError("The merged PDF would have no pages.")
        merged.save(str(dest_path), garbage=3, deflate=True)
    finally:
        merged.close()
    return merged.page_count


async def merge_pdfs(source_paths: list[Path], dest_path: Path) -> Path:
    """Merge multiple PDFs, in the given order, into a single PDF."""
    try:
        page_count = await asyncio.to_thread(_merge_sync, source_paths, dest_path)
    except PdfToolError:
        raise
    except Exception as exc:
        logger.exception("PDF merge failed for %s", source_paths)
        raise PdfToolError(
            "These PDFs could not be merged. One of them may be corrupted."
        ) from exc
    logger.info("Merged %d PDFs (%d pages) -> %s", len(source_paths), page_count, dest_path)
    return dest_path


# ---------------------------------------------------------------- split

def _parse_page_ranges(spec: str, page_count: int) -> list[tuple[int, int]]:
    """
    Parse a 1-indexed, comma-separated page range spec like "1-3,5,7-9"
    into a list of 0-indexed (from_page, to_page) tuples, inclusive.
    """
    ranges: list[tuple[int, int]] = []
    for part in spec.split(","):
        part = part.strip()
        if not part:
            continue
        if "-" in part:
            start_str, _, end_str = part.partition("-")
            try:
                start, end = int(start_str), int(end_str)
            except ValueError as exc:
                raise PdfToolError(f"Invalid page range: '{part}'") from exc
        else:
            try:
                start = end = int(part)
            except ValueError as exc:
                raise PdfToolError(f"Invalid page number: '{part}'") from exc

        if start < 1 or end < start:
            raise PdfToolError(f"Invalid page range: '{part}'")
        if end > page_count:
            raise PdfToolError(
                f"Page range '{part}' goes beyond this PDF's {page_count} page(s)."
            )
        ranges.append((start - 1, end - 1))

    if not ranges:
        raise PdfToolError("No valid page ranges were provided.")
    return ranges


def _split_sync(source_path: Path, dest_dir: Path, dest_stem: str, spec: str | None) -> list[Path]:
    with fitz.open(source_path) as doc:
        if doc.needs_pass:
            raise PdfToolError("This PDF is password-protected. Unlock it first, then split.")
        page_count = doc.page_count
        if page_count == 0:
            raise PdfToolError("The PDF has no pages to split.")

        output_paths: list[Path] = []

        if spec is None:
            # Default: split into one file per page.
            for i in range(page_count):
                out = fitz.open()
                out.insert_pdf(doc, from_page=i, to_page=i)
                out_path = dest_dir / f"{dest_stem}_page{i + 1}.pdf"
                out.save(str(out_path), garbage=3, deflate=True)
                out.close()
                output_paths.append(out_path)
        else:
            ranges = _parse_page_ranges(spec, page_count)
            for idx, (start, end) in enumerate(ranges, start=1):
                out = fitz.open()
                out.insert_pdf(doc, from_page=start, to_page=end)
                label = f"{start + 1}-{end + 1}" if end > start else f"{start + 1}"
                out_path = dest_dir / f"{dest_stem}_p{label}.pdf"
                out.save(str(out_path), garbage=3, deflate=True)
                out.close()
                output_paths.append(out_path)

    return output_paths


async def split_pdf(
    source_path: Path, dest_dir: Path, dest_stem: str, page_ranges: str | None = None
) -> list[Path]:
    """
    Split a PDF. If page_ranges is None, splits into one file per page.
    Otherwise page_ranges is a 1-indexed spec like "1-3,5,7-9" and each
    range becomes its own output file.
    """
    try:
        return await asyncio.to_thread(_split_sync, source_path, dest_dir, dest_stem, page_ranges)
    except PdfToolError:
        raise
    except Exception as exc:
        logger.exception("PDF split failed for %s", source_path)
        raise PdfToolError(
            "This PDF could not be split. It may be corrupted or password-protected."
        ) from exc


# --------------------------------------------------------------- rotate

VALID_ROTATIONS = {90, 180, 270, -90}


def _rotate_sync(source_path: Path, dest_path: Path, degrees: int, page_spec: str | None) -> int:
    if degrees not in VALID_ROTATIONS:
        raise PdfToolError("Rotation must be 90, 180, or 270 degrees.")

    with fitz.open(source_path) as doc:
        if doc.needs_pass:
            raise PdfToolError("This PDF is password-protected. Unlock it first, then rotate.")
        page_count = doc.page_count
        if page_count == 0:
            raise PdfToolError("The PDF has no pages to rotate.")

        if page_spec is None:
            target_pages = range(page_count)
        else:
            ranges = _parse_page_ranges(page_spec, page_count)
            target_pages = sorted({p for start, end in ranges for p in range(start, end + 1)})

        for page_index in target_pages:
            page = doc.load_page(page_index)
            new_rotation = (page.rotation + degrees) % 360
            page.set_rotation(new_rotation)

        doc.save(str(dest_path), garbage=3, deflate=True)

    return len(list(target_pages)) if page_spec else page_count


async def rotate_pdf(
    source_path: Path, dest_path: Path, degrees: int, page_spec: str | None = None
) -> Path:
    """Rotate all pages (or a subset given by page_spec) by degrees (90/180/270)."""
    try:
        await asyncio.to_thread(_rotate_sync, source_path, dest_path, degrees, page_spec)
    except PdfToolError:
        raise
    except Exception as exc:
        logger.exception("PDF rotate failed for %s", source_path)
        raise PdfToolError(
            "This PDF could not be rotated. It may be corrupted or password-protected."
        ) from exc
    return dest_path


# ------------------------------------------------------------- compress

# JPEG re-encode quality for the "aggressive" compression mode. 80 is a
# common sweet spot: substantial size reduction with modest visible
# quality loss for photographic content.
COMPRESS_JPEG_QUALITY = 80
# Images above this width/height (px) get downsampled in aggressive mode.
COMPRESS_MAX_IMAGE_DIMENSION = 1600


def _compress_lossless_sync(source_path: Path, dest_path: Path) -> None:
    with fitz.open(source_path) as doc:
        if doc.needs_pass:
            raise PdfToolError("This PDF is password-protected. Unlock it first, then compress.")
        doc.save(
            str(dest_path),
            garbage=4,
            deflate=True,
            clean=True,
            use_objstms=True,
        )


def _compress_aggressive_sync(source_path: Path, dest_path: Path) -> None:
    with fitz.open(source_path) as doc:
        if doc.needs_pass:
            raise PdfToolError("This PDF is password-protected. Unlock it first, then compress.")

        for page in doc:
            for img in page.get_images(full=True):
                xref = img[0]
                try:
                    pix = fitz.Pixmap(doc, xref)
                    # Drop alpha and convert CMYK/other colorspaces to RGB,
                    # since JPEG re-encoding needs a plain RGB/GRAY pixmap.
                    if pix.alpha or pix.colorspace is None or pix.colorspace.n > 3:
                        pix = fitz.Pixmap(fitz.csRGB, pix)

                    # shrink(n) halves both dimensions per unit of n (a
                    # documented, version-stable Pixmap method - unlike
                    # the Pixmap(pix, width, height, clip) resize
                    # constructor, which has had breaking signature
                    # changes across PyMuPDF versions). Shrink repeatedly
                    # until under the target dimension.
                    while max(pix.width, pix.height) > COMPRESS_MAX_IMAGE_DIMENSION:
                        if min(pix.width, pix.height) <= 1:
                            break  # avoid shrinking to nothing on extreme aspect ratios
                        pix.shrink(1)

                    jpg_bytes = pix.tobytes("jpg", jpg_quality=COMPRESS_JPEG_QUALITY)
                    new_pix = fitz.Pixmap(jpg_bytes)
                    page.replace_image(xref, pixmap=new_pix)
                except Exception:
                    # Skip images PyMuPDF can't safely re-encode (unusual
                    # colorspaces, masks, etc.) rather than failing the
                    # whole document over one problematic image.
                    logger.warning(
                        "Skipping image xref=%s on page %s during compression",
                        xref,
                        page.number,
                        exc_info=True,
                    )
                    continue

        doc.save(str(dest_path), garbage=4, deflate=True, clean=True, use_objstms=True)


async def compress_pdf(source_path: Path, dest_path: Path, aggressive: bool = False) -> Path:
    """
    Compress a PDF.

    aggressive=False (default): lossless - garbage-collects unused
    objects and deflate-compresses streams. Always safe, works on any
    PDF, but won't shrink image-heavy files much.

    aggressive=True: also downsamples and JPEG-recompresses embedded
    images above COMPRESS_MAX_IMAGE_DIMENSION. Meaningfully smaller for
    image-heavy PDFs, at some image quality cost. Images that can't be
    safely re-encoded are left untouched rather than failing the job.
    """
    try:
        if aggressive:
            await asyncio.to_thread(_compress_aggressive_sync, source_path, dest_path)
        else:
            await asyncio.to_thread(_compress_lossless_sync, source_path, dest_path)
    except PdfToolError:
        raise
    except Exception as exc:
        logger.exception("PDF compression failed for %s", source_path)
        raise PdfToolError(
            "This PDF could not be compressed. It may be corrupted or password-protected."
        ) from exc

    original_size = source_path.stat().st_size
    new_size = dest_path.stat().st_size
    logger.info(
        "Compressed %s: %d -> %d bytes (%.1f%% of original)",
        source_path,
        original_size,
        new_size,
        100 * new_size / original_size if original_size else 0,
    )
    return dest_path


# --------------------------------------------------------- password protect

def _protect_sync(source_path: Path, dest_path: Path, password: str) -> None:
    with fitz.open(source_path) as doc:
        if doc.needs_pass:
            raise PdfToolError("This PDF is already password-protected.")
        doc.save(
            str(dest_path),
            encryption=fitz.PDF_ENCRYPT_AES_256,
            owner_pw=password,
            user_pw=password,
            permissions=int(
                fitz.PDF_PERM_ACCESSIBILITY
                | fitz.PDF_PERM_PRINT
                | fitz.PDF_PERM_COPY
                | fitz.PDF_PERM_ANNOTATE
            ),
        )


async def protect_pdf(source_path: Path, dest_path: Path, password: str) -> Path:
    """Add password protection (AES-256) to a PDF. Same password is used for owner and user."""
    if not password:
        raise PdfToolError("Please provide a password.")
    try:
        await asyncio.to_thread(_protect_sync, source_path, dest_path, password)
    except PdfToolError:
        raise
    except Exception as exc:
        logger.exception("PDF password protection failed for %s", source_path)
        raise PdfToolError("This PDF could not be password-protected.") from exc
    return dest_path


# ---------------------------------------------------------------- unlock

def _unlock_sync(source_path: Path, dest_path: Path, password: str) -> None:
    doc = fitz.open(source_path)
    try:
        if not doc.needs_pass:
            raise PdfToolError("This PDF is not password-protected.")
        if not doc.authenticate(password):
            raise PdfToolError("Incorrect password.")
        # Saving with no encryption parameters removes the encryption.
        doc.save(str(dest_path), garbage=3, deflate=True, encryption=fitz.PDF_ENCRYPT_NONE)
    finally:
        doc.close()


async def unlock_pdf(source_path: Path, dest_path: Path, password: str) -> Path:
    """Remove password protection from a PDF, given the correct password."""
    if not password:
        raise PdfToolError("Please provide the PDF's password.")
    try:
        await asyncio.to_thread(_unlock_sync, source_path, dest_path, password)
    except PdfToolError:
        raise
    except Exception as exc:
        logger.exception("PDF unlock failed for %s", source_path)
        raise PdfToolError("This PDF could not be unlocked.") from exc
    return dest_path


# --------------------------------------------------------- extract images

def _extract_images_sync(source_path: Path, dest_dir: Path, dest_stem: str) -> list[Path]:
    with fitz.open(source_path) as doc:
        if doc.needs_pass:
            raise PdfToolError(
                "This PDF is password-protected. Unlock it first, then extract images."
            )

        output_paths: list[Path] = []
        seen_xrefs: set[int] = set()

        for page_index, page in enumerate(doc):
            for img in page.get_images(full=True):
                xref = img[0]
                if xref in seen_xrefs:
                    continue  # same image reused on multiple pages - only extract once
                seen_xrefs.add(xref)

                try:
                    base_image = doc.extract_image(xref)
                except Exception:
                    logger.warning(
                        "Failed to extract image xref=%s on page %s", xref, page_index,
                        exc_info=True,
                    )
                    continue

                ext = base_image.get("ext", "png")
                out_path = dest_dir / f"{dest_stem}_p{page_index + 1}_img{xref}.{ext}"
                out_path.write_bytes(base_image["image"])
                output_paths.append(out_path)

    if not output_paths:
        raise PdfToolError("No images were found in this PDF.")
    return output_paths


async def extract_images(source_path: Path, dest_dir: Path, dest_stem: str) -> list[Path]:
    """Extract every embedded image from a PDF as separate image files."""
    try:
        return await asyncio.to_thread(_extract_images_sync, source_path, dest_dir, dest_stem)
    except PdfToolError:
        raise
    except Exception as exc:
        logger.exception("PDF image extraction failed for %s", source_path)
        raise PdfToolError(
            "Images could not be extracted from this PDF. It may be corrupted or password-protected."
        ) from exc


# ----------------------------------------------------------- extract text

def _extract_text_sync(source_path: Path, dest_path: Path) -> int:
    with fitz.open(source_path) as doc:
        if doc.needs_pass:
            raise PdfToolError(
                "This PDF is password-protected. Unlock it first, then extract text."
            )
        page_count = doc.page_count
        if page_count == 0:
            raise PdfToolError("The PDF has no pages.")

        with open(dest_path, "w", encoding="utf-8") as fh:
            for page_index, page in enumerate(doc):
                text = page.get_text("text")
                fh.write(f"--- Page {page_index + 1} ---\n")
                fh.write(text)
                if not text.endswith("\n"):
                    fh.write("\n")
                fh.write("\n")

    return page_count


async def extract_text(source_path: Path, dest_path: Path) -> Path:
    """Extract all text from a PDF into a single plain-text file, page by page."""
    try:
        await asyncio.to_thread(_extract_text_sync, source_path, dest_path)
    except PdfToolError:
        raise
    except Exception as exc:
        logger.exception("PDF text extraction failed for %s", source_path)
        raise PdfToolError(
            "Text could not be extracted from this PDF. It may be corrupted or password-protected."
        ) from exc
    return dest_path
