"""Сборка итогового текста после «Стопа»: сегменты + голоса → txt в «Загрузках»."""
from __future__ import annotations

import logging
import os
from dataclasses import replace
from pathlib import Path

from call_recorder.assemble import assemble
from call_recorder.audio_route import REMOTE_MIN_DURATION_S, remote_audio_missing
from call_recorder.clustering import cluster_turns
from call_recorder.config import OutputFormat
from call_recorder.i18n import strings
from call_recorder.pause import read_pauses
from call_recorder.render import output_path, render
from call_recorder.segment_store import read_segments
from call_recorder.session import Session, read_meta, write_state
from call_recorder.text_normalize import normalize_text
from call_recorder.voice_store import read_windows
from call_recorder.wav_writer import repair_wav, wav_rms

log = logging.getLogger("finalize")


def finalize(session: Session, output_dir: Path, num_speakers: int | None, failed_chunks: int,
             echo_threshold: float, notes: tuple[str, ...] = (), ui_lang: str = "ru",
             output_format: OutputFormat = "txt") -> Path:
    """Вернуть путь готового файла; при ошибке сессия помечается failed, записи остаются на месте."""
    write_state(session, "finalizing")
    try:
        path, warning = _build(session, output_dir, num_speakers, failed_chunks, echo_threshold, notes,
                               ui_lang, output_format)
    except Exception as exc:
        write_state(session, "failed", error=str(exc))
        log.exception("сборка %s не удалась, записи сохранены", session.root)
        raise
    write_state(session, "done", warning=warning)
    if warning is not None:
        log.warning("расшифровка без голоса собеседников: %s", path)
    log.info("расшифровка готова: %s", path)
    return path


def _build(session: Session, output_dir: Path, num_speakers: int | None, failed_chunks: int,
           echo_threshold: float, extra_notes: tuple[str, ...], ui_lang: str,
           output_format: OutputFormat) -> tuple[Path, str | None]:
    duration = max((repair_wav(p) for p in (session.mic_wav, session.sys_wav) if p.is_file()), default=0.0)
    segments = read_segments(session.segments_path)
    has_remote = any(s.track == "sys" for s in segments)
    turns = cluster_turns(read_windows(session.voices_path), num_speakers) if has_remote else []
    lines = assemble(segments, turns, echo_threshold, ui_lang=ui_lang)
    normalized = []
    for line in lines:
        text = normalize_text(line.text)
        if text:
            normalized.append(replace(line, text=text))
    lines = normalized
    tr = strings(ui_lang)
    warning: str | None = None
    if (not has_remote and duration >= REMOTE_MIN_DURATION_S and session.sys_wav.is_file()
            and remote_audio_missing(wav_rms(session.sys_wav), duration)):
        warning = tr.note_missing
    notes = ([tr.unrecognized_fmt.format(n=failed_chunks)] if failed_chunks else []) + list(extra_notes)
    if warning is not None:
        notes.append(warning)
    pauses = read_pauses(session.pauses_path, duration)
    started = read_meta(session).started_at
    text = render(lines, started, duration, notes, pauses, ui_lang=ui_lang, fmt=output_format)
    output_dir.mkdir(parents=True, exist_ok=True)
    target = output_path(output_dir, started, ui_lang=ui_lang, fmt=output_format)
    tmp = target.with_name(target.name + ".tmp")
    tmp.write_text(text, encoding="utf-8")
    os.replace(tmp, target)
    return target, warning
