"""Спайк (throwaway): скорость/CPU/качество Whisper в OpenVINO GenAI на кусках по 18 с.

python bench_asr.py <wav 16k mono> <model_dir> <device> [offset_min] [minutes]
"""
import sys
import time
import wave
from pathlib import Path

import numpy as np
import openvino_genai
import psutil

CHUNK_S = 18.0


def load(path: Path, offset_min: float, minutes: float) -> np.ndarray:
    with wave.open(str(path)) as w:
        assert w.getframerate() == 16000 and w.getnchannels() == 1, "нужен 16 кГц моно"
        w.setpos(int(offset_min * 60 * 16000))
        raw = np.frombuffer(w.readframes(int(minutes * 60 * 16000)), dtype=np.int16)
    return raw.astype(np.float32) / 32768.0


def main() -> None:
    wav, model, device = Path(sys.argv[1]), Path(sys.argv[2]), sys.argv[3]
    offset = float(sys.argv[4]) if len(sys.argv) > 4 else 5.0
    minutes = float(sys.argv[5]) if len(sys.argv) > 5 else 5.0
    audio = load(wav, offset, minutes)
    proc = psutil.Process()
    t_load = time.perf_counter()
    pipe = openvino_genai.ASRPipeline(str(model), device, word_timestamps=True)
    print(f"загрузка модели: {time.perf_counter() - t_load:.1f} с, RAM {proc.memory_info().rss / 2**20:.0f} МБ")
    step = int(CHUNK_S * 16000)
    chunks = [audio[i:i + step] for i in range(0, len(audio), step)]
    pipe.generate(chunks[0], language="<|ru|>", task="transcribe", word_timestamps=True)  # прогрев
    cpu0, t0 = proc.cpu_times(), time.perf_counter()
    texts: list[str] = []
    words_total = 0
    for chunk in chunks:
        res = pipe.generate(chunk, language="<|ru|>", task="transcribe", word_timestamps=True)
        texts.append(res.texts[0])
        words = res.words[0] if res.words else []
        words_total += len(words)
    wall = time.perf_counter() - t0
    cpu1 = proc.cpu_times()
    cpu_s = (cpu1.user - cpu0.user) + (cpu1.system - cpu0.system)
    cpu_pct = cpu_s / wall / psutil.cpu_count() * 100
    print(f"{device} {model.name}: {len(audio) / 16000:.0f} с аудио за {wall:.1f} с → {len(audio) / 16000 / wall:.1f}× RT;"
          f" CPU {cpu_pct:.1f}% машины; слов с таймкодами {words_total}; пик RAM {proc.memory_info().rss / 2**20:.0f} МБ")
    if words_total:
        w = res.words[0][0] if res.words and res.words[0] else None
        print(f"пример слова: {w.text!r} {w.start_ts:.2f}-{w.end_ts:.2f}" if w else "")
    for i, text in enumerate(texts[:4]):
        print(f"[{offset * 60 + i * CHUNK_S:.0f} с] {text.strip()}")


if __name__ == "__main__":
    main()
