"""Плавающая карточка живого текста: запросы идут в общий UI-поток, сегменты опрашиваются."""
from __future__ import annotations

import gc
import logging
import queue
import threading
import time
import tkinter as tk
from collections.abc import Callable
from pathlib import Path

from call_recorder.i18n import strings
from call_recorder.live_text import read_live_lines
from call_recorder.live_view import LiveView
from call_recorder.ui_host import UiHost
from call_recorder.ui_theme import ACCENT, ACCENT_DIM, MUTED

log = logging.getLogger("live")
_Request = tuple[str, object | None]


def format_clock(seconds: float) -> str:
    """Таймер записи: MM:SS до часа, дальше H:MM:SS."""
    total = max(0, int(seconds))
    hours, remainder = divmod(total, 3600)
    minutes, secs = divmod(remainder, 60)
    return f"{hours}:{minutes:02d}:{secs:02d}" if hours else f"{minutes:02d}:{secs:02d}"


class LiveWindow:
    def __init__(self, ui_lang: str, host: UiHost, *, on_stop: Callable[[], None],
                 on_pause: Callable[[], None]) -> None:
        self._tr = strings(ui_lang)
        self._host = host
        self._on_stop = on_stop
        self._on_pause = on_pause
        self._requests: queue.Queue[_Request] = queue.Queue()
        self._closing = threading.Event()
        self._done = threading.Event()
        self._view: LiveView | None = None
        self._root: tk.Toplevel | None = None
        self._segments: Path | None = None
        self._visible = False
        self._poll_job: str | None = None
        self._tick_job: str | None = None
        self._refresh_job: str | None = None
        self._started_at = 0.0
        self._paused_total = 0.0
        self._paused_at: float | None = None
        self._final_elapsed = 0.0
        self._paused = False
        self._finalizing = False
        self._pulse_on = True
        host.start()
        host.post(self._boot)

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
        self._host.post(self._shutdown)
        self._done.wait(3)

    def _boot(self) -> None:
        if self._closing.is_set():
            self._done.set()
            return
        try:
            self._view = LiveView(self._host.root, self._tr, on_stop=self._stop,
                                  on_pause=self._pause, on_hide=self._hide_now)
            self._root = self._view.root
            self._poll_job = self._host.after(200, self._poll)
        except Exception:
            log.exception("окно живого текста не запустилось")
            self._done.set()

    def _poll(self) -> None:
        self._poll_job = None
        if self._closing.is_set():
            self._shutdown()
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
        if not self._done.is_set():
            self._poll_job = self._host.after(200, self._poll)

    def _show_now(self, path: Path) -> None:
        view = self._view
        if view is None:
            return
        self._cancel_timers()
        self._segments = path
        self._visible = True
        self._paused = self._finalizing = False
        self._started_at = time.monotonic()
        self._paused_total = 0.0
        self._paused_at = None
        self._final_elapsed = 0.0
        self._pulse_on = True
        view.show()
        view.set_clock("00:00")
        view.set_controls_enabled(True)
        view.set_paused(False)
        view.set_status(self._tr.live_recording, ACCENT)
        self._refresh()
        self._tick()

    def _elapsed(self) -> float:
        if self._finalizing:
            return self._final_elapsed
        end = self._paused_at if self._paused and self._paused_at is not None else time.monotonic()
        return max(0.0, end - self._started_at - self._paused_total)

    def _tick(self) -> None:
        view = self._view
        if view is None or not self._visible:
            return
        view.set_clock(format_clock(self._elapsed()))
        if not self._paused and not self._finalizing:
            self._pulse_on = not self._pulse_on
            view.set_status(self._tr.live_recording, ACCENT if self._pulse_on else ACCENT_DIM)
        self._tick_job = self._host.after(500, self._tick)

    def _refresh(self) -> None:
        view = self._view
        if view is None or self._closing.is_set() or not self._visible:
            return
        if self._segments is not None:
            lines = read_live_lines(self._segments, self._tr)
            copyable = "\n".join(lines)
            view.update_text(copyable or self._tr.live_waiting, copyable)
        self._refresh_job = self._host.after(1000, self._refresh)

    def _set_paused_now(self, paused: bool) -> None:
        view = self._view
        if view is None or self._finalizing or paused == self._paused:
            return
        self._paused = paused
        if paused:
            self._paused_at = time.monotonic()
            view.set_status(self._tr.live_paused, ACCENT)
        else:
            if self._paused_at is not None:
                self._paused_total += time.monotonic() - self._paused_at
            self._paused_at = None
            view.set_status(self._tr.live_recording, ACCENT)
        view.set_paused(paused)

    def _set_finalizing_now(self) -> None:
        view = self._view
        if view is None:
            return
        self._final_elapsed = self._elapsed()
        self._finalizing = True
        self._paused = False
        view.set_clock(format_clock(self._final_elapsed))
        view.set_status(self._tr.live_finalizing, MUTED)
        view.set_controls_enabled(False)

    def _shutdown(self) -> None:
        if self._done.is_set():
            return
        self._cancel_timers()
        if self._poll_job is not None:
            self._host.after_cancel(self._poll_job)
            self._poll_job = None
        view, self._view = self._view, None
        self._root = None
        if view is not None:
            view.destroy()
            del view
            gc.collect()
        self._done.set()

    def _cancel_timers(self) -> None:
        for job in (self._tick_job, self._refresh_job):
            if job is not None:
                self._host.after_cancel(job)
        self._tick_job = self._refresh_job = None

    def _hide_now(self) -> None:
        self._visible = False
        self._segments = None
        self._cancel_timers()
        if self._view is not None:
            self._view.hide()

    def _pause(self) -> None:
        threading.Thread(target=self._on_pause, name="live-pause", daemon=True).start()

    def _stop(self) -> None:
        if self._view is not None:
            self._view.set_controls_enabled(False)
        threading.Thread(target=self._on_stop, name="live-stop", daemon=True).start()
