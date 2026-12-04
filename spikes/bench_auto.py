"""Спайк: авто-число спикеров = порог + поглощение мелких кластеров (throwaway)."""
import sys, wave
from collections import Counter
import numpy as np
import sherpa_onnx

def embed(path, model):
    with wave.open(path) as w:
        a = np.frombuffer(w.readframes(w.getnframes()), dtype=np.int16).astype(np.float32) / 32768
    ex = sherpa_onnx.SpeakerEmbeddingExtractor(sherpa_onnx.SpeakerEmbeddingExtractorConfig(model=model, num_threads=8))
    X = []
    for i in range(0, len(a) - 64000, 32000):
        s = a[i:i + 64000]
        if np.sqrt(np.mean(s ** 2)) < 0.005: continue
        st = ex.create_stream(); st.accept_waveform(16000, s); st.input_finished()
        v = np.array(ex.compute(st), dtype=np.float32); X.append(v / np.linalg.norm(v))
    return np.stack(X)

def absorb(X, labels, min_share):
    labels = np.array(labels)
    while True:
        c = Counter(labels.tolist()); small = [k for k, v in c.items() if v < min_share * len(labels)]
        if not small or len(c) == 1: return labels
        k = min(small, key=lambda k: c[k]); big = [j for j in c if j != k]
        cents = {j: X[labels == j].mean(0) for j in big}
        for i in np.where(labels == k)[0]:
            labels[i] = max(big, key=lambda j: float(X[i] @ cents[j]) / np.linalg.norm(cents[j]))

for path in sys.argv[2:]:
    X = embed(path, sys.argv[1])
    for thr in (0.6, 0.7, 0.8, 0.9):
        lab = sherpa_onnx.FastClustering(sherpa_onnx.FastClusteringConfig(num_clusters=-1, threshold=thr))(X)
        for ms in (0.05, 0.08):
            out = Counter(absorb(X, lab, ms).tolist())
            print(f"{path[-12:]} thr={thr} min={ms}: raw {len(set(lab))} → {len(out)} спикеров, доли {[round(v*2/60,1) for _, v in out.most_common()]} мин")
