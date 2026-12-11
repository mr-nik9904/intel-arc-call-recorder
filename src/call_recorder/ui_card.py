"""Безрамочная карточка CustomTkinter: прозрачные скругления, перетаскивание, позиция."""
from __future__ import annotations

import contextlib
import tkinter as tk

import customtkinter as ctk

from call_recorder.ui_theme import CORNER, KEY, PANEL, release_ctk, setup_theme, work_area_at

WorkArea = tuple[int, int, int, int]


def clamp_position(x: int, y: int, width: int, height: int,
                   area: WorkArea, margin: int = 0) -> tuple[int, int]:
    """Держит окно внутри рабочей области, в том числе на мониторе с отрицательными координатами."""
    left, top, right, bottom = area
    min_x, min_y = left + margin, top + margin
    max_x = max(min_x, right - width - margin)
    max_y = max(min_y, bottom - height - margin)
    return min(max(x, min_x), max_x), min(max(y, min_y), max_y)


class CardWindow:
    """Toplevel в общем UI-потоке; скрыт до явного показа."""

    def __init__(self, parent: tk.Misc, width: int, height: int, *, title: str) -> None:
        setup_theme()
        self.width = width
        self.height = height
        self.root = ctk.CTkToplevel(parent, fg_color=KEY)
        self.root.withdraw()
        self.root.overrideredirect(True)
        self.root.attributes("-transparentcolor", KEY)
        self.root.attributes("-topmost", True)
        self.root.title(title)
        self.card = ctk.CTkFrame(self.root, corner_radius=CORNER, fg_color=PANEL)
        self.card.pack(fill="both", expand=True)
        self._drag_offset: tuple[int, int] | None = None
        self.root.bind("<ButtonPress-1>", self._start_drag, add="+")
        self.root.bind("<B1-Motion>", self._drag, add="+")

    def scale(self) -> float:
        return max(1.0, float(self.root.winfo_fpixels("1i")) / 96.0)

    def show_near_pointer(self, margin: int = 16) -> None:
        scale = self.scale()
        width, height = round(self.width * scale), round(self.height * scale)
        gap = round(margin * scale)
        px, py = self.root.winfo_pointerxy()
        area = work_area_at(px, py)
        x, y = clamp_position(px - width - gap, py - height - gap, width, height, area, gap)
        self._place(x, y)

    def show_centered(self) -> None:
        scale = self.scale()
        width, height = round(self.width * scale), round(self.height * scale)
        px, py = self.root.winfo_pointerxy()
        left, top, right, bottom = work_area_at(px, py)
        x, y = clamp_position(left + (right - left - width) // 2, top + (bottom - top - height) // 2,
                              width, height, (left, top, right, bottom), 0)
        self._place(x, y)

    def _place(self, x: int, y: int) -> None:
        self.root.geometry(f"{self.width}x{self.height}+{x}+{y}")
        self.root.deiconify()
        self.root.lift()

    def hide(self) -> None:
        self._drag_offset = None
        self.root.withdraw()

    def destroy(self) -> None:
        root = self.root
        with contextlib.suppress(tk.TclError):
            root.destroy()
        release_ctk(root)

    def _start_drag(self, event: tk.Event[tk.Misc]) -> None:
        if self._is_control(event.widget):
            return
        self._drag_offset = (event.x_root - self.root.winfo_rootx(),
                             event.y_root - self.root.winfo_rooty())

    def _drag(self, event: tk.Event[tk.Misc]) -> None:
        if self._drag_offset is None:
            return
        x = event.x_root - self._drag_offset[0]
        y = event.y_root - self._drag_offset[1]
        self.root.geometry(f"+{x}+{y}")

    def _is_control(self, widget: tk.Misc) -> bool:
        """Кнопки, поля и скроллбары не должны превращать клик в перетаскивание окна."""
        current: tk.Misc | None = widget
        while current is not None and current is not self.root:
            if isinstance(current, (ctk.CTkButton, ctk.CTkTextbox, ctk.CTkEntry, ctk.CTkScrollbar)):
                return True
            current = current.master
        return False
