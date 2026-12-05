"""Кто из собеседников где говорил: кластеризация эмбеддингов голоса после «Стопа»."""
from __future__ import annotations

from collections import Counter

import numpy as np
import numpy.typing as npt
import sherpa_onnx

from call_recorder.models import SpeakerTurn
from call_recorder.speakers import HOP_S, VoiceWindow

Labels = npt.NDArray[np.int64]
DEFAULT_MIN_SPEAKER_S = 15.0


def cluster_turns(windows: list[VoiceWindow], num_speakers: int | None, threshold: float = 0.7,
                  min_share: float = 0.05, min_speaker_s: float = DEFAULT_MIN_SPEAKER_S) -> list[SpeakerTurn]:
    """Один отрезок на окно; спикеры нумеруются с 0 по первому появлению."""
    if not windows:
        return []
    if num_speakers == 1 or len(windows) == 1:
        return [SpeakerTurn(w.start, w.end, 0) for w in windows]
    matrix = np.stack([w.embedding for w in windows]).astype(np.float32)
    if num_speakers is None:
        config = sherpa_onnx.FastClusteringConfig(num_clusters=-1, threshold=threshold)
    else:
        config = sherpa_onnx.FastClusteringConfig(num_clusters=min(num_speakers, len(windows)), threshold=threshold)
    labels = np.asarray(sherpa_onnx.FastClustering(config)(matrix), dtype=np.int64)
    if num_speakers is None:
        min_windows = min(min_share * labels.size, max(1.0, min_speaker_s / HOP_S))
        labels = _absorb_small(matrix, labels, min_windows)
    order: dict[int, int] = {}
    for label in labels.tolist():
        order.setdefault(label, len(order))
    return [SpeakerTurn(w.start, w.end, order[int(lab)]) for w, lab in zip(windows, labels, strict=True)]


def _absorb_small(matrix: npt.NDArray[np.float32], labels: Labels, min_windows: float) -> Labels:
    """Кластеры короче min_windows окон — шум; их окна уходят к ближайшему центроиду по косинусу."""
    labels = labels.copy()
    while True:
        counts = Counter(labels.tolist())
        small = [k for k, v in counts.items() if v < min_windows]
        if not small or len(counts) == 1:
            return labels
        victim = min(small, key=lambda k: counts[k])
        keep = [k for k in counts if k != victim]
        centroids = np.stack([matrix[labels == k].mean(axis=0) for k in keep])
        centroids /= np.linalg.norm(centroids, axis=1, keepdims=True)
        for index in np.where(labels == victim)[0]:
            labels[index] = keep[int(np.argmax(centroids @ matrix[index]))]
