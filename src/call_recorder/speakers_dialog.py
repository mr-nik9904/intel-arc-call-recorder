"""Окно «Сколько было собеседников?» после «Стопа». Tk живёт в своём постоянном потоке."""
from __future__ import annotations

import contextlib
import logging
import queue
import threading
import tkinter as tk
from collections.abc import Callable
from functools import partial
from tkinter import ttk
from types import TracebackType

from call_recorder.i18n import strings
from call_recorder.ui_theme import BG as _BG
from call_recorder.ui_theme import apply_theme, enable_window_effects

log = logging.getLogger("dialog")
_Request = tuple[int, queue.Queue[int | None]] | None


class SpeakersDialog:
    def __init__(self, ui_lang: str = "ru") -> None:
        self._tr = strings(ui_lang)
        self._requests: queue.Queue[_Request] = queue.Queue()
        self._closing = threading.Event()
        self._started = False
        self._thread = threading.Thread(target=self._run, name="dialog", daemon=True)
        self._root: tk.Tk | None = None

    def start(self) -> None:
        self._started = True
        self._thread.start()

    def stop(self) -> None:
        self._closing.set()
        self._requests.put(None)
        if self._started:
            self._thread.join(3)

    def ask(self, timeout_s: int) -> int | None:
        """Число собеседников (без вас) или None — «не знаю», закрыли или нет ответа за timeout_s."""
        if self._closing.is_set():
            return None
        answer: queue.Queue[int | None] = queue.Queue(maxsize=1)
        self._requests.put((timeout_s, answer))
        try:
            return answer.get(timeout=timeout_s + 10)
        except queue.Empty:
            log.error("окно числа собеседников не ответило, беру авто")
            return None

    def _run(self) -> None:
        root = tk.Tk()
        self._root = root
        apply_theme(root)
        root.report_callback_exception = self._log_tk_error
        root.withdraw()
        root.after(200, self._poll)
        root.mainloop()
        self._root = None
        with contextlib.suppress(tk.TclError):
            root.destroy()
        del root

    @staticmethod
    def _log_tk_error(exc: type[BaseException], val: BaseException, tb: TracebackType | None) -> None:
        log.error("ошибка в колбэке Tk", exc_info=(exc, val, tb))

    def _poll(self) -> None:
        root = self._root
        if root is None:
            return
        if self._closing.is_set():
            self._drain_pending()
            root.quit()
            return
        try:
            req = self._requests.get_nowait()
        except queue.Empty:
            root.after(200, self._poll)
            return
        if req is None:
            self._drain_pending()
            root.quit()
            return
        timeout_s, answer = req
        self._show(timeout_s, answer)

    def _drain_pending(self) -> None:
        while True:
            try:
                req = self._requests.get_nowait()
            except queue.Empty:
                return
            if req is not None:
                req[1].put(None)

    def _show(self, timeout_s: int, answer: queue.Queue[int | None]) -> None:
        root = self._root
        if root is None or self._closing.is_set():
            answer.put(None)
            return
        win = tk.Toplevel(root, bg=_BG, padx=24, pady=20)
        win.title(self._tr.dialog_title)
        win.attributes("-topmost", True)
        win.resizable(False, False)
        ttk.Label(win, text=self._tr.dialog_prompt, style="TLabel").pack(pady=(0, 16))
        row = ttk.Frame(win, style="TFrame")
        row.pack()
        left = ttk.Label(win, style="Muted.TLabel")
        done = threading.Event()

        def reply(value: int | None) -> None:
            if done.is_set():
                return
            done.set()
            answer.put(value)
            win.destroy()
            if self._closing.is_set():
                self._drain_pending()
                root.quit()
            else:
                root.after(200, self._poll)

        for n in range(1, 7):
            ttk.Button(row, text=str(n), width=3, style="TButton",
                       command=partial(reply, n)).pack(side="left", padx=4)
        ttk.Button(win, text=self._tr.dialog_unknown, style="TButton",
                   command=lambda: reply(None)).pack(pady=(16, 8), fill="x")
        left.pack()
        win.protocol("WM_DELETE_WINDOW", lambda: reply(None))
        enable_window_effects(win)
        self._countdown(win, left, timeout_s, done, reply)

    def _countdown(self, win: tk.Toplevel, label: ttk.Label, seconds: int, done: threading.Event,
                   reply: Callable[[int | None], None]) -> None:
        if done.is_set():
            return
        if self._closing.is_set() or seconds <= 0:
            reply(None)
            return
        label.configure(text=self._tr.dialog_countdown_fmt.format(seconds=seconds))
        win.after(200 if self._closing.is_set() else 1000, self._countdown, win, label, seconds - 1, done, reply)
