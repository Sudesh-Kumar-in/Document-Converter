"""
Temporary storage manager.

Handles downloading files from Telegram into a local temp directory,
naming them safely, and cleaning them up afterward. This module never
converts file contents - it only stores/retrieves raw bytes.
"""
from __future__ import annotations

import logging
import time
import uuid
from pathlib import Path

from aiogram import Bot

from app.core.config import settings
from app.utils.file_detection import DetectedFile

logger = logging.getLogger(__name__)


class TempStorage:
    """Manages the on-disk temporary storage directory for uploaded files."""

    def __init__(self, base_path: str | Path | None = None) -> None:
        self.base_path = Path(base_path) if base_path else settings.tmp_storage_full_path
        self.base_path.mkdir(parents=True, exist_ok=True)

    def _build_path(self, user_id: int, detected: DetectedFile) -> Path:
        safe_unique_id = detected.file_unique_id.replace("/", "_")
        filename = f"{user_id}_{safe_unique_id}_{uuid.uuid4().hex[:8]}{detected.extension}"
        return self.base_path / filename

    async def save(self, bot: Bot, user_id: int, detected: DetectedFile) -> Path:
        """
        Download a Telegram file to local temp storage.
        Returns the local path on success. Raises on failure (caller handles).
        """
        destination = self._build_path(user_id, detected)
        file_info = await bot.get_file(detected.file_id)

        if file_info.file_size and file_info.file_size > settings.max_file_size_bytes:
            raise FileSizeExceededError(
                f"File size {file_info.file_size} exceeds limit of "
                f"{settings.max_file_size_bytes} bytes"
            )

        await bot.download_file(file_info.file_path, destination=destination)
        logger.info(
            "Saved file for user %s -> %s (%s bytes)",
            user_id,
            destination,
            detected.file_size or "unknown",
        )
        return destination

    def cleanup_file(self, path: str | Path) -> None:
        """Delete a single temp file if it exists."""
        p = Path(path)
        try:
            if p.exists():
                p.unlink()
                logger.debug("Cleaned up temp file %s", p)
        except OSError as exc:
            logger.warning("Failed to clean up temp file %s: %s", p, exc)

    def cleanup_old_files(self, max_age_seconds: int = 24 * 3600) -> int:
        """Remove temp files older than max_age_seconds. Returns count removed."""
        removed = 0
        now = time.time()
        for item in self.base_path.glob("*"):
            if item.name == ".gitkeep" or not item.is_file():
                continue
            try:
                if now - item.stat().st_mtime > max_age_seconds:
                    item.unlink()
                    removed += 1
            except OSError as exc:
                logger.warning("Failed to remove old temp file %s: %s", item, exc)
        if removed:
            logger.info("Cleaned up %d old temp file(s)", removed)
        return removed


class FileSizeExceededError(Exception):
    """Raised when a file exceeds the configured maximum size."""


temp_storage = TempStorage()
