"""Компактная карточка «Сколько было собеседников?». Живёт в общем UI-потоке."""
from __future__ import annotations

import gc
import logging
import math
import queue
import threading
import time
import tkinter as tk
from functools import partial
from types import TracebackType

import customtkinter as ctk

from call_recorder.i18n import strings
from call_recorder.ui_card import CardWindow
from call_recorder.ui_host import UiHost, ui_host
from call_recorder.ui_theme import FAINT, ICON_CLOSE, MUTED, SURFACE, SURFACE_HOVER, TEXT, icon_font, ui_font

log = logging.getLogger("dialog")
_Request = tuple[int, queue.Queue[int | None]] | None
WIDTH, HEIGHT = 360, 280


class SpeakersDialog:
    def __init__(self, ui_lang: str = "ru", host: UiHost | None = None) -> None:
        self._tr = strings(ui_lang)
        self._host = host or ui_host()
        self._requests: queue.Queue[_Request] = queue.Queue()
        self._closing = threading.Event()
        self._done = threading.Event()
        self._started = False
        self._card: CardWindow | None = None
        self._root: tk.Toplevel | None = None
        self._countdown: ctk.CTkLabel | None = None
        self._pending: queue.Queue[int | None] | None = None
        self._deadline = 0.0
        self._poll_job: str | None = None
        self._countdown_job: str | None = None

    def start(self) -> None:
        if self._started:
            return
        self._started = True
        self._host.start()
        self._host.post(self._boot)

    def stop(self) -> None:
        self._closing.set()
        self._requests.put(None)
        if not self._started:
            return
        self._host.post(self._shutdown)
        self._done.wait(3)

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

    def _boot(self) -> None:
        if self._closing.is_set():
            self._done.set()
            return
        try:
            window = CardWindow(self._host.root, WIDTH, HEIGHT, title=self._tr.dialog_title)
            self._card = window
            self._root = window.root
            window.root.report_callback_exception = self._log_tk_error
            self._build(window.root)
            for n in range(1, 7):
                window.root.bind(str(n), partial(self._answer_event, value=n))
            window.root.bind("<Escape>", self._escape_event)
            self._poll_job = self._host.after(200, self._poll)
        except Exception:
            log.exception("окно числа собеседников не запустилось")
            self._done.set()

    @staticmethod
    def _log_tk_error(exc: type[BaseException], val: BaseException, tb: TracebackType | None) -> None:
        log.error("ошибка в колбэке Tk", exc_info=(exc, val, tb))

    def _build(self, root: tk.Toplevel) -> None:
        card = self._card.card if self._card is not None else root
        head = ctk.CTkFrame(card, fg_color="transparent", height=32)
        head.pack(fill="x", padx=14, pady=(12, 0))
        head.pack_propagate(False)
        ctk.CTkLabel(head, text=self._tr.dialog_title, font=ui_font(root, 16, "bold"),
                     text_color=TEXT).pack(side="left")
        ctk.CTkButton(head, text=ICON_CLOSE, width=26, height=26, corner_radius=13, fg_color="transparent",
                      hover_color=SURFACE_HOVER, text_color=MUTED, font=icon_font(root, 11),
                      command=lambda: self._reply(None)).pack(side="right")
        ctk.CTkLabel(card, text=self._tr.dialog_prompt, anchor="w", font=ui_font(root, 12),
                     text_color=MUTED, wraplength=310).pack(fill="x", padx=18, pady=(4, 10))
        grid = ctk.CTkFrame(card, fg_color="transparent")
        grid.pack(fill="x", padx=14)
        for n in range(1, 7):
            button = ctk.CTkButton(grid, text=str(n), height=44, corner_radius=12,
                                   fg_color=SURFACE, hover_color=SURFACE_HOVER, text_color=TEXT,
                                   font=ui_font(root, 15, "bold"), command=partial(self._reply, n))
            button.grid(row=(n - 1) // 3, column=(n - 1) % 3, padx=3, pady=3, sticky="nsew")
        for column in range(3):
            grid.columnconfigure(column, weight=1)
        ctk.CTkButton(card, text=self._tr.dialog_unknown, height=26, corner_radius=13,
                      fg_color="transparent", hover_color=SURFACE_HOVER, text_color=MUTED,
                      font=ui_font(root, 11), command=lambda: self._reply(None)).pack(
            fill="x", padx=18, pady=(4, 0))
        self._countdown = ctk.CTkLabel(card, text="", font=ui_font(root, 10), text_color=FAINT)
        self._countdown.pack(pady=(0, 10))

    def _poll(self) -> None:
        self._poll_job = None
        if self._closing.is_set():
            self._drain_pending()
            self._shutdown()
            return
        try:
            req = self._requests.get_nowait()
        except queue.Empty:
            self._poll_job = self._host.after(200, self._poll)
            return
        if req is None:
            self._drain_pending()
            self._shutdown()
            return
        self._show(*req)

    def _show(self, timeout_s: int, answer: queue.Queue[int | None]) -> None:
        root = self._root
        if root is None or self._closing.is_set() or timeout_s <= 0 or self._pending is not None:
            answer.put(None)
            self._poll_job = self._host.after(200, self._poll)
            return
        self._pending = answer
        self._deadline = time.monotonic() + timeout_s
        if self._countdown is not None:
            self._countdown.configure(text=self._tr.dialog_countdown_fmt.format(seconds=timeout_s))
        if self._card is not None:
            self._card.show_centered()
        self._host.after(60, self._focus)
        self._tick()

    def _focus(self) -> None:
        if self._pending is not None and self._root is not None:
            self._root.focus_force()

    def _tick(self) -> None:
        if self._pending is None:
            return
        if self._closing.is_set():
            self._reply(None)
            return
        remaining = self._deadline - time.monotonic()
        if remaining <= 0:
            self._reply(None)
            return
        if self._countdown is not None:
            self._countdown.configure(text=self._tr.dialog_countdown_fmt.format(seconds=math.ceil(remaining)))
        self._countdown_job = self._host.after(200, self._tick)

    def _reply(self, value: int | None) -> None:
        pending, self._pending = self._pending, None
        if pending is None:
            return
        self._cancel_countdown()
        if self._card is not None:
            self._card.hide()
        pending.put(value)
        if self._closing.is_set():
            self._shutdown()
        else:
            self._poll_job = self._host.after(200, self._poll)

    def _answer_event(self, _event: tk.Event[tk.Misc], value: int) -> None:
        self._reply(value)

    def _escape_event(self, _event: tk.Event[tk.Misc]) -> None:
        self._reply(None)

    def _cancel_countdown(self) -> None:
        if self._countdown_job is not None:
            self._host.after_cancel(self._countdown_job)
            self._countdown_job = None

    def _shutdown(self) -> None:
        if self._done.is_set():
            return
        self._drain_pending()
        if self._pending is not None:
            pending, self._pending = self._pending, None
            pending.put(None)
        self._cancel_countdown()
        if self._poll_job is not None:
            self._host.after_cancel(self._poll_job)
            self._poll_job = None
        self._countdown = None
        card, self._card = self._card, None
        self._root = None
        if card is not None:
            card.destroy()
            del card
            gc.collect()
        self._done.set()

    def _drain_pending(self) -> None:
        while True:
            try:
                req = self._requests.get_nowait()
            except queue.Empty:
                return
            if req is not None:
                req[1].put(None)
