"""Ограничение нагрузки на процессор, чтобы ноутбук не перегревался.

По умолчанию берём 60% логических ядер (на Core Ultra 7 155H это 13 из 22) и понижаем приоритет,
чтобы остальные программы не тормозили. Долю можно поменять переменной LBS_CPU_SHARE (0.1–1.0).
"""
from __future__ import annotations

import ctypes
import logging
import os
import sys

log = logging.getLogger("cpu")
DEFAULT_SHARE = 0.6
BELOW_NORMAL_PRIORITY_CLASS = 0x00004000


def cpu_share() -> float:
    raw = os.environ.get("LBS_CPU_SHARE", str(DEFAULT_SHARE))
    try:
        value = float(raw)
    except ValueError:
        log.warning("LBS_CPU_SHARE=%r не число, беру %.1f", raw, DEFAULT_SHARE)
        return DEFAULT_SHARE
    return min(1.0, max(0.1, value))


def cpu_threads() -> int:
    return max(2, int((os.cpu_count() or 4) * cpu_share()))


def apply_process_limits() -> None:
    """Приоритет «ниже среднего» и привязка к первым N ядрам (только Windows)."""
    if sys.platform != "win32":
        return
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    # Псевдо-хендл -1 нельзя обрезать до int32 — задаём типы явно
    kernel32.GetCurrentProcess.restype = ctypes.c_void_p
    kernel32.SetPriorityClass.argtypes = [ctypes.c_void_p, ctypes.c_uint32]
    kernel32.SetProcessAffinityMask.argtypes = [ctypes.c_void_p, ctypes.c_size_t]
    handle = kernel32.GetCurrentProcess()
    if not kernel32.SetPriorityClass(handle, BELOW_NORMAL_PRIORITY_CLASS):
        log.warning("не удалось понизить приоритет, код %d", ctypes.get_last_error())
        return
    mask = (1 << cpu_threads()) - 1
    if not kernel32.SetProcessAffinityMask(handle, mask):
        log.warning("не удалось ограничить ядра, код %d", ctypes.get_last_error())
        return
    log.info("лимит процессора: %d из %d потоков, приоритет ниже среднего", cpu_threads(), os.cpu_count())
