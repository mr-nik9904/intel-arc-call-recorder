"""Сборка сессии на диске для тестов финализации и восстановления."""
from datetime import datetime
from pathlib import Path

import numpy as np

from call_recorder.session import Session, create_session
from call_recorder.wav_writer import StreamingWavWriter

STARTED = datetime(2026, 11, 20, 14, 5, 0)


def write_track(path: Path, audio: np.ndarray, crash: bool = False) -> None:
    """Записать дорожку; crash=True — как при падении: без закрытия файла (заголовок отстаёт)."""
    writer = StreamingWavWriter(path)
    for i in range(0, audio.size, 1600):
        writer.write(audio[i : i + 1600])
    if not crash:
        writer.close()


def make_session(root: Path, mic: np.ndarray, sys: np.ndarray, crash: bool = False) -> Session:
    session = create_session(root, STARTED)
    write_track(session.mic_wav, mic, crash)
    write_track(session.sys_wav, sys, crash)
    return session
