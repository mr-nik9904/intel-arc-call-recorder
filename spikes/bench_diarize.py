"""Спайк: сколько длится диаризация sherpa-onnx на длинной записи (throwaway)."""
import logging
import sys
import time
import wave
from pathlib import Path

import numpy as np

from call_recorder.cpu_budget import apply_process_limits
from call_recorder.diarize import diarize

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s: %(message)s", datefmt="%H:%M:%S")
path, models = Path(sys.argv[1]), Path(sys.argv[2])
with wave.open(str(path)) as w:
    rate = w.getframerate()
    raw = np.frombuffer(w.readframes(w.getnframes()), dtype=np.int16)
samples = (raw.astype(np.float32) / 32768.0)
apply_process_limits()
t = time.perf_counter()
turns = diarize(samples, rate, models, num_speakers=-1)
dt = time.perf_counter() - t
print(f"audio={len(samples)/rate/60:.1f} мин, диаризация={dt:.0f} с, отрезков={len(turns)}, спикеров={len({x.speaker for x in turns})}")
