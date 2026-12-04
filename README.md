# Call Recorder for Intel Arc

[![CI](https://github.com/mr-nik9904/intel-arc-call-recorder/actions/workflows/ci.yml/badge.svg)](https://github.com/mr-nik9904/intel-arc-call-recorder/actions/workflows/ci.yml)
[![Status: beta](https://img.shields.io/badge/status-beta-orange)](#status)

Local, cloud-free call recorder for Windows with **live transcription on an Intel Arc GPU** and
speaker-labelled output. It captures your microphone and everything your computer plays as two
separate tracks, transcribes the call while it is happening (OpenVINO + Whisper large-v3-turbo),
clusters the remote voices, and writes a ready-to-read text file when you stop.

No cloud, no API keys, no telemetry. Everything stays on your machine.

**Русская версия: [README.ru.md](README.ru.md)**

## Status

**Beta.** The app is used daily, but it is still being actively developed: settings and behavior
may change between versions. Bug reports and suggestions are welcome in
[Issues](https://github.com/mr-nik9904/intel-arc-call-recorder/issues).

## Why this exists

Almost every local meeting transcriber targets NVIDIA CUDA or Apple Silicon. Intel Arc owners are
left with CPU-only whisper.cpp (slow) or cloud services (not private). This project runs Whisper
large-v3-turbo on the Arc GPU through OpenVINO GenAI: on a Core Ultra 7 155H it transcribes
**8.7× faster than real time** while using **9.5% of the whole CPU** and **2.0 GB of RAM**, so the
laptop neither heats up nor spins its fans during a call.

It is built for online calls: one local speaker at the microphone, one or more remote participants
in the system audio.

## Features

- **Two independent tracks** — default microphone and WASAPI loopback (system output). Remote
  participants never leak into the "Me" track; speaker echo is additionally filtered out by text
  similarity when you work without headphones.
- **Live transcription** — audio is recognized during the call, so after "Stop" only the ASR tail,
  voice clustering and assembly remain. Recognized segments are appended to a JSONL file as they
  arrive, so a crash does not lose the text.
- **Speaker diarization** — WeSpeaker embeddings are collected continuously from the remote track,
  then clustered after "Stop". Right after stopping, the app asks how many other participants were
  on the call (auto-detection if you do not answer within 60 s) to make numbering exact.
- **Tray-first workflow** — a grey tray icon, global `Ctrl+Alt+R` hotkey, autostart at logon via
  Task Scheduler (no admin rights), notifications.
- **Pause / resume** from the tray menu; paused time appears in the transcript as a marker.
- **Crash and power-loss safe** — WAV files are written continuously; an unfinished call is
  assembled automatically on the next launch.
- **Back-to-back calls** — you can start the next call while the previous one is still being
  finalized.
- **Fully offline** — models are downloaded once (~1 GB) and run locally. No accounts, no tokens.

## How it works

```
WASAPI microphone ──► WAV mic.wav ─┐
WASAPI loopback   ──► WAV sys.wav ─┤
                                   ├─► VAD (Silero) ─► segments ─► Whisper on Intel GPU (OpenVINO)
                                   │                                └─► segments.jsonl
Stop ─► flush ASR tail ─► cluster voice embeddings ─► merge/smooth ─► transcript.txt + notification
```

- Both tracks are recorded at 16 kHz mono; audio is flushed to disk continuously.
- Voice activity detection cuts speech into chunks, which are transcribed by a single shared
  Whisper worker in a background thread.
- The remote track's voice embeddings (WeSpeaker ResNet34) are clustered with a fast algorithm;
  the number of speakers comes from the dialog or from automatic thresholding.
- An echo filter drops "Me" segments that duplicate a simultaneous remote segment by normalized
  text similarity (default 0.6), so laptop speakers without headphones do not produce doubled text.
- The transcript is assembled from overlapping segments, long monologues are split into paragraphs
  of at most ~30 s, and long silences start a new line.

## Performance

Measured on a 5-minute slice of a 47-minute Russian call, 18-second chunks, OpenVINO GenAI 2026.4.1,
Core Ultra 7 155H (Intel Arc iGPU, 32 GB RAM):

| Model | Device | Speed | CPU (whole system) | Peak RAM | Word timestamps | Load time |
|---|---|---|---|---|---|---|
| `whisper-large-v3-turbo-int8-ov` | Arc iGPU | **8.7× real time** | **9.5%** | 2.0 GB | yes | 22 s |
| `whisper-large-v3-turbo-fp16-ov` | Arc iGPU | 8.2× real time | 8.9% | 2.6 GB | yes | 17 s |

int8 was chosen for its lower memory footprint; its text is nearly identical to fp16. Full
measurements, including diarization benchmarks: [docs/benchmarks.md](docs/benchmarks.md).

## Requirements

- Windows 10/11 x64 (tested on Windows 11).
- An Intel GPU supported by OpenVINO: Arc integrated GPU (Core Ultra), Arc A/B-series discrete
  GPU, or Iris Xe. The CPU fallback works but is much slower — set `asr_device = "CPU"`.
- 8 GB RAM or more; ~1 GB of free disk space for models (plus the virtual environment).
- `git` and `uv` for installation (the bootstrap installer installs `uv` automatically).
- Internet access only for the first installation.

## Installation

### Recommended: bootstrap installer

The script clones the repository to `%USERPROFILE%\.call-recorder\app`, installs the environment,
downloads the models, creates the config and registers the autostart task:

```powershell
irm https://raw.githubusercontent.com/mr-nik9904/intel-arc-call-recorder/main/scripts/install-remote.ps1 -OutFile "$env:TEMP\install-call-recorder.ps1"
powershell -ExecutionPolicy Bypass -File "$env:TEMP\install-call-recorder.ps1"
```

Re-running the same script updates an existing installation. No administrator rights are needed.

### From source

```powershell
git clone https://github.com/mr-nik9904/intel-arc-call-recorder.git
cd intel-arc-call-recorder
powershell -ExecutionPolicy Bypass -File scripts\install.ps1
```

The package is installed in editable mode from this folder, so do not move or delete it after
installation. To apply code changes later, restart the scheduled task:

```powershell
Stop-ScheduledTask 'Call Recorder'; Start-ScheduledTask 'Call Recorder'
```

## Usage

1. The app starts automatically at logon — look for a grey circle in the tray.
2. **Ctrl+Alt+R** (or a click on the icon) starts recording; the circle turns red.
3. **Ctrl+Alt+R** again stops it. A small window asks "How many other participants were there?"
   (1–6, or skip). Answering makes speaker numbering exact; if you do not answer within 60 s, the
   number is detected automatically.
4. A few seconds later a text file appears in Downloads, for example:

```
Созвон 2026-11-20 14:05, длительность 00:47:13

[00:00:02] Собеседник 1: Добрый день, коллеги!
[00:00:06] Я: Привет, слышно хорошо.
```

The application UI and the transcript labels are in Russian (see Limitations).

**Pause** — right-click the tray icon → "Пауза" (Pause); the icon blinks. Paused audio is not
written to disk and not transcribed; the transcript shows `— пауза 00:05:12–00:07:40 —`. Resume
from the same menu. Long monologues without pauses are split into paragraphs of at most ~30 s,
each with its own timestamp.

A new call can be started immediately while the previous one is still being finalized (yellow
icon).

If the transcript has no "Я:" lines and starts with a hint about the microphone level, your speech
was below the `min_speech_rms` gate (a guard against Whisper hallucinating "Спасибо."). Lower it in
`config.toml`, for example to `0.002`.

## Output and data locations

| What | Where |
|---|---|
| Transcripts (`.txt`) | `%USERPROFILE%\Downloads` |
| Recordings (`mic.wav`, `sys.wav`) and intermediate data | `%USERPROFILE%\Documents\Созвоны\<date-time>\` — local, not OneDrive |
| Settings | `%USERPROFILE%\.call-recorder\config.toml` (example: `config.example.toml`) |
| Log | `%USERPROFILE%\.call-recorder\logs\app.log` |
| Models and virtual environment | `%USERPROFILE%\.call-recorder\models`, `.venv` |

If the app crashes or the laptop loses power mid-call, the audio is already on disk; on the next
launch the transcript is assembled automatically and a notification is shown.

## Configuration

Edit `%USERPROFILE%\.call-recorder\config.toml`, then restart the scheduled task.

| Key | Default | Meaning |
|---|---|---|
| `hotkey` | `"ctrl+alt+r"` | Global start/stop hotkey: modifiers `ctrl`/`alt`/`shift`/`win` plus `F1`–`F24` |
| `output_dir` | Downloads | Where transcripts are written |
| `recordings_dir` | `Documents\Созвоны` | WAV files and intermediate data (kept out of OneDrive on purpose) |
| `speakers_dialog_timeout_s` | `60` | How long to wait for the speaker-count answer |
| `asr_device` | `"GPU"` | OpenVINO device: `GPU` (Intel Arc) or `CPU` |
| `mic_device_hint` | `""` | Substring of the microphone name to use instead of the default input |
| `echo_similarity` | `0.6` | Echo-filter threshold (0–1): higher = stricter |
| `min_speech_rms` | `0.005` | Speech loudness gate (0–1); lower it for quiet microphones |

The file is strict: an unknown key or a bad type produces a notification and the app starts with
defaults.

## Troubleshooting

- **No "Me" lines** — see the microphone hint in the transcript and lower `min_speech_rms`.
- **Hotkey does nothing** — the combination is taken by another app; change `hotkey` and restart.
- **"Device GPU not found"** — update the Intel graphics driver, or set `asr_device = "CPU"`
  (slower). `openvino.Core().available_devices` lists the devices OpenVINO can see.
- **The app does not start** — check `%USERPROFILE%\.call-recorder\logs\app.log` and the
  "Call Recorder" task in Task Scheduler.
- **Models are missing** — re-run the installer; it downloads only what is absent.

## Uninstall

```powershell
Stop-ScheduledTask 'Call Recorder'
Unregister-ScheduledTask -TaskName 'Call Recorder' -Confirm:$false
Remove-Item "$env:USERPROFILE\.call-recorder" -Recurse -Force
```

Recordings in `Documents\Созвоны` and transcripts in Downloads are not touched.

## Development

```powershell
git clone https://github.com/mr-nik9904/intel-arc-call-recorder.git
cd intel-arc-call-recorder
uv sync --group dev
uv run pytest -q                       # 157 tests, no GPU or audio devices required
uv run pytest -q -m hardware           # real microphone, speakers and dialog
uv run mypy                            # strict
uv run ruff check src tests
```

Tests that need model files skip when the models are absent; hardware tests are opt-in. The CI
workflow runs the full non-hardware suite plus mypy and ruff on Windows.

Layout:

```
src/call_recorder/   application code (tray, recorder, ASR, diarization, assembly)
scripts/             installers
tests/               test suite and small audio fixtures
docs/benchmarks.md   ASR and diarization measurements
```

## Privacy and legal

Audio, embeddings, transcripts and models never leave the machine. The only network access is the
one-time download of models and Python packages.

Recording calls may be regulated in your jurisdiction. You are responsible for notifying the
participants and obtaining their consent where required.

## Limitations

- Windows only (WASAPI loopback capture).
- The transcription language is fixed to Russian; the UI and transcript labels are Russian too.
- Designed for calls: one local speaker at the microphone. Several people in one room are all
  labelled "Me"; remote participants are separated by voice, not per application.
- No live transcript window, summaries, or integrations.

## License

[MIT](LICENSE)
