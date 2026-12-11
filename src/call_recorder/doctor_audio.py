"""Аудиодиагностика для --doctor: роли Windows, активные выходы, сессии и выбранный loopback."""
from __future__ import annotations

import logging
from _ctypes import COMError
from collections.abc import Callable, Sequence
from dataclasses import dataclass

from call_recorder.audio_route import (
    RenderDevice,
    default_render_ids,
    is_meeting_process,
    probe_render_devices,
    select_device,
)

log = logging.getLogger("route")
_ROLES = ((0, "console"), (1, "multimedia"), (2, "communications"))


@dataclass(frozen=True)
class RoleDefault:
    role: str
    id: str
    name: str


def default_render_roles() -> tuple[RoleDefault, ...]:
    """Имена и ID устройств вывода для всех ролей Windows."""
    import comtypes
    from pycaw.constants import CLSID_MMDeviceEnumerator
    from pycaw.pycaw import AudioUtilities, IMMDeviceEnumerator

    from call_recorder.com import ensure_com

    ensure_com()
    try:
        enumerator = comtypes.CoCreateInstance(
            CLSID_MMDeviceEnumerator, IMMDeviceEnumerator, comtypes.CLSCTX_INPROC_SERVER
        )
    except (OSError, COMError) as exc:
        log.warning("не удалось открыть устройства по умолчанию: %s", exc)
        return ()
    result: list[RoleDefault] = []
    for role, label in _ROLES:
        try:
            raw = enumerator.GetDefaultAudioEndpoint(0, role)
            device = AudioUtilities.CreateDevice(raw)
            result.append(RoleDefault(label, str(device.id), str(device.FriendlyName)))
        except (OSError, COMError) as exc:
            log.debug("роль %s недоступна: %s", label, exc)
    return tuple(result)


def _session_summary(device: RenderDevice) -> str:
    sessions = ", ".join(f"{s.process or '?'}:{'active' if s.active else 'idle'}"
                         for s in device.sessions if s.pid != 0)
    return sessions or "нет"


def routing_report(
    *,
    probe: Callable[[], Sequence[RenderDevice]] = probe_render_devices,
    roles: Callable[[], Sequence[RoleDefault]] = default_render_roles,
    defaults: Callable[[], frozenset[str]] = default_render_ids,
) -> tuple[str, ...]:
    """Строки для doctor; не бросает исключения из-за отсутствия звуковых устройств."""
    lines: list[str] = []
    try:
        role_list = roles()
        if role_list:
            lines.append("[OK] routing defaults: " + "; ".join(
                f"{item.role}=«{item.name}»" for item in role_list))
        else:
            lines.append("[WARN] routing defaults: no active render endpoints")
    except Exception as exc:  # диагностика не должна падать из-за COM
        lines.append(f"[WARN] routing defaults: {exc}")
    try:
        devices = probe()
        default_ids = defaults()
        lines.append(f"[INFO] active render devices: {len(devices)}")
        for device in devices:
            lines.append(f"  - «{device.name}» peak={device.peak:.4f}; "
                         f"default={device.id in default_ids}; {_session_summary(device)}")
        chosen = select_device(devices, default_ids=default_ids)
        if chosen is None:
            lines.append("[WARN] selected loopback: none")
        else:
            lines.append(f"[OK] selected loopback: «{chosen.name}»; {_session_summary(chosen)}")
        meeting = [d for d in devices if any(is_meeting_process(s.process) for s in d.sessions)]
        if chosen is not None and meeting and chosen.id not in {d.id for d in meeting}:
            names = ", ".join(f"«{d.name}»" for d in meeting)
            lines.append(f"[WARN] meeting audio session is on {names}, "
                         f"but selected loopback is «{chosen.name}»")
    except Exception as exc:  # диагностика не должна ронять --doctor
        lines.append(f"[WARN] routing probe: {exc}")
    return tuple(lines)
