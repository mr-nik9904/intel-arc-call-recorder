# Benchmarks: ASR and diarization on Intel Core Ultra 7 155H / Intel Arc

Measured 2026-11-20 on a 47.2-minute Russian call, 16 kHz mono. ASR was benchmarked on a 5-minute
slice split into 18-second chunks (the same way the VAD cuts audio). The benchmark scripts are in
`spikes/` (`bench_asr.py`, `bench_diarize.py`, `bench_embed*.py`, `bench_auto.py`).

## Speech recognition

OpenVINO GenAI 2026.4.1, `ASRPipeline(model, "GPU", word_timestamps=True)`:

| Model | Device | Speed | CPU (whole system) | Peak RAM | Word timestamps | Load time |
|---|---|---|---|---|---|---|
| `OpenVINO/whisper-large-v3-turbo-int8-ov` | GPU (Intel Arc iGPU) | **8.7× real time** | **9.5%** | 2.0 GB | yes (709) | 22 s |
| `OpenVINO/whisper-large-v3-turbo-fp16-ov` | GPU | 8.2× real time | 8.9% | 2.6 GB | yes (713) | 17 s |

int8 and fp16 produce nearly identical text (2–3 words differ per 5 minutes). Punctuation
degrades on chunks cut in the middle of a phrase, which is why the VAD cuts on pauses.

**Decision:** OpenVINO GenAI `openvino-genai==2026.4.1.0`, model
`whisper-large-v3-turbo-int8-ov` in `%USERPROFILE%\.call-recorder\models`, device `GPU`.

Call: `pipe.generate(samples, language="<|ru|>", task="transcribe", word_timestamps=True)`;
words are in `result.words[0]` (`.text`, `.start_ts`, `.end_ts`, seconds from the chunk start).
The acceptance criteria (≥ 3× real time, CPU < 25%, word timestamps, Russian) were met, so the
whisper.cpp + Vulkan fallback was not needed.

## Diarization

| Approach | Time for 47 min | Result |
|---|---|---|
| sherpa-onnx `OfflineSpeakerDiarization` (pyannote-seg-3.0 + WeSpeaker), 13 threads | **703 s (11.7 min)** | auto: 27 speakers (garbage) |
| WeSpeaker ResNet34 embeddings on 4 s windows / 2 s step, 2 threads | 301 s; ~10% of call duration → **during the call** | |
| `FastClustering` of 1400 embeddings | **0.65 s** | N=3: 26.3 / 16.8 / 3.9 min (pyannote: 24 / 17 / 4.4), 72% agreement |
| Auto: threshold 0.7 + cluster absorption < 5% of windows | 0.7 s | 3 speakers (correct) |

Window agreement with the pyannote baseline: 1.5 s — 53%, 3 s — 68%, 4 s — 72%.

**Decision:** full diarization after "Stop" does not fit the 3-minute budget (11.7 min for a
47-minute call). Instead, voice embeddings are computed continuously from the remote (`sys`) track
(4 s windows, 2 s step; a tail shorter than 4 s is used whole if it is at least 1 s), and only
clustering happens after "Stop" (N from the dialog, otherwise threshold 0.7 + absorption < 5%).
What remains after "Stop": the last ASR tail (≤ 20 s of audio, ~3 s), clustering (< 1 s) and
assembly.
