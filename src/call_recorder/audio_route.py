"""Реальное устройство вывода созвона: выбор loopback по активности приложений и пикам звука."""
from __future__ import annotations

import ctypes
import logging
from _ctypes import COMError
from collections.abc import Sequence
from dataclasses import dataclass

log = logging.getLogger("route")
MIN_PEAK = 0.0005
REMOTE_SILENCE_LEVEL = 0.0001
REMOTE_MIN_DURATION_S = 30.0
_SKIP_PROCESSES = frozenset({"python.exe", "pythonw.exe", "opencode.exe", "system sounds"})
_MEETING_PROCESSES = (
    "telemost", "zoom", "teams", "webex", "discord", "slack", "jitsi",
    "chrome", "msedge", "firefox", "browser", "opera", "brave",
)


@dataclass(frozen=True)
class SessionInfo:
    pid: int
    process: str
    active: bool


@dataclass(frozen=True)
class RenderDevice:
    id: str
    name: str
    peak: float
    sessions: tuple[SessionInfo, ...]


def is_meeting_process(name: str) -> bool:
    process = name.casefold()
    return any(token in process for token in _MEETING_PROCESSES)


def remote_audio_missing(rms: float, duration_s: float, min_duration_s: float = REMOTE_MIN_DURATION_S) -> bool:
    """Собеседники не записались: длинный созвон и цифровая тишина на дорожке sys."""
    return duration_s >= min_duration_s and rms <= REMOTE_SILENCE_LEVEL


def _session_score(session: SessionInfo, preferred_pids: frozenset[int]) -> float:
    score = 0.0
    if session.pid in preferred_pids:
        score += 200.0
    if is_meeting_process(session.process):
        score += 40.0
        if session.active:
            score += 100.0
    elif session.active:
        score += 20.0
    return score


def select_device(devices: Sequence[RenderDevice], *, default_ids: frozenset[str],
                  preferred_pids: frozenset[int] = frozenset(), min_peak: float = MIN_PEAK) -> RenderDevice | None:
    """Выбрать устройство, куда реально идёт звук; при полной тишине — устройство по умолчанию."""
    best: RenderDevice | None = None
    best_score = -1.0
    for device in devices:
        sessions = tuple(s for s in device.sessions
                         if s.pid != 0 and s.process.casefold() not in _SKIP_PROCESSES)
        active = tuple(s for s in sessions if s.active)
        has_signal = device.peak >= min_peak
        has_meeting = any(is_meeting_process(s.process) for s in sessions)
        eligible = has_signal or active or (has_meeting and device.id in default_ids)
        if not eligible and device.id not in default_ids:
            continue
        score = min(device.peak, 1.0) * 1000.0
        score += sum(_session_score(s, preferred_pids) for s in sessions)
        if device.id in default_ids:
            score += 10.0
        if score > best_score:
            best, best_score = device, score
    if best is not None:
        return best
    return next((d for d in devices if d.id in default_ids), None)


def foreground_pid() -> int | None:
    """PID окна, которое было активно в момент старта записи."""
    try:
        hwnd = ctypes.windll.user32.GetForegroundWindow()
        pid = ctypes.c_ulong()
        ctypes.windll.user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        return int(pid.value) or None
    except (AttributeError, OSError) as exc:
        log.warning("не удалось узнать активное окно: %s", exc)
        return None


def default_render_ids() -> frozenset[str]:
    """ID устройств вывода для всех трёх ролей Windows: консоль, мультимедиа, связь."""
    import comtypes
    from pycaw.constants import CLSID_MMDeviceEnumerator
    from pycaw.pycaw import IMMDeviceEnumerator

    from call_recorder.com import ensure_com

    ensure_com()
    ids: set[str] = set()
    try:
        enumerator = comtypes.CoCreateInstance(
            CLSID_MMDeviceEnumerator, IMMDeviceEnumerator, comtypes.CLSCTX_INPROC_SERVER
        )
        for role in (0, 1, 2):
            try:
                ids.add(str(enumerator.GetDefaultAudioEndpoint(0, role).GetId()))
            except (OSError, COMError) as exc:
                log.debug("роль %s без устройства вывода: %s", role, exc)
    except (OSError, COMError) as exc:
        log.warning("не удалось перечислить устройства по умолчанию: %s", exc)
    return frozenset(ids)


def _peak(dev: object) -> float:
    import comtypes
    from pycaw.pycaw import IAudioMeterInformation

    try:
        iface = dev.Activate(IAudioMeterInformation._iid_, comtypes.CLSCTX_ALL, None)  # type: ignore[attr-defined]
        meter = iface.QueryInterface(IAudioMeterInformation)
        return float(meter.GetPeakValue())
    except (OSError, COMError) as exc:
        log.debug("пик устройства недоступен: %s", exc)
        return 0.0


def _sessions(dev: object) -> tuple[SessionInfo, ...]:
    from pycaw.api.audiopolicy import IAudioSessionControl2
    from pycaw.utils import AudioSession

    result: list[SessionInfo] = []
    try:
        manager = dev.AudioSessionManager  # type: ignore[attr-defined]
        enumerator = manager.GetSessionEnumerator()
        for index in range(enumerator.GetCount()):
            ctl = enumerator.GetSession(index)
            ctl2 = ctl.QueryInterface(IAudioSessionControl2)
            session = AudioSession(ctl2)
            pid = int(session.ProcessId)
            try:
                process = session.Process
                name = process.name() if process is not None else ("System Sounds" if pid == 0 else "")
            except Exception as exc:  # psutil AccessDenied и гонка завершения процесса
                log.debug("имя процесса pid=%s недоступно: %s", pid, exc)
                name = ""
            result.append(SessionInfo(pid=pid, process=name, active=int(session.State) == 1))
    except Exception as exc:  # COM и psutil отдают разные типы ошибок
        log.warning("не удалось перечислить сессии устройства: %s", exc)
    return tuple(result)


def probe_render_devices() -> tuple[RenderDevice, ...]:
    """Снимок активных устройств вывода: имена, пики и звуковые сессии приложений."""
    from pycaw.constants import EDataFlow
    from pycaw.pycaw import AudioUtilities

    from call_recorder.com import ensure_com

    ensure_com()
    try:
        devices = AudioUtilities.GetAllDevices(EDataFlow.eRender.value, 1)
    except Exception as exc:
        log.warning("не удалось перечислить устройства вывода: %s", exc)
        return ()
    result: list[RenderDevice] = []
    for dev in devices:
        try:
            result.append(RenderDevice(id=str(dev.id), name=str(dev.FriendlyName), peak=_peak(dev._dev),
                                       sessions=_sessions(dev)))
        except Exception as exc:
            log.warning("устройство вывода пропущено: %s", exc)
    return tuple(result)
