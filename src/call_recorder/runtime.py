"""Служебное для запуска: лог в файл, перехват необработанных ошибок, один экземпляр программы."""
from __future__ import annotations

import ctypes
import logging
import sys
import threading
from logging.handlers import RotatingFileHandler
from pathlib import Path
from types import TracebackType

_ERROR_ALREADY_EXISTS = 183
_mutex_handle: int | None = None


def setup_logging(log_dir: Path) -> None:
    log_dir.mkdir(parents=True, exist_ok=True)
    handler = RotatingFileHandler(log_dir / "app.log", maxBytes=2 * 1024 * 1024, backupCount=5, encoding="utf-8")
    handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s"))
    root = logging.getLogger()
    root.setLevel(logging.INFO)
    root.addHandler(handler)

    def on_exception(kind: type[BaseException], value: BaseException, tb: TracebackType | None) -> None:
        logging.getLogger("crash").critical("необработанная ошибка", exc_info=(kind, value, tb))

    def on_thread_exception(args: threading.ExceptHookArgs) -> None:
        if args.exc_value is not None:
            logging.getLogger("crash").critical("необработанная ошибка в потоке %s", args.thread,
                                                exc_info=(args.exc_type, args.exc_value, args.exc_traceback))

    sys.excepthook = on_exception
    threading.excepthook = on_thread_exception


def acquire_single_instance(name: str = "Local\\call-recorder") -> bool:
    """True — мы единственный экземпляр; мьютекс держится до выхода процесса."""
    global _mutex_handle
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel32.CreateMutexW.restype = ctypes.c_void_p
    handle = kernel32.CreateMutexW(None, False, name)
    if not handle:
        raise OSError(f"CreateMutexW не удался, код {ctypes.get_last_error()}")
    if ctypes.get_last_error() == _ERROR_ALREADY_EXISTS:
        kernel32.CloseHandle(ctypes.c_void_p(handle))
        return False
    _mutex_handle = int(handle)
    return True


def show_message(text: str, title: str = "Call Recorder") -> None:
    ctypes.windll.user32.MessageBoxW(None, text, title, 0x40)
