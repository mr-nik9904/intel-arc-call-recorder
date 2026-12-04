"""Слежение за устройствами по умолчанию: подключили наушники — запись переходит на них."""
from __future__ import annotations

import logging
import time
from _ctypes import COMError
from collections.abc import Callable

from call_recorder.com import ensure_com

log = logging.getLogger("devices")
DeviceIds = tuple[str, str]
_E_RENDER, _E_CAPTURE, _E_CONSOLE = 0, 1, 0  # EDataFlow / ERole из mmdeviceapi.h


def default_device_ids() -> DeviceIds:
    """(вывод, ввод) по умолчанию из Windows Core Audio — всегда свежие, в отличие от списка PortAudio."""
    from pycaw.pycaw import AudioUtilities

    ensure_com()
    # Напрямую через IMMDeviceEnumerator: GetMicrophone() в pycaw отдаёт сырой COM-указатель без .id
    enumerator = AudioUtilities.GetDeviceEnumerator()
    render = enumerator.GetDefaultAudioEndpoint(_E_RENDER, _E_CONSOLE)
    capture = enumerator.GetDefaultAudioEndpoint(_E_CAPTURE, _E_CONSOLE)
    return str(render.GetId()), str(capture.GetId())


class DefaultDeviceWatch:
    def __init__(self, probe: Callable[[], DeviceIds] = default_device_ids, interval_s: float = 2.0,
                 clock: Callable[[], float] = time.monotonic) -> None:
        self._probe = probe
        self._interval = interval_s
        self._clock = clock
        self._last_check: float | None = None
        self._known: DeviceIds | None = None

    def changed(self) -> bool:
        now = self._clock()
        if self._last_check is not None and now - self._last_check < self._interval:
            return False
        self._last_check = now
        try:
            current = self._probe()
        except (OSError, COMError) as exc:
            log.warning("не удалось узнать устройства по умолчанию: %s", exc)
            return False
        previous, self._known = self._known, current
        if previous is None or previous == current:
            return False
        log.warning("устройство по умолчанию сменилось: %s → %s", previous, current)
        return True
