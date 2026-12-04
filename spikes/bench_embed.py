"""Спайк: стоимость эмбеддингов WeSpeaker на окнах 1.5 с и кластеризации (throwaway)."""
import sys, time, wave
from collections import Counter
from pathlib import Path
import numpy as np
import sherpa_onnx

wav, model, threads = Path(sys.argv[1]), Path(sys.argv[2]), int(sys.argv[3])
with wave.open(str(wav)) as w:
    audio = np.frombuffer(w.readframes(w.getnframes()), dtype=np.int16).astype(np.float32) / 32768
ex = sherpa_onnx.SpeakerEmbeddingExtractor(sherpa_onnx.SpeakerEmbeddingExtractorConfig(model=str(model), num_threads=threads))
win, hop = int(1.5 * 16000), int(0.75 * 16000)
rms_gate = 0.005
embs, starts = [], []
t0 = time.perf_counter()
for i in range(0, len(audio) - win, hop):
    seg = audio[i:i + win]
    if np.sqrt(np.mean(seg ** 2)) < rms_gate:
        continue
    st = ex.create_stream(); st.accept_waveform(16000, seg); st.input_finished()
    embs.append(np.array(ex.compute(st), dtype=np.float32)); starts.append(i / 16000)
t_emb = time.perf_counter() - t0
X = np.stack(embs)
print(f"аудио {len(audio)/16000/60:.1f} мин, окон {len(X)}, dim {X.shape[1]}, эмбеддинги {t_emb:.0f} с ({t_emb/(len(audio)/16000)*100:.1f}% от длительности) на {threads} потоках")
for n, thr in ((3, 0.5), (-1, 0.5), (-1, 0.7), (-1, 0.8)):
    t1 = time.perf_counter()
    labels = sherpa_onnx.FastClustering(sherpa_onnx.FastClusteringConfig(num_clusters=n, threshold=thr))(X)
    c = Counter(labels)
    print(f"кластеризация n={n} thr={thr}: {time.perf_counter()-t1:.2f} с, кластеров {len(c)}, доли {[round(v*0.75/60,1) for _, v in c.most_common(5)]} мин")
