"""Спайк: длина окна эмбеддинга и сглаживание меток против эталона pyannote (throwaway)."""
import json, sys, time, wave
from collections import Counter
from pathlib import Path
import numpy as np
import sherpa_onnx

wav, model, ref = Path(sys.argv[1]), Path(sys.argv[2]), Path(sys.argv[3])
with wave.open(str(wav)) as w:
    audio = np.frombuffer(w.readframes(w.getnframes()), dtype=np.int16).astype(np.float32) / 32768
ex = sherpa_onnx.SpeakerEmbeddingExtractor(sherpa_onnx.SpeakerEmbeddingExtractorConfig(model=str(model), num_threads=8))
# эталон: отрезки старой диаризации pyannote (json от transcribe.py --speakers 3)
data = json.loads(ref.read_text(encoding="utf-8"))
turns = data["turns"] if isinstance(data, dict) and "turns" in data else data
def ref_label(t):
    for tr in turns:
        if tr["start"] <= t < tr["end"]:
            return tr["speaker"]
    return None
for win_s, hop_s in ((1.5, 0.75), (3.0, 1.0), (4.0, 2.0)):
    win, hop = int(win_s * 16000), int(hop_s * 16000)
    X, mids = [], []
    for i in range(0, len(audio) - win, hop):
        seg = audio[i:i + win]
        if np.sqrt(np.mean(seg ** 2)) < 0.005:
            continue
        st = ex.create_stream(); st.accept_waveform(16000, seg); st.input_finished()
        v = np.array(ex.compute(st), dtype=np.float32); X.append(v / np.linalg.norm(v)); mids.append((i + win / 2) / 16000)
    X = np.stack(X)
    labels = sherpa_onnx.FastClustering(sherpa_onnx.FastClusteringConfig(num_clusters=3, threshold=0.5))(X)
    pairs = [(ref_label(m), l) for m, l in zip(mids, labels) if ref_label(m) is not None]
    # согласие: лучшая перестановка через мажоритарное сопоставление
    conf = Counter(pairs)
    best = {}
    for (r, l), c in conf.most_common():
        if r not in best and l not in best.values():
            best[r] = l
    agree = sum(c for (r, l), c in conf.items() if best.get(r) == l) / max(1, len(pairs))
    print(f"окно {win_s}/{hop_s}: окон {len(X)}, доли {[round(v*hop_s/60,1) for _, v in Counter(labels).most_common()]} мин, согласие с pyannote {agree:.0%}")
