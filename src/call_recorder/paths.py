"""Стандартные папки Windows и рантайм-папка программы.

Рантайм живёт в %USERPROFILE%\\.call-recorder, а не в AppData: из шелла приложения Claude (MSIX)
записи в AppData перенаправляются в контейнер и не видны задаче планировщика.
"""
from __future__ import annotations

import ctypes
import uuid
from ctypes import wintypes
from pathlib import Path

# Идентификаторы KNOWNFOLDERID из ShlObj.h
_FOLDERID_DOWNLOADS = "{374DE290-123F-4565-9164-39C4925E467B}"


class _Guid(ctypes.Structure):
    _fields_ = [("data1", wintypes.DWORD), ("data2", wintypes.WORD), ("data3", wintypes.WORD),
                ("data4", ctypes.c_ubyte * 8)]


def _known_folder(folder_id: str) -> Path:
    raw = uuid.UUID(folder_id).bytes_le
    guid = _Guid.from_buffer_copy(raw)
    out = ctypes.c_wchar_p()
    shell32 = ctypes.WinDLL("shell32")
    ole32 = ctypes.WinDLL("ole32")
    result = shell32.SHGetKnownFolderPath(ctypes.byref(guid), 0, None, ctypes.byref(out))
    if result != 0:
        raise OSError(f"SHGetKnownFolderPath({folder_id}) вернул 0x{result & 0xFFFFFFFF:08X}")
    try:
        if out.value is None:
            raise OSError(f"SHGetKnownFolderPath({folder_id}) вернул пустой путь")
        return Path(out.value)
    finally:
        ole32.CoTaskMemFree(out)


def downloads_dir() -> Path:
    return _known_folder(_FOLDERID_DOWNLOADS)


def recordings_dir(ui_lang: str = "ru") -> Path:
    r"""Локальная папка %USERPROFILE%\Documents\Созвоны (или Calls для en) — не системные «Документы»:
    они часто перенесены в OneDrive, а записи звонков не должны уходить в облако."""
    folder = "Calls" if ui_lang == "en" else "Созвоны"
    return Path.home() / "Documents" / folder


def app_data_dir() -> Path:
    return Path.home() / ".call-recorder"


def models_dir() -> Path:
    return app_data_dir() / "models"
