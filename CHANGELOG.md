# Changelog

## [0.2.1] - 2026-12-11

### Fixed

- Opening `config.toml` from the tray no longer fails when `.toml` has no Windows
  association; fall back to Notepad, and to Explorer for folders.

## [0.2.0] - 2026-12-11

### Added

- Shared Tk theme with ttk controls, high-DPI support, dark Windows 11 title bars and rounded corners.
- Lightweight text normalization after ASR: filler removal, repeated words, spacing, punctuation and capitalization.
  Raw segments stay untouched; the live window and the final transcript use normalized text.
- `ROADMAP.md` with the named-speaker, production-readiness and solo-dictation plans.

## [0.1.4] - 2026-12-11

### Added

- Automatic GitHub release check at startup; shows a tray notification when a newer
  version exists. Disable with `check_updates = false` in `config.toml`.

## [0.1.3] - 2026-12-11

### Fixed

- Place the live transcript window on the monitor where the cursor is, not always on the primary one.
- Raise the no-remote-audio warning threshold to 90 seconds to avoid false alarms during quiet calls.

## [0.1.2] - 2026-12-11

### Added

- Live transcript window: always-on-top, shows recognized phrases while recording,
  with pause/resume and stop controls; the close button hides it until the next call.

### Fixed

- Release workflow uploads only the wheel, sdist and bootstrap installer zip.

## [0.1.1] - 2026-12-11

### Fixed

- Follow the output device that actually carries the call audio instead of the Windows default.
  The recorder now uses active audio sessions and peak levels, switches mid-call when needed,
  and warns when the remote track is silent or stalled.
- Flag an empty remote track in the transcript and in `meta.json`, including recovered sessions.
- Recreate the runtime venv with a GUI `pythonw` so autostart never opens a console window.
- Queue tray notifications until the pystray icon loop is ready.

### Added

- `--doctor` now reports console/multimedia/communications defaults, active render endpoints,
  their sessions and peaks, the selected loopback, and warns when a meeting session is on a
  different endpoint.
