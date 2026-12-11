"""Запись WAV читается даже если программа упала посреди созвона."""
import shutil
import wave
from pathlib import Path

import numpy as np

from call_recorder.wav_writer import StreamingWavWriter, read_wav, repair_wav, wav_rms

RATE = 16000


def _sine(seconds: float) -> np.ndarray:
    t = np.arange(int(seconds * RATE), dtype=np.float32) / RATE
    return (0.5 * np.sin(2 * np.pi * 440 * t)).astype(np.float32)


def _write_in_chunks(writer: StreamingWavWriter, audio: np.ndarray) -> None:
    for i in range(0, len(audio), RATE // 10):
        writer.write(audio[i : i + RATE // 10])


def test_written_audio_reads_back_equal(tmp_path: Path) -> None:
    audio = _sine(3)
    writer = StreamingWavWriter(tmp_path / "a.wav")
    _write_in_chunks(writer, audio)
    writer.close()
    samples, rate = read_wav(tmp_path / "a.wav")
    assert rate == RATE
    assert np.allclose(samples, audio, atol=1 / 32767)
    assert writer.duration_s == 3.0


def test_file_readable_without_close_after_crash(tmp_path: Path) -> None:
    path = tmp_path / "a.wav"
    writer = StreamingWavWriter(path)
    _write_in_chunks(writer, _sine(12))
    crashed = tmp_path / "crashed.wav"
    shutil.copy(path, crashed)  # состояние файла в момент «падения», writer не закрыт
    with wave.open(str(crashed)) as w:
        assert w.getnframes() / w.getframerate() >= 10.0
    writer.close()


def test_repair_restores_full_length_after_crash(tmp_path: Path) -> None:
    path = tmp_path / "a.wav"
    writer = StreamingWavWriter(path)
    _write_in_chunks(writer, _sine(12))
    crashed = tmp_path / "crashed.wav"
    shutil.copy(path, crashed)
    writer.close()
    assert abs(repair_wav(crashed) - 12.0) < 0.01
    samples, _ = read_wav(crashed)
    assert abs(len(samples) / RATE - 12.0) < 0.01


def test_loud_samples_are_clipped_not_wrapped(tmp_path: Path) -> None:
    writer = StreamingWavWriter(tmp_path / "a.wav")
    writer.write(np.array([1.7, -1.7, 0.0], dtype=np.float32))
    writer.close()
    with wave.open(str(tmp_path / "a.wav")) as w:
        raw = np.frombuffer(w.readframes(3), dtype="<i2")
    assert raw.tolist() == [32767, -32768, 0]


def test_empty_recording_is_valid_wav(tmp_path: Path) -> None:
    writer = StreamingWavWriter(tmp_path / "a.wav")
    writer.close()
    samples, rate = read_wav(tmp_path / "a.wav")
    assert (len(samples), rate) == (0, RATE)


def test_write_silence_writes_exact_zero_samples(tmp_path: Path) -> None:
    writer = StreamingWavWriter(tmp_path / "silent.wav")
    writer.write_silence(RATE * 10 + 123)
    writer.close()
    samples, rate = read_wav(tmp_path / "silent.wav")
    assert rate == RATE
    assert samples.size == RATE * 10 + 123
    assert np.all(samples == 0.0)


def test_iter_wav_chunks_streams_with_offset(tmp_path: Path) -> None:
    from call_recorder.wav_writer import iter_wav_chunks

    audio = _sine(3)
    writer = StreamingWavWriter(tmp_path / "stream.wav")
    _write_in_chunks(writer, audio)
    writer.close()
    parts = [chunk for chunk, _ in iter_wav_chunks(tmp_path / "stream.wav", start_sample=RATE, chunk_samples=RATE // 2)]
    assert len(parts) == 4
    rebuilt = np.concatenate(parts)
    assert np.allclose(rebuilt, audio[RATE:], atol=1 / 32767)


def test_wav_rms_distinguishes_speech_from_digital_silence(tmp_path: Path) -> None:
    writer = StreamingWavWriter(tmp_path / "speech.wav")
    _write_in_chunks(writer, _sine(2))
    writer.close()
    assert 0.3 < wav_rms(tmp_path / "speech.wav") < 0.4
    silent = StreamingWavWriter(tmp_path / "silent.wav")
    silent.write_silence(RATE * 2)
    silent.close()
    assert wav_rms(tmp_path / "silent.wav") == 0.0
