"""Ограничение нагрузки на процессор для вычислительных воркеров без замедления аудиозахвата.

Вместо общепроцессного affinity (который мешает WASAPI-потокам и гибридным P/E-ядрам)
выставляем бюджет потоков для OpenMP/OpenVINO и понижаем приоритет только фоновых воркеров.
Долю ядер можно задать переменной CALL_RECORDER_CPU_SHARE (0.1–1.0).
"""
from __future__ import annotations

import ctypes
import logging
import os
import sys

log = logging.getLogger("cpu")
DEFAULT_SHARE = 0.6
THREAD_PRIORITY_BELOW_NORMAL = -1


def cpu_share() -> float:
    raw = os.environ.get("CALL_RECORDER_CPU_SHARE")
    if raw is None and "LBS_CPU_SHARE" in os.environ:
        raw = os.environ["LBS_CPU_SHARE"]
        log.warning("переменная LBS_CPU_SHARE устарела, используйте CALL_RECORDER_CPU_SHARE")
    if raw is None:
        return DEFAULT_SHARE
    try:
        value = float(raw)
    except ValueError:
        log.warning("CALL_RECORDER_CPU_SHARE=%r не число, беру %.1f", raw, DEFAULT_SHARE)
        return DEFAULT_SHARE
    return min(1.0, max(0.1, value))


def cpu_threads() -> int:
    return max(2, int((os.cpu_count() or 4) * cpu_share()))


def apply_process_limits() -> None:
    """Ограничить число потоков вычислительных библиотек, не снижая приоритет аудиозахвата."""
    threads = str(cpu_threads())
    os.environ.setdefault("OMP_NUM_THREADS", threads)
    os.environ.setdefault("OPENVINO_NUM_THREADS", threads)
    log.info("бюджет вычислительных потоков: %s из %s", threads, os.cpu_count())


def lower_current_thread_priority() -> None:
    """Понизить приоритет текущего фонового потока (ASR/эмбеддинги), не затрагивая WASAPI."""
    if sys.platform != "win32":
        return
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel32.GetCurrentThread.restype = ctypes.c_void_p
    kernel32.SetThreadPriority.argtypes = [ctypes.c_void_p, ctypes.c_int]
    if not kernel32.SetThreadPriority(kernel32.GetCurrentThread(), THREAD_PRIORITY_BELOW_NORMAL):
        log.warning("не удалось понизить приоритет потока, код %d", ctypes.get_last_error())
