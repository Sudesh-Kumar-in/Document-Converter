"""FSM states for PDF tool flows that need free-text follow-up input."""
from __future__ import annotations

from aiogram.fsm.state import State, StatesGroup


class PdfToolStates(StatesGroup):
    waiting_for_split_range = State()
    waiting_for_rotate_range = State()
    waiting_for_protect_password = State()
    waiting_for_unlock_password = State()
    collecting_merge_files = State()
