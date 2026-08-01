"""Inline keyboard for the OCR feature: language selection."""
from __future__ import annotations

from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup
from aiogram.utils.keyboard import InlineKeyboardBuilder

# Language choices offered for OCR. Each entry is (button label, list of
# UI language keys matching app.utils.ocr.SUPPORTED_OCR_LANGUAGES).
# Single languages plus a couple of common combinations - kept as fixed
# buttons rather than a full multi-select UI, since callback_data has no
# session/state store to build on top of in this bot.
OCR_LANGUAGE_OPTIONS: list[tuple[str, list[str]]] = [
    ("English", ["english"]),
    ("Hindi", ["hindi"]),
    ("Urdu", ["urdu"]),
    ("Arabic", ["arabic"]),
    ("Eng + Hindi", ["english", "hindi"]),
    ("Eng + Urdu", ["english", "urdu"]),
    ("Eng + Arabic", ["english", "arabic"]),
    ("All 4 languages", ["english", "hindi", "urdu", "arabic"]),
]

# Short codes used inside callback_data (keeps it well under Telegram's
# 64-byte limit even for the "all 4" combination).
_LANGUAGE_SHORT_CODES: dict[str, str] = {
    "english": "en",
    "hindi": "hi",
    "urdu": "ur",
    "arabic": "ar",
}
_SHORT_CODE_TO_LANGUAGE: dict[str, str] = {v: k for k, v in _LANGUAGE_SHORT_CODES.items()}


class OcrCallback:
    START_PREFIX = "ocr:start:"  # + file_db_id (shows the language picker)
    RUN_PREFIX = "ocr:run:"  # + short_codes(+-joined) + ':' + file_db_id


def encode_languages(language_keys: list[str]) -> str:
    return "+".join(_LANGUAGE_SHORT_CODES[key] for key in language_keys)


def decode_languages(encoded: str) -> list[str]:
    return [_SHORT_CODE_TO_LANGUAGE[code] for code in encoded.split("+") if code in _SHORT_CODE_TO_LANGUAGE]


def ocr_language_keyboard(file_db_id: int) -> InlineKeyboardMarkup:
    """Shown after tapping 'Run OCR': pick the language(s) to recognize."""
    builder = InlineKeyboardBuilder()
    buttons = [
        InlineKeyboardButton(
            text=label,
            callback_data=f"{OcrCallback.RUN_PREFIX}{encode_languages(keys)}:{file_db_id}",
        )
        for label, keys in OCR_LANGUAGE_OPTIONS
    ]
    builder.row(*buttons, width=2)
    return builder.as_markup()
