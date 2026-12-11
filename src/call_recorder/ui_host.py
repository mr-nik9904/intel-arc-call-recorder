"""Один Tk-поток на всё приложение: CustomTkinter не переносит несколько корней в разных потоках."""
from __future__ import annotations

import contextlib
import gc
import logging
import queue
import threading
import tkinter as tk
from collections.abc import Callable

import customtkinter as ctk

from call_recorder.ui_theme import KEY, release_ctk, setup_theme

log = logging.getLogger("ui")
_Task = Callable[[], None]


class UiHost:
    def __init__(self) -> None:
        self._tasks: queue.Queue[_Task | None] = queue.Queue()
        self._thread = threading.Thread(target=self._run, name="ui-host", daemon=True)
        self._ready = threading.Event()
        self._started = False
        self._root: ctk.CTk | None = None

    @property
    def root(self) -> ctk.CTk:
        root = self._root
        if root is None:
            raise RuntimeError("UI-хост не запущен")
        return root

    def start(self) -> None:
        if self._started:
            return
        self._started = True
        self._ready.clear()
        self._thread = threading.Thread(target=self._run, name="ui-host", daemon=True)
        self._thread.start()
        if not self._ready.wait(5):
            log.error("UI-хост не ответил за 5 с")
        elif self._root is None:
            log.error("UI-хост не создал окно")

    def post(self, task: _Task) -> None:
        self._tasks.put(task)

    def after(self, ms: int, task: _Task) -> str:
        return str(self.root.after(ms, task))

    def after_cancel(self, job: str) -> None:
        with contextlib.suppress(tk.TclError):
            self.root.after_cancel(job)

    def stop(self) -> None:
        if not self._started:
            return
        self._tasks.put(None)
        self._thread.join(3)
        self._started = False

    def _run(self) -> None:
        root: ctk.CTk | None = None
        try:
            setup_theme()
            root = ctk.CTk(fg_color=KEY)
            root.withdraw()
            self._root = root
            self._ready.set()
            root.after(30, self._pump)
            root.mainloop()
        except Exception:
            log.exception("UI-поток не запустился")
        finally:
            self._ready.set()
            self._root = None
            if root is not None:
                with contextlib.suppress(tk.TclError):
                    root.destroy()
                release_ctk(root)
                del root
                gc.collect()

    def _pump(self) -> None:
        root = self._root
        if root is None:
            return
        while True:
            try:
                task = self._tasks.get_nowait()
            except queue.Empty:
                break
            if task is None:
                root.quit()
                return
            try:
                task()
            except Exception:
                log.exception("ошибка задачи UI-хоста")
        root.after(30, self._pump)


_HOST: UiHost | None = None


def ui_host() -> UiHost:
    global _HOST
    if _HOST is None:
        _HOST = UiHost()
    return _HOST


def start_ui_host() -> UiHost:
    host = ui_host()
    host.start()
    return host


def stop_ui_host() -> None:
    if _HOST is not None:
        _HOST.stop()
