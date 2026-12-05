"""Дособрать созвоны, оборванные падением: распознать недостающий хвост и собрать текст."""
from __future__ import annotations

import logging
from collections.abc import Iterator, Mapping
from pathlib import Path

from call_recorder.asr_handler import MIN_SPEECH_RMS, make_asr_handler
from call_recorder.config import OutputFormat
from call_recorder.finalize import finalize
from call_recorder.models import SpeechChunk, Track
from call_recorder.segment_store import SegmentStore, read_segments
from call_recorder.session import Session, find_unfinished, write_state
from call_recorder.speakers import WindowSource
from call_recorder.transcriber import Transcriber
from call_recorder.vad import Segmenter
from call_recorder.voice_store import VoiceStore, make_voice_handler, read_windows
from call_recorder.wav_writer import iter_wav_chunks, repair_wav

log = logging.getLogger("recovery")
_DEFAULT_RATE = 16000


def _iter_tail_chunks(session: Session, track: Track, after_s: float, vad_model: Path) -> Iterator[SpeechChunk]:
    """Стриминговая нарезка хвоста WAV чанками без загрузки многочасовой записи целиком в RAM."""
    path = session.mic_wav if track == "mic" else session.sys_wav
    if not path.is_file():
        return
    repair_wav(path)
    offset = int(after_s * _DEFAULT_RATE)
    segmenter: Segmenter | None = None
    actual_rate = _DEFAULT_RATE
    for block, rate in iter_wav_chunks(path, start_sample=offset):
        if segmenter is None:
            actual_rate = rate
            segmenter = Segmenter(track, vad_model, rate)
        for chunk in segmenter.feed(block):
            yield SpeechChunk(track, chunk.start + offset / actual_rate, chunk.samples)
    if segmenter is not None:
        for chunk in segmenter.flush():
            yield SpeechChunk(track, chunk.start + offset / actual_rate, chunk.samples)


def recover_tail(session: Session, transcriber: Transcriber, embedder: WindowSource, vad_model: Path,
                 min_rms: float | Mapping[Track, float] = MIN_SPEECH_RMS) -> int:
    """Распознать (и для собеседников — посчитать голос) звук после последнего сохранённого сегмента."""
    segments = read_segments(session.segments_path)
    store = SegmentStore(session.segments_path)
    voices = VoiceStore(session.voices_path)
    asr, voice = make_asr_handler(transcriber, store, min_rms), make_voice_handler(embedder, voices)
    voiced_until = max((w.end for w in read_windows(session.voices_path)), default=0.0)
    try:
        for track in ("mic", "sys"):
            done_until = max((s.end for s in segments if s.track == track), default=0.0)
            for chunk in _iter_tail_chunks(session, track, done_until, vad_model):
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
                       vad_model: Path, echo_threshold: float,
                       min_rms: float | Mapping[Track, float] = MIN_SPEECH_RMS,
                       ui_lang: str = "ru", output_format: OutputFormat = "txt") -> list[Path]:
    return recover_sessions(find_unfinished(recordings_dir), output_dir, transcriber, embedder, vad_model,
                            echo_threshold, min_rms=min_rms, ui_lang=ui_lang, output_format=output_format)


def recover_sessions(sessions: list[Session], output_dir: Path, transcriber: Transcriber, embedder: WindowSource,
                     vad_model: Path, echo_threshold: float,
                     min_rms: float | Mapping[Track, float] = MIN_SPEECH_RMS,
                     ui_lang: str = "ru", output_format: OutputFormat = "txt") -> list[Path]:
    """Дособрать сессии из снимка при запуске (не трогая созвон, начатый уже после запуска);
    сбой одной не мешает остальным."""
    ready: list[Path] = []
    for session in sessions:
        try:
            recover_tail(session, transcriber, embedder, vad_model, min_rms=min_rms)
            ready.append(finalize(session, output_dir, None, 0, echo_threshold, ui_lang=ui_lang,
                                  output_format=output_format))
        except (OSError, ValueError, RuntimeError) as exc:
            log.error("не удалось дособрать %s: %s", session.root, exc)
            write_state(session, "failed", error=str(exc))
    return ready
