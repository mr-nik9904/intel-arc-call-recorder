"""Смена устройства по умолчанию (подключили наушники) замечается и переоткрывает обе дорожки."""
import time
from pathlib import Path

import pytest

from call_recorder.device_watch import DefaultDeviceWatch
from call_recorder.recorder import Recorder
from call_recorder.timeline import TrackTimeline
from call_recorder.track_pipeline import TrackPipeline
from call_recorder.vad import Segmenter
from call_recorder.wav_writer import StreamingWavWriter
from tests.sources import ScriptedSource


class Probe:
    def __init__(self) -> None:
        self.ids = ("динамики", "микрофон")
        self.calls = 0

    def __call__(self) -> tuple[str, str]:
        self.calls += 1
        return self.ids


class Clock:
    def __init__(self) -> None:
        self.now = 0.0

    def __call__(self) -> float:
        return self.now


def test_first_check_is_baseline_not_change() -> None:
    assert DefaultDeviceWatch(Probe(), clock=Clock()).changed() is False


def test_switch_to_headphones_detected_once() -> None:
    probe, clock = Probe(), Clock()
    watch = DefaultDeviceWatch(probe, interval_s=2.0, clock=clock)
    watch.changed()
    probe.ids = ("наушники BT", "микрофон")
    clock.now = 2.5
    assert watch.changed() is True
    clock.now = 5.0
    assert watch.changed() is False


def test_probe_not_called_more_often_than_interval() -> None:
    probe, clock = Probe(), Clock()
    watch = DefaultDeviceWatch(probe, interval_s=2.0, clock=clock)
    for step in range(10):
        clock.now = step * 0.1
        watch.changed()
    assert probe.calls == 1


def test_failing_probe_is_not_a_change() -> None:
    def broken() -> tuple[str, str]:
        raise OSError("COM недоступен")

    assert DefaultDeviceWatch(broken, clock=Clock()).changed() is False


def test_recorder_reopens_both_tracks_on_device_change(tmp_path: Path, vad_model: Path) -> None:
    opened: dict[str, list[ScriptedSource]] = {"mic": [], "sys": []}

    def factory(track: str) -> ScriptedSource:
        source = ScriptedSource()
        opened[track].append(source)
        return source

    def pipe(track: str) -> TrackPipeline:
        return TrackPipeline(track, lambda: factory(track), StreamingWavWriter(tmp_path / f"{track}.wav"),
                             Segmenter(track, vad_model), lambda chunk: None, TrackTimeline(time.monotonic),
                             time.monotonic)

    refreshed: list[bool] = []
    changes = iter([False, True] + [False] * 1000)
    recorder = Recorder(pipe("mic"), pipe("sys"), time.monotonic, tick_s=0.05,
                        device_changed=lambda: next(changes), refresh_host=lambda: refreshed.append(True))
    recorder.start()
    time.sleep(0.5)
    recorder.stop()
    assert refreshed == [True]
    assert [len(opened["mic"]), len(opened["sys"])] == [2, 2]
    assert opened["mic"][0].stopped and opened["sys"][0].stopped


@pytest.mark.hardware
def test_real_default_devices_are_read() -> None:
    from call_recorder.device_watch import default_device_ids

    speakers, microphone = default_device_ids()
    assert speakers.startswith("{") and microphone.startswith("{")
