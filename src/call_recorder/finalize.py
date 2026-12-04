"""Сборка итогового текста после «Стопа»: сегменты + голоса → txt в «Загрузках»."""
from __future__ import annotations

import logging
import os
from pathlib import Path

from call_recorder.assemble import assemble
from call_recorder.clustering import cluster_turns
from call_recorder.pause import read_pauses
from call_recorder.render import output_path, render
from call_recorder.segment_store import read_segments
from call_recorder.session import Session, read_meta, write_state
from call_recorder.voice_store import read_windows
from call_recorder.wav_writer import repair_wav

log = logging.getLogger("finalize")


def finalize(session: Session, output_dir: Path, num_speakers: int | None, failed_chunks: int,
             echo_threshold: float, notes: tuple[str, ...] = ()) -> Path:
    """Вернуть путь готового файла; при ошибке сессия помечается failed, записи остаются на месте."""
    write_state(session, "finalizing")
    try:
        path = _build(session, output_dir, num_speakers, failed_chunks, echo_threshold, notes)
    except Exception as exc:
        write_state(session, "failed", error=str(exc))
        log.exception("сборка %s не удалась, записи сохранены", session.root)
        raise
    write_state(session, "done")
    log.info("расшифровка готова: %s", path)
    return path


def _build(session: Session, output_dir: Path, num_speakers: int | None, failed_chunks: int,
           echo_threshold: float, extra_notes: tuple[str, ...]) -> Path:
    duration = max((repair_wav(p) for p in (session.mic_wav, session.sys_wav) if p.is_file()), default=0.0)
    segments = read_segments(session.segments_path)
    has_remote = any(s.track == "sys" for s in segments)
    turns = cluster_turns(read_windows(session.voices_path), num_speakers) if has_remote else []
    lines = assemble(segments, turns, echo_threshold)
    notes = ([f"Не распознано фрагментов: {failed_chunks}"] if failed_chunks else []) + list(extra_notes)
    pauses = read_pauses(session.pauses_path, duration)
    text = render(lines, read_meta(session).started_at, duration, notes, pauses)
    output_dir.mkdir(parents=True, exist_ok=True)
    target = output_path(output_dir, read_meta(session).started_at)
    tmp = target.with_name(target.name + ".tmp")
    tmp.write_text(text, encoding="utf-8")
    os.replace(tmp, target)
    return target
