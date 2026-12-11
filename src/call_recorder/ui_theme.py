"""Общая тёмная тема Tk: ttk-стили, системный заголовок и скругления Windows 11."""
from __future__ import annotations

import contextlib
import ctypes
import logging
import tkinter as tk
from ctypes import wintypes
from tkinter import ttk

log = logging.getLogger("ui")
BG, CARD, TEXT, MUTED, ACCENT, BORDER = "#0f172a", "#1e293b", "#f1f5f9", "#94a3b8", "#10b981", "#334155"
FONT = ("Segoe UI", 10)
FONT_SPEC = "{Segoe UI} 10"


def enable_high_dpi() -> None:
    """Вызывать до создания первого Tk-корня, иначе Windows растянет окно как bitmap."""
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(2)
    except (AttributeError, OSError):
        log.debug("High DPI уже настроен или недоступен")


def apply_theme(root: tk.Misc) -> ttk.Style:
    """Единый ttk-стиль; вызывается в том потоке, где создан Tk-корень."""
    style = ttk.Style(root)
    with contextlib.suppress(tk.TclError):
        style.theme_use("clam")
    root.option_add("*Font", FONT_SPEC)
    style.configure(".", background=BG, foreground=TEXT, fieldbackground=CARD, font=FONT_SPEC)
    style.configure("TFrame", background=BG)
    style.configure("Card.TFrame", background=CARD)
    style.configure("TLabel", background=BG, foreground=TEXT, font=FONT_SPEC)
    style.configure("Muted.TLabel", background=BG, foreground=MUTED, font="{Segoe UI} 9")
    style.configure("Card.TLabel", background=CARD, foreground=TEXT, font=FONT_SPEC)
    style.configure("TButton", background=CARD, foreground=TEXT, borderwidth=0, padding=(12, 6), font=FONT_SPEC)
    style.map("TButton", background=[("active", BORDER), ("pressed", ACCENT)],
              foreground=[("disabled", MUTED)])
    style.configure("Accent.TButton", background=ACCENT, foreground=BG, borderwidth=0,
                    padding=(12, 6), font=FONT_SPEC)
    style.map("Accent.TButton", background=[("active", "#059669"), ("pressed", "#047857")])
    return style


def enable_window_effects(window: tk.Misc) -> None:
    """Тёмный заголовок и скруглённые углы на Windows 11; на Windows 10 молча пропускается."""
    try:
        window.update_idletasks()
        hwnd = ctypes.windll.user32.GetParent(window.winfo_id()) or window.winfo_id()
        dwm = ctypes.windll.dwmapi
        dark, rounded = ctypes.c_int(1), ctypes.c_int(2)
        dwm.DwmSetWindowAttribute(wintypes.HWND(hwnd), 20, ctypes.byref(dark), ctypes.sizeof(dark))
        dwm.DwmSetWindowAttribute(wintypes.HWND(hwnd), 33, ctypes.byref(rounded), ctypes.sizeof(rounded))
    except (AttributeError, OSError):
        log.debug("эффекты окна недоступны")
