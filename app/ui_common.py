"""Thème visuel et helpers d'interface (CustomTkinter)."""
from __future__ import annotations

import ctypes
import os
import sys
from functools import lru_cache
from pathlib import Path

import customtkinter as ctk
from PIL import Image

from . import paths

# Palette « Beyond Depth » : nuit profonde, or et turquoise.
BG = "#050912"
SIDEBAR = "#081120"
CARD = "#0b1527"
CARD_HOVER = "#0f1c33"
BORDER = "#1c2f4c"
TEXT = "#f3f7ff"
MUTED = "#94a8c5"
DIM = "#647896"
GOLD = "#f2b84b"
GOLD_HOVER = "#ffca66"
GOLD_DARK = "#3a2c12"
TEAL = "#2dd4bf"
TEAL_DARK = "#0d2b2a"
GREEN = "#34d399"
GREEN_DARK = "#0d2a22"
RED = "#f87171"
RED_DARK = "#321418"
BLUE = "#60a5fa"

FONT_UI = "Segoe UI"
FONT_DISPLAY = "Bahnschrift"


def setup_dpi() -> None:
    if os.name == "nt":
        try:
            ctypes.windll.shcore.SetProcessDpiAwareness(1)
        except Exception:  # noqa: BLE001
            pass


def font(size: int, weight: str = "normal", family: str = FONT_UI) -> ctk.CTkFont:
    return ctk.CTkFont(family=family, size=size, weight=weight)


@lru_cache(maxsize=16)
def _pil(path_str: str):
    return Image.open(path_str).convert("RGBA")


def ctk_image(rel: str, size: tuple[int, int] | None = None) -> ctk.CTkImage:
    p = paths.resource_path(rel)
    im = _pil(str(p))
    return ctk.CTkImage(light_image=im, dark_image=im, size=size or im.size)


def center_window(win, width: int, height: int) -> None:
    win.update_idletasks()
    sw = win.winfo_screenwidth()
    sh = win.winfo_screenheight()
    x = max(0, (sw - width) // 2)
    y = max(0, (sh - height) // 2 - 20)
    win.geometry(f"{width}x{height}+{x}+{y}")


def set_window_icon(win) -> None:
    try:
        ico = paths.resource_path("assets/icon.ico")
        if ico.is_file():
            win.iconbitmap(str(ico))
    except Exception:  # noqa: BLE001
        pass


def shorten(text: str, max_len: int = 48) -> str:
    text = " ".join(str(text).split())
    if len(text) <= max_len:
        return text
    return text[: max_len - 1].rstrip() + "…"


def human_size(n: float) -> str:
    if n >= 1024 ** 3:
        return f"{n / 1024 ** 3:.1f} Go"
    if n >= 1024 ** 2:
        return f"{n / 1024 ** 2:.0f} Mo"
    if n >= 1024:
        return f"{n / 1024:.0f} Ko"
    return f"{int(n)} o"
