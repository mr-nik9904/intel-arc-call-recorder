"""Один созвон: запись двух дорожек, распознавание и голоса по ходу, сборка текста после «Стопа»."""
from __future__ import annotations

import logging
import time
from collections.abc import Callable
from datetime import datetime
from pathlib import Path

from call_recorder.asr_handler import QuietCounter, make_asr_handler
from call_recorder.audio_guard import AudioGuard
from call_recorder.audio_route import remote_audio_missing
from call_recorder.audio_source import AudioSource
from call_recorder.chunk_worker import ChunkWorker
from call_recorder.config import Config
from call_recorder.finalize import finalize
from call_recorder.i18n import strings
from call_recorder.models import SpeechChunk, Track
from call_recorder.pause import PauseLog
from call_recorder.recorder import Recorder
from call_recorder.segment_store import SegmentStore
from call_recorder.session import Session, create_session, write_state
from call_recorder.speakers import WindowSource
from call_recorder.timeline import TrackTimeline
from call_recorder.track_pipeline import TrackPipeline
from call_recorder.transcriber import Transcriber
from call_recorder.vad import Segmenter
from call_recorder.voice_store import VoiceStore, make_voice_handler
from call_recorder.wav_writer import StreamingWavWriter

log = logging.getLogger("call")
WORKER_TIMEOUT_S = 600.0


class _Started:
    """Всё, что живёт только во время одного созвона."""

    def __init__(self, session: Session, transcriber: Transcriber, embedder: WindowSource,
                 min_rms: dict[Track, float]) -> None:
        self.session = session
        self.store = SegmentStore(session.segments_path)
        self.voices = VoiceStore(session.voices_path)
        self.quiet = QuietCounter()
        self.asr = ChunkWorker("asr", make_asr_handler(transcriber, self.store, min_rms, self.quiet))
        self.voice = ChunkWorker("voice", make_voice_handler(embedder, self.voices))
        self.asr.start()
        self.voice.start()

    def submit_remote(self, chunk: SpeechChunk) -> None:
        self.asr.submit(chunk)
        self.voice.submit(chunk)


