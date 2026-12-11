"""Палитра, шрифты CustomTkinter, единый UI-поток и геометрия рабочего стола Windows."""
from __future__ import annotations

import contextlib
import ctypes
import gc
import logging
import tkinter as tk
from ctypes import wintypes
from tkinter import font as tkfont

import customtkinter as ctk

log = logging.getLogger("ui")

# Цвет-ключ прозрачности: им закрашиваются углы вне скруглённой карточки
KEY = "#010203"
PANEL = "#212121"
SURFACE = "#2a2a2a"
SURFACE_HOVER = "#333333"
TEXT = "#ececec"
MUTED = "#9b9b9b"
FAINT = "#6f6f6f"
ACCENT = "#c4b5fd"
ACCENT_HOVER = "#ddd6fe"
ACCENT_TEXT = "#1b1325"
ACCENT_DIM = "#7c6ba8"
DIVIDER = "#2f2f2f"
CORNER = 20

ICON_PAUSE = "\ue769"
ICON_PLAY = "\ue768"
ICON_STOP = "\ue71a"
ICON_COPY = "\ue8c8"
ICON_CHECK = "\ue73e"
ICON_CLOSE = "\ue8bb"


class _RECT(ctypes.Structure):
    _fields_ = [("left", ctypes.c_long), ("top", ctypes.c_long),
                ("right", ctypes.c_long), ("bottom", ctypes.c_long)]


class _MONITORINFO(ctypes.Structure):
    _fields_ = [("cbSize", wintypes.DWORD), ("rcMonitor", _RECT),
                ("rcWork", _RECT), ("dwFlags", wintypes.DWORD)]


def enable_high_dpi() -> None:
    """Вызывать до создания первого Tk-корня, иначе Windows растянет окно как bitmap."""
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(2)
    except (AttributeError, OSError):
        log.debug("High DPI уже настроен или недоступен")


def setup_theme() -> None:
    """Тёмный режим CustomTkinter; повторный вызов безопасен."""
    ctk.set_appearance_mode("dark")


def ui_font(parent: tk.Misc, size: int, weight: str = "normal") -> ctk.CTkFont:
    family = "Segoe UI Variable Text" if "Segoe UI Variable Text" in tkfont.families(parent) else "Segoe UI"
    return ctk.CTkFont(family=family, size=size, weight=weight)


def icon_font(parent: tk.Misc, size: int) -> ctk.CTkFont:
    families = set(tkfont.families(parent))
    if "Segoe Fluent Icons" in families:
        family = "Segoe Fluent Icons"
    elif "Segoe MDL2 Assets" in families:
        family = "Segoe MDL2 Assets"
    else:
        family = "Segoe UI Symbol"
    return ctk.CTkFont(family=family, size=size)


def release_ctk(root: tk.Misc) -> None:
    """Убирает глобальные ссылки CustomTkinter на окно и собирает Tcl-объекты в потоке окна."""
    from customtkinter.windows.widgets.appearance_mode import AppearanceModeTracker
    from customtkinter.windows.widgets.scaling import ScalingTracker

    def belongs(callback: object) -> bool:
        owner = getattr(callback, "__self__", None)
        while owner is not None:
            if owner is root:
                return True
            owner = getattr(owner, "master", None)
        return False

    AppearanceModeTracker.callback_list = [cb for cb in AppearanceModeTracker.callback_list if not belongs(cb)]
    AppearanceModeTracker.app_list = [app for app in AppearanceModeTracker.app_list if app is not root]
    AppearanceModeTracker.update_loop_running = bool(AppearanceModeTracker.app_list)
    windows = set(ScalingTracker.window_widgets_dict) | set(ScalingTracker.window_dpi_scaling_dict)
    for window in windows:
        if window is root or getattr(window, "master", None) is root:
            ScalingTracker.window_widgets_dict.pop(window, None)
            ScalingTracker.window_dpi_scaling_dict.pop(window, None)
    ScalingTracker.update_loop_running = bool(ScalingTracker.window_widgets_dict)
    gc.collect()


def work_area_at(x: int, y: int) -> tuple[int, int, int, int]:
    """Рабочая область монитора под точкой (без панели задач), в физических пикселях."""
    try:
        monitor = ctypes.windll.user32.MonitorFromPoint(wintypes.POINT(x, y), 2)
        info = _MONITORINFO()
        info.cbSize = ctypes.sizeof(_MONITORINFO)
        if ctypes.windll.user32.GetMonitorInfoW(monitor, ctypes.byref(info)):
            area = info.rcWork
            return area.left, area.top, area.right, area.bottom
    except (AttributeError, OSError) as exc:
        log.debug("рабочая область монитора недоступна: %s", exc)
    with contextlib.suppress(AttributeError, OSError):
        width = ctypes.windll.user32.GetSystemMetrics(0)
        height = ctypes.windll.user32.GetSystemMetrics(1)
        return 0, 0, width, height
    return 0, 0, 1920, 1080
