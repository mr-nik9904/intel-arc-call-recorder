"""ASR в дочернем процессе: модель и GPU-буферы умирают вместе с воркером после Stop."""
from __future__ import annotations

import contextlib
import json
import logging
import struct
import subprocess
import sys
import time
from pathlib import Path

import numpy as np

from call_recorder.models import Samples, Word

log = logging.getLogger("asr")
_CREATE_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)


def _worker_python() -> str:
    """pythonw не всегда отдаёт stdin/stdout в дочернем процессе; python.exe с CREATE_NO_WINDOW надёжнее."""
    exe = Path(sys.executable)
    if sys.platform == "win32" and exe.name.lower() == "pythonw.exe":
        candidate = exe.with_name("python.exe")
        if candidate.is_file():
            return str(candidate)
    return str(exe)


def _parse_response(line: bytes) -> list[Word]:
    try:
        data = json.loads(line.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise RuntimeError(f"ASR-воркер вернул некорректный ответ: {exc}") from exc
    if not isinstance(data, dict):
        raise RuntimeError("ASR-воркер вернул не объект")
    error = data.get("error")
    if isinstance(error, str):
        raise RuntimeError(error)
    raw = data.get("words")
    if not isinstance(raw, list):
        raise RuntimeError("ASR-воркер не вернул words")
    words: list[Word] = []
    for item in raw:
        if isinstance(item, list) and len(item) >= 3:
            words.append(Word(float(item[0]), float(item[1]), str(item[2])))
    return words


class SubprocessTranscriber:
    """Один воркер на загрузку; close() завершает процесс и возвращает всю GPU-память ОС."""

    def __init__(self, model_dir: Path, device: str = "GPU", language: str = "ru") -> None:
        started = time.perf_counter()
        command = [_worker_python(), "-m", "call_recorder.asr_worker", "--model", str(model_dir),
                   "--device", device, "--language", language]
        creationflags = _CREATE_NO_WINDOW if sys.platform == "win32" else 0
        proc = subprocess.Popen(command, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                stderr=subprocess.DEVNULL, creationflags=creationflags)
        try:
            line = proc.stdout.readline() if proc.stdout is not None else b""
            if not line:
                code = proc.poll()
                if code is None:
                    code = proc.wait(timeout=5)
                raise RuntimeError(f"ASR-воркер завершился до загрузки модели (код {code})")
            data = json.loads(line.decode("utf-8"))
            if not isinstance(data, dict):
                raise RuntimeError("ASR-воркер вернул не объект")
            if isinstance(data.get("error"), str):
                raise RuntimeError(str(data["error"]))
            if data.get("ready") is not True:
                raise RuntimeError("ASR-воркер не подтвердил готовность")
        except Exception:
            self._close_proc(proc)
            raise
        self._proc: subprocess.Popen[bytes] | None = proc
        log.info("ASR-воркер %s на %s готов за %.1f с", model_dir.name, device, time.perf_counter() - started)

    def transcribe(self, samples: Samples) -> list[Word]:
        proc = self._proc
        if proc is None or proc.stdin is None or proc.stdout is None:
            raise RuntimeError("ASR-воркер не запущен")
        payload = np.asarray(samples, dtype=np.float32).tobytes()
        try:
            proc.stdin.write(struct.pack("<I", len(payload)))
            proc.stdin.write(payload)
            proc.stdin.flush()
            line = proc.stdout.readline()
        except OSError as exc:
            raise RuntimeError(f"ASR-воркер недоступен: {exc}") from exc
        if not line:
            code = proc.poll()
            self.close()
            raise RuntimeError(f"ASR-воркер завершился (код {code})")
        return _parse_response(line)

    def close(self) -> None:
        proc, self._proc = self._proc, None
        if proc is not None:
            self._close_proc(proc)

    @staticmethod
    def _close_proc(proc: subprocess.Popen[bytes]) -> None:
        with contextlib.suppress(OSError):
            if proc.stdin is not None:
                proc.stdin.close()
        try:
            proc.wait(timeout=3)
        except subprocess.TimeoutExpired:
            proc.terminate()
            try:
                proc.wait(timeout=3)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait(timeout=3)
        with contextlib.suppress(OSError):
            if proc.stdout is not None:
                proc.stdout.close()

    def __del__(self) -> None:
        with contextlib.suppress(Exception):
            self.close()
