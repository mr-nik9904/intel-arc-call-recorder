"""Дособрать созвоны, оборванные падением: распознать недостающий хвост и собрать текст."""
from __future__ import annotations

import logging
from pathlib import Path

from call_recorder.asr_handler import make_asr_handler
from call_recorder.finalize import finalize
from call_recorder.models import SpeechChunk, Track
from call_recorder.segment_store import SegmentStore, read_segments
from call_recorder.session import Session, find_unfinished, write_state
from call_recorder.speakers import WindowSource
from call_recorder.transcriber import Transcriber
from call_recorder.vad import Segmenter
from call_recorder.voice_store import VoiceStore, make_voice_handler, read_windows
from call_recorder.wav_writer import read_wav, repair_wav

log = logging.getLogger("recovery")


def _tail_chunks(session: Session, track: Track, after_s: float, vad_model: Path) -> list[SpeechChunk]:
    path = session.mic_wav if track == "mic" else session.sys_wav
    if not path.is_file():
        return []
    repair_wav(path)
    samples, rate = read_wav(path)
    segmenter = Segmenter(track, vad_model, rate)
    offset = int(after_s * rate)
    found = segmenter.feed(samples[offset:]) + segmenter.flush()
    return [SpeechChunk(track, c.start + offset / rate, c.samples) for c in found]


def recover_tail(session: Session, transcriber: Transcriber, embedder: WindowSource, vad_model: Path) -> int:
    """Распознать (и для собеседников — посчитать голос) звук после последнего сохранённого сегмента."""
    segments = read_segments(session.segments_path)
    store = SegmentStore(session.segments_path)
    voices = VoiceStore(session.voices_path)
    asr, voice = make_asr_handler(transcriber, store), make_voice_handler(embedder, voices)
    voiced_until = max((w.end for w in read_windows(session.voices_path)), default=0.0)
    try:
        for track in ("mic", "sys"):
            done_until = max((s.end for s in segments if s.track == track), default=0.0)
            for chunk in _tail_chunks(session, track, done_until, vad_model):
                asr(chunk)
                if track == "sys" and chunk.start >= voiced_until:
                    voice(chunk)
    finally:
        store.close()
        voices.close()
    added = len(read_segments(session.segments_path)) - len(segments)
    log.info("%s: дораспознано сегментов: %d", session.root.name, added)
    return added


def recover_unfinished(recordings_dir: Path, output_dir: Path, transcriber: Transcriber, embedder: WindowSource,
                       vad_model: Path, echo_threshold: float) -> list[Path]:
    return recover_sessions(find_unfinished(recordings_dir), output_dir, transcriber, embedder, vad_model,
                            echo_threshold)


def recover_sessions(sessions: list[Session], output_dir: Path, transcriber: Transcriber, embedder: WindowSource,
                     vad_model: Path, echo_threshold: float) -> list[Path]:
    """Дособрать сессии из снимка при запуске (не трогая созвон, начатый уже после запуска);
    сбой одной не мешает остальным."""
    ready: list[Path] = []
    for session in sessions:
        try:
            recover_tail(session, transcriber, embedder, vad_model)
            ready.append(finalize(session, output_dir, None, 0, echo_threshold))
        except (OSError, ValueError, RuntimeError) as exc:
            log.error("не удалось дособрать %s: %s", session.root, exc)
            write_state(session, "failed", error=str(exc))
    return ready
