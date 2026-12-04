"""Окно «Сколько было собеседников?» после «Стопа». Tk живёт в своём постоянном потоке."""
from __future__ import annotations

import logging
import queue
import threading
import tkinter as tk
from collections.abc import Callable
from functools import partial

log = logging.getLogger("dialog")
# Тёмная палитра окна (slate/emerald)
_BG, _CARD, _TEXT, _MUTED, _ACCENT = "#0f172a", "#1e293b", "#f1f5f9", "#94a3b8", "#10b981"
_FONT = ("Segoe UI", 11)


class SpeakersDialog:
    def __init__(self) -> None:
        self._requests: queue.Queue[tuple[int, queue.Queue[int | None]]] = queue.Queue()
        self._thread = threading.Thread(target=self._run, name="dialog", daemon=True)
        self._root: tk.Tk | None = None

    def start(self) -> None:
        self._thread.start()

    def stop(self) -> None:
        root = self._root
        if root is not None:
            root.after(0, root.quit)
        self._thread.join(3)

    def ask(self, timeout_s: int) -> int | None:
        """Число собеседников (без вас) или None — «не знаю», закрыли или нет ответа за timeout_s."""
        answer: queue.Queue[int | None] = queue.Queue(maxsize=1)
        self._requests.put((timeout_s, answer))
        try:
            return answer.get(timeout=timeout_s + 10)
        except queue.Empty:
            log.error("окно числа собеседников не ответило, беру авто")
            return None

    def _run(self) -> None:
        self._root = tk.Tk()
        self._root.withdraw()
        self._root.after(200, self._poll)
        self._root.mainloop()

    def _poll(self) -> None:
        root = self._root
        if root is None:
            return
        try:
            timeout_s, answer = self._requests.get_nowait()
        except queue.Empty:
            root.after(200, self._poll)
            return
        self._show(timeout_s, answer)

    def _show(self, timeout_s: int, answer: queue.Queue[int | None]) -> None:
        root = self._root
        if root is None:
            answer.put(None)
            return
        win = tk.Toplevel(root, bg=_BG, padx=24, pady=20)
        win.title("Созвон завершён")
        win.attributes("-topmost", True)
        win.resizable(False, False)
        tk.Label(win, text="Сколько было собеседников (без вас)?", bg=_BG, fg=_TEXT, font=_FONT).pack(pady=(0, 16))
        row = tk.Frame(win, bg=_BG)
        row.pack()
        left = tk.Label(win, bg=_BG, fg=_MUTED, font=("Segoe UI", 9))
        done = threading.Event()

        def reply(value: int | None) -> None:
            if done.is_set():
                return
            done.set()
            answer.put(value)
            win.destroy()
            root.after(200, self._poll)

        for n in range(1, 7):
            tk.Button(row, text=str(n), width=3, bg=_CARD, fg=_TEXT, activebackground=_ACCENT, relief="flat",
                      font=_FONT, command=partial(reply, n)).pack(side="left", padx=4)
        tk.Button(win, text="Не знаю", bg=_CARD, fg=_TEXT, activebackground=_ACCENT, relief="flat", font=_FONT,
                  command=lambda: reply(None)).pack(pady=(16, 8), fill="x")
        left.pack()
        win.protocol("WM_DELETE_WINDOW", lambda: reply(None))
        self._countdown(win, left, timeout_s, done, reply)

    def _countdown(self, win: tk.Toplevel, label: tk.Label, seconds: int, done: threading.Event,
                   reply: Callable[[int | None], None]) -> None:
        if done.is_set():
            return
        if seconds <= 0:
            reply(None)
            return
        label.configure(text=f"Без ответа через {seconds} с определю сам")
        win.after(1000, self._countdown, win, label, seconds - 1, done, reply)
