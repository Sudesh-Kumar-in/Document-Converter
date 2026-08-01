"""Small formatting helpers used across handlers."""
from __future__ import annotations


def human_readable_size(num_bytes: int | None) -> str:
    """Convert a byte count into a human readable string, e.g. '3.2 MB'."""
    if num_bytes is None:
        return "unknown size"
    size = float(num_bytes)
    for unit in ("B", "KB", "MB", "GB"):
        if size < 1024:
            return f"{size:.1f} {unit}" if unit != "B" else f"{int(size)} {unit}"
        size /= 1024
    return f"{size:.1f} TB"
