"""Один созвон: запись двух дорожек, распознавание и голоса по ходу, сборка текста после «Стопа»."""
from __future__ import annotations

import logging
import time
from collections.abc import Callable
from datetime import datetime
from pathlib import Path

from call_recorder.asr_handler import QuietCounter, make_asr_handler
from call_recorder.audio_source import AudioSource
from call_recorder.chunk_worker import ChunkWorker
from call_recorder.config import Config
from call_recorder.finalize import finalize
from call_recorder.models import SpeechChunk, Track
from call_recorder.pause import PauseLog
from call_recorder.recorder import Recorder
from call_recorder.segment_store import SegmentStore
from call_recorder.session import Session, create_session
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
                 min_rms: float) -> None:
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
                 refresh_host: Callable[[], None] | None = None, clock: Callable[[], float] = time.monotonic) -> None:
        self._cfg = cfg
        self._factory = source_factory
        self._transcriber = transcriber
        self._embedder = embedder
        self._vad_model = vad_model
        self._device_changed = device_changed
        self._refresh_host = refresh_host
        self._clock = clock
        self._run: _Started | None = None
        self._recorder: Recorder | None = None

    @property
    def session(self) -> Session:
        if self._run is None:
            raise RuntimeError("Созвон не начат")
        return self._run.session

    def start(self) -> None:
        run = _Started(create_session(self._cfg.recordings_dir, datetime.now()), self._transcriber, self._embedder,
                       self._cfg.min_speech_rms)
        self._run = run
        pauses = PauseLog(run.session.pauses_path)
        self._recorder = Recorder(self._pipeline(run.session, "mic", run.asr.submit, pauses),
                                  self._pipeline(run.session, "sys", run.submit_remote, pauses),
                                  self._clock, device_changed=self._device_changed, refresh_host=self._refresh_host,
                                  pauses=pauses)
        self._recorder.start()
        log.info("созвон пишется в %s", run.session.root)

    def stop(self) -> float:
        if self._recorder is None:
            raise RuntimeError("Созвон не начат")
        return self._recorder.stop()

    def toggle_pause(self) -> bool:
        """Пауза ↔ продолжение; True — запись теперь на паузе (звук не пишется и не распознаётся)."""
        if self._recorder is None:
            raise RuntimeError("Созвон не начат")
        return self._recorder.toggle_pause()

    def park(self) -> None:
        """Распознавание недоступно: закрыть хранилища, сессию оставить незавершённой —
        при следующем запуске с рабочей моделью она расшифруется целиком."""
        run = self._run
        if run is None:
            raise RuntimeError("Созвон не начат")
        for worker in (run.asr, run.voice):
            worker.finish(WORKER_TIMEOUT_S)
        run.store.close()
        run.voices.close()
        log.warning("созвон %s отложен до следующего запуска", run.session.root.name)

    def finish(self, num_speakers: int | None) -> Path:
        """Дождаться распознавания хвоста и собрать текст; вернуть путь файла в «Загрузках»."""
        run = self._run
        if run is None:
            raise RuntimeError("Созвон не начат")
        failed = 0
        for worker in (run.asr, run.voice):
            if not worker.finish(WORKER_TIMEOUT_S):
                failed += worker.pending
        failed += run.asr.failed
        run.store.close()
        run.voices.close()
        return finalize(run.session, self._cfg.output_dir, num_speakers, failed, self._cfg.echo_similarity,
                        self._quiet_notes(run.quiet))

    def _quiet_notes(self, quiet: QuietCounter) -> tuple[str, ...]:
        dropped, total = quiet.quiet("mic"), quiet.total("mic")
        if total and dropped / total > 0.3:
            log.warning("микрофон: %d из %d фраз тише порога %.4f", dropped, total, self._cfg.min_speech_rms)
        if quiet.all_quiet("mic"):
            return (f"Микрофон: все {total} фраз тише порога распознавания — проверьте уровень микрофона "
                    f"или уменьшите min_speech_rms в config.toml (сейчас {self._cfg.min_speech_rms}).",)
        return ()

    def _pipeline(self, session: Session, track: Track, submit: Callable[[SpeechChunk], None],
                  pauses: PauseLog) -> TrackPipeline:
        wav_path = session.mic_wav if track == "mic" else session.sys_wav
        return TrackPipeline(track, lambda: self._factory(track), StreamingWavWriter(wav_path),
                             Segmenter(track, self._vad_model), submit, TrackTimeline(self._clock), self._clock,
                             muted=pauses.covers)
