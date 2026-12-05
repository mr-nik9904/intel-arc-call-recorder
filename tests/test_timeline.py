"""Обе дорожки идут по общим часам созвона, даже когда системный звук молчит."""
import numpy as np

from call_recorder.audio_source import AudioFormat
from call_recorder.timeline import TrackTimeline

STEREO_48K = AudioFormat(48000, 2, "int16")


class Clock:
    def __init__(self) -> None:
        self.now = 0.0

    def __call__(self) -> float:
        return self.now


def _pcm(seconds: float, fmt: AudioFormat) -> bytes:
    n = int(seconds * fmt.rate)
    t = np.arange(n) / fmt.rate
    mono = 0.3 * np.sin(2 * np.pi * 300 * t)
    frames = np.repeat(mono[:, None], fmt.channels, axis=1)
    if fmt.sample_format == "float32":
        return frames.astype("<f4").tobytes()
    return (frames * 32767).astype("<i2").tobytes()


def _feed(tl: TrackTimeline, clock: Clock, seconds: float, fmt: AudioFormat, step: float = 0.1) -> int:
    """Подать звук кусками по step, сдвигая часы вровень; вернуть число выданных сэмплов."""
    total = 0
    for _ in range(round(seconds / step)):
        clock.now += step
        total += tl.push(_pcm(step, fmt), fmt, at=clock.now).size
    return total


def test_48k_stereo_becomes_16k_mono() -> None:
    clock = Clock()
    tl = TrackTimeline(clock)
    tl.start(0.0)
    out = _feed(tl, clock, 1.0, STEREO_48K)
    assert abs(out - 16000) <= 400  # задержка ресемплера
    assert abs(tl.emitted_s - 1.0) < 0.05


def test_silent_loopback_gap_is_filled_with_zeros() -> None:
    clock = Clock()
    tl = TrackTimeline(clock)
    tl.start(0.0)
    _feed(tl, clock, 1.0, STEREO_48K)
    clock.now += 4.0
    zeros = tl.pad_to_now()
    assert np.all(zeros == 0)
    assert 3.0 <= zeros.size / 16000 <= 4.0
    assert 4.0 <= tl.emitted_s <= 5.0


def test_normal_jitter_is_not_padded() -> None:
    clock = Clock()
    tl = TrackTimeline(clock)
    tl.start(0.0)
    _feed(tl, clock, 2.0, STEREO_48K)
    clock.now += 0.2
    assert tl.pad_to_now().size == 0
    assert abs(tl.emitted_s - 2.0) < 0.05


def test_track_started_late_is_aligned_to_session_start() -> None:
    clock = Clock()
    tl = TrackTimeline(clock)
    tl.start(0.0)
    clock.now = 2.0
    _feed(tl, clock, 1.0, STEREO_48K)
    assert abs(tl.emitted_s - 3.0) < 0.1


def test_data_after_long_silence_lands_at_its_real_time() -> None:
    clock = Clock()
    tl = TrackTimeline(clock)
    tl.start(0.0)
    _feed(tl, clock, 1.0, STEREO_48K)
    clock.now += 10.0  # тикер не успел добить тишину
    _feed(tl, clock, 1.0, STEREO_48K)
    assert abs(tl.emitted_s - 12.0) < 0.1


def test_fast_device_clock_is_trimmed_back() -> None:
    clock = Clock()
    tl = TrackTimeline(clock)
    tl.start(0.0)
    fmt = AudioFormat(16000, 1, "int16")
    for _ in range(30):  # устройство отдаёт 0.12 с звука за каждые 0.1 с часов
        clock.now += 0.1
        tl.push(_pcm(0.12, fmt), fmt, at=clock.now)
    assert abs(tl.emitted_s - 3.0) <= 0.6


def test_float32_source_is_supported() -> None:
    clock = Clock()
    tl = TrackTimeline(clock)
    tl.start(0.0)
    fmt = AudioFormat(44100, 2, "float32")
    out = _feed(tl, clock, 1.0, fmt)
    assert abs(out - 16000) <= 400


def test_rate_change_mid_stream_does_not_crash() -> None:
    clock = Clock()
    tl = TrackTimeline(clock)
    tl.start(0.0)
    _feed(tl, clock, 1.0, STEREO_48K)
    _feed(tl, clock, 1.0, AudioFormat(44100, 2, "int16"))
    assert abs(tl.emitted_s - 2.0) < 0.1


def test_pad_silence_handles_sleep_gap_without_allocating() -> None:
    clock = Clock()
    tl = TrackTimeline(clock)
    tl.start(0.0)
    _feed(tl, clock, 1.0, STEREO_48K)
    clock.now += 7200.0  # ноутбук спал 2 часа
    gap_samples = tl.pad_silence_to_now()
    assert 7198 * 16000 <= gap_samples <= 7200 * 16000
    assert 7199.0 <= tl.emitted_s <= 7201.0


def test_push_split_returns_gap_separately_after_sleep() -> None:
    clock = Clock()
    tl = TrackTimeline(clock)
    tl.start(0.0)
    _feed(tl, clock, 1.0, STEREO_48K)
    clock.now += 3600.0
    gap, samples = tl.push_split(_pcm(0.1, STEREO_48K), STEREO_48K, at=clock.now)
    assert gap > 3500 * 16000
    assert samples.size < 4000
    assert abs(tl.emitted_s - 3601.0) < 0.2


def test_multichannel_downmix_does_not_dilute_with_silent_channels() -> None:
    clock = Clock()
    tl = TrackTimeline(clock)
    tl.start(0.0)
    fmt = AudioFormat(16000, 6, "int16")
    n = 1600
    t = np.arange(n) / 16000
    tone = (0.5 * np.sin(2 * np.pi * 300 * t) * 32767).astype("<i2")
    frames = np.zeros((n, 6), dtype="<i2")
    frames[:, 0] = tone
    frames[:, 1] = tone
    clock.now = 0.1
    out = tl.push(frames.tobytes(), fmt, at=clock.now)
    assert float(np.abs(out).max()) > 0.45
