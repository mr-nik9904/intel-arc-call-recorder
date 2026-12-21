"""Отдельный процесс ASR: OpenVINO GPU-память возвращается ОС при выходе воркера.

Протокол: stdin — [uint32 little-endian длина][float32 PCM 16 кГц]; stdout — JSON-строка на запрос.
"""
from __future__ import annotations

import argparse
import json
import struct
import sys
from pathlib import Path
from typing import BinaryIO

import numpy as np

from call_recorder.models import Word

_MAX_PAYLOAD = 64 * 1024 * 1024


def _read_exact(stream: BinaryIO, size: int) -> bytes | None:
    if size == 0:
        return b""
    chunks: list[bytes] = []
    remaining = size
    while remaining > 0:
        chunk = stream.read(remaining)
        if not chunk:
            return None
        chunks.append(chunk)
        remaining -= len(chunk)
    return b"".join(chunks)


def _send(stream: BinaryIO, payload: dict[str, object]) -> None:
    line = (json.dumps(payload, ensure_ascii=False) + "\n").encode("utf-8")
    stream.write(line)
    stream.flush()


def _words_payload(words: list[Word]) -> list[list[float | str]]:
    return [[w.start, w.end, w.text] for w in words]


def main() -> int:
    parser = argparse.ArgumentParser(prog="call_recorder.asr_worker")
    parser.add_argument("--model", required=True)
    parser.add_argument("--device", default="GPU")
    parser.add_argument("--language", default="ru")
    args = parser.parse_args()

    out = sys.stdout.buffer
    try:
        from call_recorder.asr_openvino import OpenVinoWhisper

        engine = OpenVinoWhisper(Path(args.model), args.device, args.language)
    except Exception as exc:
        _send(out, {"error": str(exc)})
        return 1
    _send(out, {"ready": True})

    inp = sys.stdin.buffer
    while True:
        header = _read_exact(inp, 4)
        if header is None:
            return 0
        (size,) = struct.unpack("<I", header)
        if size > _MAX_PAYLOAD:
            _send(out, {"error": f"слишком большой кусок: {size} байт"})
            return 2
        raw = _read_exact(inp, size)
        if raw is None:
            return 0
        samples = np.frombuffer(raw, dtype=np.float32)
        try:
            words = engine.transcribe(samples)
        except Exception as exc:
            _send(out, {"error": str(exc)})
            continue
        _send(out, {"words": _words_payload(words)})


if __name__ == "__main__":
    raise SystemExit(main())
