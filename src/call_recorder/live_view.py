"""Компактный вид live-карточки: графит, системный шрифт, иконки, лёгкий лавандовый акцент."""
from __future__ import annotations

import contextlib
import logging
import re
import tkinter as tk
from collections.abc import Callable

import customtkinter as ctk

from call_recorder.i18n import Strings
from call_recorder.ui_card import CardWindow
from call_recorder.ui_theme import (
    ACCENT,
    ACCENT_HOVER,
    ACCENT_TEXT,
    FAINT,
    ICON_CHECK,
    ICON_CLOSE,
    ICON_COPY,
    ICON_PAUSE,
    ICON_PLAY,
    ICON_STOP,
    MUTED,
    SURFACE,
    SURFACE_HOVER,
    TEXT,
    icon_font,
    ui_font,
)

WIDTH, HEIGHT = 380, 340
_LINE = re.compile(r"^\[(\d{2}:\d{2}:\d{2})\] ([^:]+): (.*)$")


class LiveView:
    def __init__(self, parent: tk.Misc, tr: Strings, *, on_stop: Callable[[], None],
                 on_pause: Callable[[], None], on_hide: Callable[[], None]) -> None:
        self._tr = tr
        self.window = CardWindow(parent, WIDTH, HEIGHT, title="Call Recorder")
        self.root: tk.Toplevel = self.window.root
        self.root.report_callback_exception = self._log_tk_error
        self._on_stop = on_stop
        self._on_pause = on_pause
        self._on_hide = on_hide
        self._last_text = ""
        self._copy_text = ""
        self._copy_job: str | None = None
        self._build()

    @staticmethod
    def _log_tk_error(exc: type[BaseException], value: BaseException, tb: object) -> None:
        logging.getLogger("live").error("ошибка в окне живого текста", exc_info=(exc, value, tb))  # type: ignore[arg-type]

    def _build(self) -> None:
        head = ctk.CTkFrame(self.window.card, fg_color="transparent", height=42)
        head.pack(fill="x", padx=14, pady=(10, 0))
        head.pack_propagate(False)
        self._dot = ctk.CTkFrame(head, width=8, height=8, corner_radius=4, fg_color=ACCENT)
        self._dot.pack(side="left", padx=(0, 8))
        self._title = ctk.CTkLabel(head, text=self._tr.live_recording,
                                  font=ui_font(self.root, 13, "bold"), text_color=TEXT)
        self._title.pack(side="left")
        self._close_btn = self._icon_button(head, ICON_CLOSE, 26, 11, command=self._on_hide)
        self._close_btn.pack(side="right")
        self._timer = ctk.CTkLabel(head, text="00:00", font=ui_font(self.root, 12), text_color=MUTED)
        self._timer.pack(side="right", padx=(0, 8))
        self._text = ctk.CTkTextbox(self.window.card, fg_color="transparent", border_width=0,
                                    border_spacing=0, corner_radius=0, text_color=TEXT,
                                    font=ui_font(self.root, 13),
                                    scrollbar_button_color="#3a3a3a",
                                    scrollbar_button_hover_color="#4a4a4a",
                                    wrap="word", padx=0, pady=0, spacing1=2, spacing3=7)
        self._text.pack(fill="both", expand=True, padx=14, pady=(2, 2))
        raw = self._text._textbox
        raw.tag_configure("time", foreground=FAINT, font=ui_font(self.root, 11))
        raw.tag_configure("speaker", foreground=MUTED, font=ui_font(self.root, 12, "bold"))
        raw.tag_configure("me", foreground=ACCENT, font=ui_font(self.root, 12, "bold"))
        raw.tag_configure("body", foreground=TEXT)
        raw.tag_configure("placeholder", foreground=MUTED)
        foot = ctk.CTkFrame(self.window.card, fg_color="transparent", height=42)
        foot.pack(fill="x", padx=14, pady=(0, 10))
        foot.pack_propagate(False)
        self._pause_btn = self._icon_button(foot, ICON_PAUSE, 30, 13, command=self._on_pause)
        self._pause_btn.pack(side="left")
        self._stop_btn = self._icon_button(foot, ICON_STOP, 30, 13, accent=True, command=self._on_stop)
        self._stop_btn.pack(side="left", padx=(4, 0))
        self._copy_btn = self._icon_button(foot, ICON_COPY, 30, 13, command=self.copy)
        self._copy_btn.pack(side="right")

    def _icon_button(self, parent: tk.Misc, glyph: str, size: int, icon_size: int, *,
                     accent: bool = False, command: Callable[[], None]) -> ctk.CTkButton:
        return ctk.CTkButton(parent, text=glyph, width=size, height=size, corner_radius=size // 2,
                             fg_color=ACCENT if accent else "transparent",
                             hover_color=ACCENT_HOVER if accent else SURFACE_HOVER,
                             text_color=ACCENT_TEXT if accent else MUTED,
                             text_color_disabled=FAINT,
                             font=icon_font(self.root, icon_size), command=command)

    def show(self) -> None:
        self._reset_copy()
        self._last_text = ""
        self.window.show_near_pointer()

    def hide(self) -> None:
        self._cancel_copy()
        self.window.hide()

    def destroy(self) -> None:
        self._cancel_copy()
        self.window.destroy()

    def update_text(self, text: str, copyable: str) -> None:
        self._copy_text = copyable
        if text != self._last_text:
            self._last_text = text
            self._text.configure(state="normal")
            self._text.delete("1.0", "end")
            raw = self._text._textbox
            if not copyable:
                raw.insert("end", text, "placeholder")
            else:
                for number, line in enumerate(text.splitlines()):
                    if number:
                        raw.insert("end", "\n")
                    match = _LINE.match(line)
                    if match is None:
                        raw.insert("end", line, "body")
                        continue
                    stamp, speaker, content = match.groups()
                    raw.insert("end", stamp + "  ", "time")
                    raw.insert("end", speaker, "me" if speaker == self._tr.me else "speaker")
                    raw.insert("end", "  " + content, "body")
            self._text.configure(state="disabled")
            self._text.see("end")
        self._copy_btn.configure(state="normal" if copyable else "disabled")

    def set_status(self, text: str, color: str) -> None:
        self._title.configure(text=text)
        self._dot.configure(fg_color=color)

    def set_clock(self, text: str) -> None:
        self._timer.configure(text=text)

    def set_paused(self, paused: bool) -> None:
        self._pause_btn.configure(text=ICON_PLAY if paused else ICON_PAUSE,
                                  text_color=TEXT if paused else MUTED)

    def set_controls_enabled(self, enabled: bool) -> None:
        state = "normal" if enabled else "disabled"
        self._pause_btn.configure(state=state)
        self._stop_btn.configure(state=state, fg_color=ACCENT if enabled else SURFACE)

    def copy(self) -> None:
        if not self._copy_text:
            return
        self.root.clipboard_clear()
        self.root.clipboard_append(self._copy_text)
        self._cancel_copy()
        self._copy_btn.configure(text=ICON_CHECK, text_color=ACCENT)
        self._copy_job = self.root.after(1600, self._reset_copy)

    def _reset_copy(self) -> None:
        self._copy_job = None
        self._copy_btn.configure(text=ICON_COPY, text_color=MUTED)

    def _cancel_copy(self) -> None:
        if self._copy_job is not None:
            with contextlib.suppress(tk.TclError):
                self.root.after_cancel(self._copy_job)
            self._copy_job = None
        if self._copy_btn is not None:
            self._copy_btn.configure(text=ICON_COPY, text_color=MUTED)
