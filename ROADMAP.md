# Roadmap

## 0.2.x — first UI pass and text normalization (shipped)

- Shared Tk theme: ttk widgets, dark Windows 11 title bar, rounded corners, high-DPI.
- Restyle the live transcript window and the speakers dialog; no Electron/Qt/WebView.
- Lightweight text normalization after ASR: fillers, repeated words, spacing, punctuation,
  capitalization. Raw segments stay untouched.
- Normalized text is used by the live window and the final transcript.

## 0.3.0 — modern live card

- Replace the ttk look with frameless, rounded CustomTkinter cards on top of Tk.
- Graphite surfaces, light lavender accent, system typography, compact icon actions.
- Live card: pulsing recording dot, timer, pause state, copy icon, close-to-tray.
- One shared Tk UI thread for every window instead of a root per dialog.
- Keep the stack light: no Electron, Qt, WebView or Chromium.
- ASR runs in a separate worker process and exits after Stop/recovery so GPU memory is not held in idle.

## 0.4.0 — Named speakers

- Voice profiles on top of the existing WeSpeaker embeddings: name a voice once, recognize it
  in later calls.
- Manual mapping in the speakers dialog for unknown voices.
- Per-app nicknames from Meet/Telemost are not guaranteed: the loopback is a mixed audio stream.
  UI active-speaker scraping is an experiment, not a dependency.

## 1.0 — Production readiness

- Clean-room install/upgrade on a second Windows machine and a Windows Sandbox/VM.
- Compatibility matrix: no Intel Arc (CPU fallback), Windows 10/11, Realtek/USB/Bluetooth/HDMI,
  Cyrillic user paths, OneDrive Documents, no admin, no internet after install.
- `--doctor --json`, `--diagnostics` bundle, `scripts/smoke-test.ps1`, release gate.
- Native installer/code signing is a separate decision; the bootstrap zip remains the beta path.

## Solo mode (future)

A dictation mode for when there is no call and the user simply talks:

- One microphone track, no remote track, no "how many speakers" dialog.
- Compact always-on-top panel; words appear as fast as the ASR chunks allow.
- Copy button/icon in the corner, "finish" action, optional light appearance effects.
- Keyboard-first: start/stop/copy without opening menus.
- Keep the same session format and recovery behavior as a normal recording, but skip
  diarization/echo logic that is irrelevant for solo dictation.
- Do not add a heavy UI stack; reuse the 0.3.0 card and live view.

## Later ideas

- Optional post-call local LLM polish of transcripts, with raw text preserved.
- Meet/Telemost active-speaker UI integration as an experimental, app-specific feature.
- Agent-friendly JSON export with timestamps, speaker ids/names, raw and normalized text.
