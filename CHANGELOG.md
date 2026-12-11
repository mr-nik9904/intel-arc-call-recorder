# Changelog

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
