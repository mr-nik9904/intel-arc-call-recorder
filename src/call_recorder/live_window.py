"""Плавающее окно живого текста созвона: Tk живёт в своём потоке, файл сегментов опрашивается."""
from __future__ import annotations

import contextlib
import logging
import queue
import threading
import tkinter as tk
from collections.abc import Callable
from pathlib import Path
from tkinter import ttk

from call_recorder.i18n import strings
from call_recorder.live_text import read_live_lines
from call_recorder.ui_theme import BG as _BG
from call_recorder.ui_theme import CARD as _CARD
from call_recorder.ui_theme import FONT as _FONT
from call_recorder.ui_theme import TEXT as _TEXT
from call_recorder.ui_theme import apply_theme, enable_window_effects

log = logging.getLogger("live")
_Request = tuple[str, object | None]


class LiveWindow:
    def __init__(self, ui_lang: str, hotkey: str, *, on_stop: Callable[[], None],
                 on_pause: Callable[[], None]) -> None:
        self._tr = strings(ui_lang)
        self._hotkey = hotkey
        self._on_stop = on_stop
        self._on_pause = on_pause
        self._requests: queue.Queue[_Request] = queue.Queue()
        self._closing = threading.Event()
        self._thread = threading.Thread(target=self._run, name="live-window", daemon=True)
        self._root: tk.Tk | None = None
        self._status: ttk.Label | None = None
        self._text: tk.Text | None = None
        self._pause_btn: ttk.Button | None = None
        self._stop_btn: ttk.Button | None = None
        self._segments: Path | None = None
        self._visible = False
        self._last_text = ""
        self._waiting = "Ждём первые фразы…" if ui_lang == "ru" else "Waiting for the first phrases…"
        self._stop_text = "Стоп" if ui_lang == "ru" else "Stop"
        self._thread.start()

    def show(self, segments_path: Path) -> None:
        self._requests.put(("show", segments_path))

    def hide(self) -> None:
        self._requests.put(("hide", None))

    def set_paused(self, paused: bool) -> None:
        self._requests.put(("paused", paused))

    def set_finalizing(self) -> None:
        self._requests.put(("finalizing", None))

    def stop(self) -> None:
        self._closing.set()
        self._requests.put(("close", None))
        self._thread.join(3)

    def _run(self) -> None:
        root: tk.Tk | None = None
        try:
            root = tk.Tk()
            self._root = root
            apply_theme(root)
            root.withdraw()
            root.title("Call Recorder")
            root.configure(bg=_BG)
            root.report_callback_exception = self._log_tk_error
            self._build(root)
            root.protocol("WM_DELETE_WINDOW", self._hide_now)
            root.after(200, self._poll)
            root.mainloop()
        except Exception:
            log.exception("окно живого текста не запустилось")
        finally:
            self._status = None
            self._text = None
            self._pause_btn = None
            self._stop_btn = None
            self._root = None
            if root is not None:
                with contextlib.suppress(tk.TclError):
                    root.destroy()
            root = None

    @staticmethod
    def _log_tk_error(exc: type[BaseException], value: BaseException, tb: object) -> None:
        log.error("ошибка в окне живого текста", exc_info=(exc, value, tb))  # type: ignore[arg-type]

    def _build(self, root: tk.Tk) -> None:
        header = ttk.Frame(root, style="TFrame")
        header.pack(fill="x", padx=16, pady=(16, 8))
        self._status = ttk.Label(header, text=self._tr.tray_recording, style="Muted.TLabel", anchor="w")
        self._status.pack(side="left", fill="x", expand=True)
        self._stop_btn = ttk.Button(header, text=self._stop_text, width=7, style="Accent.TButton",
                                    command=self._stop)
        self._stop_btn.pack(side="right", padx=(8, 0))
        self._pause_btn = ttk.Button(header, text=self._tr.menu_pause, width=10, style="TButton",
                                     command=self._pause)
        self._pause_btn.pack(side="right")
        body = ttk.Frame(root, style="TFrame")
        body.pack(fill="both", expand=True, padx=16, pady=(0, 16))
        self._text = tk.Text(body, bg=_CARD, fg=_TEXT, insertbackground=_TEXT, relief="flat", wrap="word",
                             font=_FONT, padx=12, pady=12, state="disabled")
        self._text.pack(fill="both", expand=True)

    def _poll(self) -> None:
        root = self._root
        if root is None:
            return
        if self._closing.is_set():
            root.quit()
            return
        while True:
            try:
                action, payload = self._requests.get_nowait()
            except queue.Empty:
                break
            if action == "show" and isinstance(payload, Path):
                self._show_now(payload)
            elif action == "hide":
                self._hide_now()
            elif action == "paused" and isinstance(payload, bool):
                self._set_paused_now(payload)
            elif action == "finalizing":
                self._set_finalizing_now()
        root.after(200, self._poll)

    def _show_now(self, path: Path) -> None:
        root = self._root
        if root is None:
            return
        self._segments = path
        self._last_text = ""
        self._visible = True
        scale = max(1.0, root.winfo_fpixels("1i") / 96.0)
        width, height = round(460 * scale), round(340 * scale)
        margin = round(24 * scale)
        # Ставим рядом с курсором: на многомониторной системе это тот же экран, где идёт созвон
        px, py = root.winfo_pointerxy()
        x, y = max(0, px - width - margin), max(0, py - height - margin)
        root.geometry(f"{width}x{height}+{x}+{y}")
        root.deiconify()
        root.lift()
        root.attributes("-topmost", True)
        enable_window_effects(root)
        if self._pause_btn is not None:
            self._pause_btn.configure(text=self._tr.menu_pause, state="normal")
        if self._stop_btn is not None:
            self._stop_btn.configure(state="normal")
        self._set_status(self._tr.tray_recording)
        self._refresh()

    def _refresh(self) -> None:
        root = self._root
        if root is None or self._closing.is_set():
            return
        if self._visible and self._segments is not None:
            text = "\n".join(read_live_lines(self._segments, self._tr)) or self._waiting
            if text != self._last_text:
                self._last_text = text
                self._set_text(text)
        root.after(1000, self._refresh)

    def _set_text(self, text: str) -> None:
        widget = self._text
        if widget is None:
            return
        widget.configure(state="normal")
        widget.delete("1.0", "end")
        widget.insert("1.0", text)
        widget.configure(state="disabled")
        widget.see("end")

    def _set_status(self, text: str) -> None:
        if self._status is not None:
            self._status.configure(text=text)

    def _set_paused_now(self, paused: bool) -> None:
        if self._pause_btn is not None:
            self._pause_btn.configure(text=self._tr.menu_resume if paused else self._tr.menu_pause)
        self._set_status(self._tr.tray_paused if paused else self._tr.tray_recording)

    def _set_finalizing_now(self) -> None:
        self._set_status(self._tr.tray_finalizing)
        if self._pause_btn is not None:
            self._pause_btn.configure(state="disabled")
        if self._stop_btn is not None:
            self._stop_btn.configure(state="disabled")

    def _hide_now(self) -> None:
        self._visible = False
        if self._root is not None:
            self._root.withdraw()

    def _pause(self) -> None:
        threading.Thread(target=self._on_pause, name="live-pause", daemon=True).start()

    def _stop(self) -> None:
        threading.Thread(target=self._on_stop, name="live-stop", daemon=True).start()
