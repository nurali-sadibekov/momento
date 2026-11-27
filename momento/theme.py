"""Visual language: colours and the Inter type scale (Regular + SemiBold, three sizes)."""

from __future__ import annotations

import contextlib
import sys
import tkinter as tk
from pathlib import Path
from tkinter import font as tkfont

import customtkinter as ctk

FONT_DIR = Path(__file__).parent / "assets" / "fonts"

# The whole app uses exactly these three sizes.
SIZE_SMALL, SIZE_BODY, SIZE_TITLE = 12, 14, 28

BG = "#0e0f12"
CARD = "#17191e"
FIELD = "#1f2229"
HOVER = "#272b33"
TEXT = "#f2f3f5"
MUTED = "#80858f"
ACCENT = "#6c7bff"
ACCENT_HOVER = "#8290ff"
DANGER = "#ff6b6b"

_REGULAR = "Inter"
_SEMIBOLD = "Inter SemiBold"
_FALLBACK = "Segoe UI" if sys.platform == "win32" else "Helvetica"


def _load_font_files() -> None:
    for name in ("Inter-Regular.ttf", "Inter-SemiBold.ttf"):
        path = FONT_DIR / name
        if path.is_file():
            with contextlib.suppress(Exception):  # a missing font must never stop the app
                ctk.FontManager.load_font(str(path))


def _available(root: tk.Misc, family: str) -> bool:
    return tkfont.Font(root=root, family=family, size=SIZE_BODY).actual("family").lower() == family.lower()


class Fonts:
    """Lazily built CTk fonts; falls back to a system face if Inter cannot load."""

    def __init__(self, root: tk.Misc) -> None:
        _load_font_files()
        regular = _REGULAR if _available(root, _REGULAR) else _FALLBACK
        if _available(root, _SEMIBOLD):
            semibold, bold_weight = _SEMIBOLD, "normal"
        else:
            semibold, bold_weight = regular, "bold"
        self.title = ctk.CTkFont(family=semibold, size=SIZE_TITLE, weight=bold_weight)
        self.strong = ctk.CTkFont(family=semibold, size=SIZE_BODY, weight=bold_weight)
        self.body = ctk.CTkFont(family=regular, size=SIZE_BODY)
        self.small = ctk.CTkFont(family=regular, size=SIZE_SMALL)
