"""Реальные устройства через PyAudioWPatch: микрофон WASAPI и loopback устройства вывода."""
from __future__ import annotations

import logging
import threading
from collections.abc import Callable, Mapping
from typing import Literal, cast

import pyaudiowpatch as pyaudio

from call_recorder.audio_source import AudioFormat
from call_recorder.com import ensure_com

log = logging.getLogger("audio")
SourceKind = Literal["mic", "loopback"]
DeviceInfo = Mapping[str, object]
_WATCHDOG_S = 0.5


class PortAudioHost:
    """Один экземпляр PortAudio на программу; refresh() — перечитать устройства (все потоки закрыты)."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._closed = False
        ensure_com()
        self._pa = pyaudio.PyAudio()

    def get(self) -> pyaudio.PyAudio:
        with self._lock:
            return self._pa

    def refresh(self) -> None:
        ensure_com()
        with self._lock:
            try:
                self._pa.terminate()
            except Exception as exc:
                log.warning("ошибка terminate при перезапуске PortAudio: %s", exc)
            self._pa = pyaudio.PyAudio()
        log.info("PortAudio перезапущен, список устройств обновлён")

    def close(self) -> None:
        with self._lock:
            if self._closed:
                return
            self._closed = True
            try:
                self._pa.terminate()
            except Exception as exc:
                log.warning("ошибка закрытия PortAudio: %s", exc)


def _find_device(pa: pyaudio.PyAudio, kind: SourceKind, hint: str) -> DeviceInfo:
    found: DeviceInfo
    if kind == "loopback":
        if not hint:
            found = pa.get_default_wasapi_loopback()
            return found
        wasapi = pa.get_host_api_info_by_type(pyaudio.paWASAPI)
        candidates = [info for info in pa.get_device_info_generator_by_host_api(host_api_index=wasapi["index"])
                      if int(info["maxInputChannels"]) > 0 and info.get("isLoopbackDevice")]
        expected = hint if "loopback" in hint.casefold() else f"{hint} [Loopback]"
        exact = [info for info in candidates if str(info["name"]).casefold() == expected.casefold()]
        if exact:
            return cast(DeviceInfo, exact[0])
        for info in candidates:
            if hint.casefold() in str(info["name"]).casefold():
                return cast(DeviceInfo, info)
        raise LookupError(f"Нет устройства loopback WASAPI, в имени которого есть {hint!r}")
    if not hint:
        found = pa.get_default_wasapi_device(d_in=True)
        return found
    wasapi = pa.get_host_api_info_by_type(pyaudio.paWASAPI)
    for info in pa.get_device_info_generator_by_host_api(host_api_index=wasapi["index"]):
        if int(info["maxInputChannels"]) > 0 and not info.get("isLoopbackDevice") and hint.lower() in str(
                info["name"]).lower():
            found = info
            return found
    raise LookupError(f"Нет микрофона WASAPI, в имени которого есть {hint!r}")


class PyAudioSource:
    def __init__(self, host: PortAudioHost, kind: SourceKind, device_hint: str = "") -> None:
        ensure_com()
        self._host = host
        self._kind: SourceKind = kind
        self._info = _find_device(host.get(), kind, device_hint)
        self._format = AudioFormat(int(float(str(self._info["defaultSampleRate"]))),
                                   int(str(self._info["maxInputChannels"])), "int16")
        self._stream: pyaudio.Stream | None = None
        self._stop = threading.Event()
        self._watchdog: threading.Thread | None = None

    @property
    def format(self) -> AudioFormat:
        return self._format

    def start(self, on_data: Callable[[bytes], None], on_error: Callable[[str], None]) -> None:
        def callback(in_data: bytes | None, frame_count: int, time_info: Mapping[str, float],
                     status: int) -> tuple[None, int]:
            if status:
                log.debug("%s: флаги потока 0x%x", self._kind, status)
            if in_data:
                on_data(in_data)
            return None, pyaudio.paContinue

        ensure_com()
        self._stream = self._host.get().open(
            format=pyaudio.paInt16, channels=self._format.channels, rate=self._format.rate, input=True,
            input_device_index=int(str(self._info["index"])), frames_per_buffer=self._format.rate // 10,
            stream_callback=callback)
        log.info("%s: открыто «%s»", self._kind, self._info["name"])
        self._watchdog = threading.Thread(target=self._watch, args=(on_error,), name=f"watch-{self._kind}",
                                          daemon=True)
        self._watchdog.start()

    def stop(self) -> None:
        self._stop.set()
        if self._watchdog is not None:
            self._watchdog.join(2)
        stream, self._stream = self._stream, None
        if stream is not None:
            try:
                stream.stop_stream()
            except (OSError, RuntimeError) as exc:
                log.warning("%s: ошибка stop_stream: %s", self._kind, exc)
            try:
                stream.close()
            except (OSError, RuntimeError) as exc:
                log.warning("%s: ошибка close потока: %s", self._kind, exc)

    def _watch(self, on_error: Callable[[str], None]) -> None:
        """PortAudio молча останавливает поток при отключении устройства — сообщаем об этом."""
        while not self._stop.wait(_WATCHDOG_S):
            stream = self._stream
            if stream is not None and not stream.is_active():
                on_error(f"поток «{self._info['name']}» остановился")
                return
