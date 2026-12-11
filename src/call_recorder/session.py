"""Папка одной записи созвона и её состояние в meta.json."""
from __future__ import annotations

import json
import logging
import os
import shutil
from dataclasses import dataclass
from datetime import datetime, timedelta
from pathlib import Path
from typing import Literal, cast, get_args

log = logging.getLogger("session")

SessionState = Literal["recording", "finalizing", "done", "failed"]
_UNFINISHED: tuple[SessionState, ...] = ("recording", "finalizing")


@dataclass(frozen=True)
class Session:
    root: Path

    @property
    def mic_wav(self) -> Path:
        return self.root / "mic.wav"

    @property
    def sys_wav(self) -> Path:
        return self.root / "sys.wav"

    @property
    def segments_path(self) -> Path:
        return self.root / "segments.jsonl"

    @property
    def voices_path(self) -> Path:
        return self.root / "sys_voices.jsonl"

    @property
    def pauses_path(self) -> Path:
        return self.root / "pauses.jsonl"

    @property
    def meta_path(self) -> Path:
        return self.root / "meta.json"


@dataclass(frozen=True)
class SessionMeta:
    state: SessionState
    started_at: datetime
    error: str | None
    warning: str | None = None


def create_session(recordings_dir: Path, started_at: datetime) -> Session:
    """Новая папка `ГГГГ-ММ-ДД_ЧЧ-ММ-СС` (при совпадении — суффикс _2, _3…)."""
    recordings_dir.mkdir(parents=True, exist_ok=True)
    base = started_at.strftime("%Y-%m-%d_%H-%M-%S")
    for n in range(1, 1000):
        root = recordings_dir / (base if n == 1 else f"{base}_{n}")
        try:
            root.mkdir()
        except FileExistsError:
            continue
        session = Session(root)
        _write_meta(session, SessionMeta("recording", started_at, None))
        return session
    raise RuntimeError(f"Не удалось создать папку записи в {recordings_dir}")


def write_state(session: Session, state: SessionState, error: str | None = None,
                warning: str | None = None) -> None:
    meta = read_meta(session)
    _write_meta(session, SessionMeta(state, meta.started_at, error, warning))


def read_meta(session: Session) -> SessionMeta:
    data = json.loads(session.meta_path.read_text(encoding="utf-8"))
    state = data["state"]
    if state not in get_args(SessionState):
        raise ValueError(f"Неизвестное состояние {state!r} в {session.meta_path}")
    error = data.get("error")
    warning = data.get("warning")
    return SessionMeta(cast(SessionState, state), datetime.fromisoformat(data["started_at"]),
                       str(error) if error is not None else None,
                       str(warning) if warning is not None else None)


def find_unfinished(recordings_dir: Path) -> list[Session]:
    """Сессии, оборванные на записи или сборке, от старых к новым."""
    if not recordings_dir.is_dir():
        return []
    found: list[tuple[datetime, Session]] = []
    for root in sorted(p for p in recordings_dir.iterdir() if p.is_dir()):
        session = Session(root)
        if not session.meta_path.is_file():
            continue
        try:
            meta = read_meta(session)
        except (ValueError, KeyError, OSError) as exc:
            log.warning("пропускаю папку %s: повреждён meta.json (%s)", root, exc)
            continue
        if meta.state in _UNFINISHED:
            found.append((meta.started_at, session))
    return [s for _, s in sorted(found, key=lambda item: item[0])]


def prune_old_sessions(recordings_dir: Path, keep_days: int, now: datetime | None = None) -> int:
    """Удалить завершённые (done) папки созвонов старше keep_days дней; незавершённые/failed не трогаем."""
    if keep_days <= 0 or not recordings_dir.is_dir():
        return 0
    cutoff = (now or datetime.now()) - timedelta(days=keep_days)
    removed = 0
    for root in sorted(p for p in recordings_dir.iterdir() if p.is_dir()):
        session = Session(root)
        if not session.meta_path.is_file():
            continue
        try:
            meta = read_meta(session)
        except (ValueError, KeyError, OSError):
            continue
        if meta.state == "done" and meta.started_at < cutoff:
            try:
                shutil.rmtree(root)
                removed += 1
            except OSError as exc:
                log.warning("не удалось удалить старую запись %s: %s", root, exc)
    if removed:
        log.info("удалено старых завершённых записей (>%d дн.): %d", keep_days, removed)
    return removed


def _write_meta(session: Session, meta: SessionMeta) -> None:
    payload = {"state": meta.state, "started_at": meta.started_at.isoformat(), "error": meta.error,
               "warning": meta.warning}
    tmp = session.meta_path.with_suffix(".tmp")
    tmp.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
    os.replace(tmp, session.meta_path)