class CallSession:
    def __init__(self, cfg: Config, source_factory: Callable[[Track], AudioSource], transcriber: Transcriber,
                 embedder: WindowSource, vad_model: Path, device_changed: Callable[[], bool] | None = None,
                 refresh_host: Callable[[], None] | None = None, clock: Callable[[], float] = time.monotonic,
                 guard: AudioGuard | None = None) -> None:
        self._cfg = cfg
        self._factory = source_factory
        self._transcriber = transcriber
        self._embedder = embedder
        self._vad_model = vad_model
        self._device_changed = device_changed
        self._refresh_host = refresh_host
        self._clock = clock
        self._guard = guard
        self._run: _Started | None = None
        self._recorder: Recorder | None = None
        self._sys: TrackPipeline | None = None
        self._duration = 0.0

    @property
    def session(self) -> Session:
        if self._run is None:
            raise RuntimeError("Созвон не начат")
        return self._run.session

    def start(self) -> None:
        rms_map: dict[Track, float] = {"mic": self._cfg.effective_rms("mic"), "sys": self._cfg.effective_rms("sys")}
        run = _Started(create_session(self._cfg.recordings_dir, datetime.now()), self._transcriber, self._embedder,
                       rms_map)
        pauses = PauseLog(run.session.pauses_path)
        mic_pipe: TrackPipeline | None = None
        sys_pipe: TrackPipeline | None = None
        try:
            mic_pipe = self._pipeline(run.session, "mic", run.asr.submit, pauses)
            sys_pipe = self._pipeline(run.session, "sys", run.submit_remote, pauses)
            self._sys = sys_pipe
            if self._guard is not None:
                self._guard.bind(lambda: sys_pipe.last_signal_at, lambda: mic_pipe.last_signal_at)
            device_changed = self._guard.changed if self._guard is not None else self._device_changed
            recorder = Recorder(mic_pipe, sys_pipe, self._clock, device_changed=device_changed,
                                refresh_host=self._refresh_host, pauses=pauses)
            recorder.start()
        except Exception as exc:
            self._cleanup_failed_start(run, pauses, mic_pipe, sys_pipe, str(exc))
            raise
        self._run = run
        self._recorder = recorder
        log.info("созвон пишется в %s", run.session.root)

    def _cleanup_failed_start(self, run: _Started, pauses: PauseLog, mic: TrackPipeline | None,
                              sys: TrackPipeline | None, reason: str) -> None:
        for pipe in (mic, sys):
            if pipe is not None:
                try:
                    pipe.stop()
                except Exception:
                    log.exception("ошибка очистки дорожки после сбоя старта")
        pauses.close()
        for worker in (run.asr, run.voice):
            worker.finish(5.0)
        run.store.close()
        run.voices.close()
        try:
            write_state(run.session, "failed", reason)
        except Exception:
            log.exception("не удалось пометить неудавшуюся сессию failed")

    @property
    def paused(self) -> bool:
        return self._recorder is not None and self._recorder.paused

    @property
    def paused_since(self) -> float | None:
        return self._recorder.paused_since if self._recorder is not None else None

    @property
    def last_speech_at(self) -> float:
        return self._recorder.last_speech_at if self._recorder is not None else 0.0

    def stop(self) -> float:
        if self._recorder is None:
            raise RuntimeError("Созвон не начат")
        self._duration = self._recorder.stop()
        return self._duration

    @property
    def remote_missing(self) -> bool:
        """Собеседники не попали на запись: длинный созвон и цифровая тишина на sys."""
        if self._sys is None:
            return False
        return remote_audio_missing(self._sys.signal_rms, self._duration)

    def toggle_pause(self) -> bool:
        """Пауза ↔ продолжение; True — запись теперь на паузе (звук не пишется и не распознаётся)."""
        if self._recorder is None:
            raise RuntimeError("Созвон не начат")
        return self._recorder.toggle_pause()

    def park(self) -> None:
        """Распознавание недоступно или выход во время записи: закрыть хранилища, сессию оставить незавершённой —
        при следующем запуске с рабочей моделью она расшифруется целиком."""
        run = self._run
        if run is None:
            raise RuntimeError("Созвон не начат")
        for worker in (run.asr, run.voice):
            worker.finish(10.0)
        run.store.close()
        run.voices.close()
        log.warning("созвон %s отложен до следующего запуска", run.session.root.name)

    def finish(self, num_speakers: int | None) -> Path:
        """Дождаться распознавания хвоста и собрать текст; вернуть путь файла в «Загрузках»."""
        run = self._run
        if run is None:
            raise RuntimeError("Созвон не начат")
        asr_failed = run.asr.failed
        if not run.asr.finish(WORKER_TIMEOUT_S):
            asr_failed += run.asr.pending
        if not run.voice.finish(WORKER_TIMEOUT_S):
            log.warning("voice: не успел обработать %d кусков за %.0f с", run.voice.pending, WORKER_TIMEOUT_S)
        run.store.close()
        run.voices.close()
        notes = self._quiet_notes(run.quiet)
        if self.remote_missing:
            log.warning("в созвоне %s нет голоса собеседников", run.session.root.name)
            notes += (strings(self._cfg.ui_language).note_missing,)
        return finalize(run.session, self._cfg.output_dir, num_speakers, asr_failed, self._cfg.echo_similarity,
                        notes, ui_lang=self._cfg.ui_language, output_format=self._cfg.output_format)

    def _quiet_notes(self, quiet: QuietCounter) -> tuple[str, ...]:
        dropped, total = quiet.quiet("mic"), quiet.total("mic")
        mic_rms = self._cfg.effective_rms("mic")
        if total and dropped / total > 0.3:
            log.warning("микрофон: %d из %d фраз тише порога %.4f", dropped, total, mic_rms)
        if quiet.all_quiet("mic"):
            return (strings(self._cfg.ui_language).quiet_mic_fmt.format(total=total, rms=mic_rms),)
        return ()

    def _pipeline(self, session: Session, track: Track, submit: Callable[[SpeechChunk], None],
                  pauses: PauseLog) -> TrackPipeline:
        wav_path = session.mic_wav if track == "mic" else session.sys_wav
        return TrackPipeline(track, lambda: self._factory(track), StreamingWavWriter(wav_path),
                             Segmenter(track, self._vad_model), submit, TrackTimeline(self._clock), self._clock,
                             muted=pauses.covers)
