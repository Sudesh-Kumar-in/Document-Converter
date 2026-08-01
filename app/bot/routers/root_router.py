"""
Aggregates all feature routers into a single root router.

Order matters: more specific routers (commands, file uploads, callbacks)
must be included before the catch-all fallback router.
"""
from __future__ import annotations

from aiogram import Router

from app.bot.handlers import conversion, fallback, file_upload, my_files, ocr, pdf_tools, start


def get_root_router() -> Router:
    root = Router(name="root")
    root.include_router(start.router)
    root.include_router(my_files.router)
    root.include_router(conversion.router)
    root.include_router(ocr.router)
    root.include_router(pdf_tools.router)
    root.include_router(file_upload.router)
    root.include_router(fallback.router)  # must stay last
    return root
