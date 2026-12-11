"""Локализация интерфейса, уведомлений и расшифровок (ru / en)."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

UiLang = Literal["ru", "en"]


@dataclass(frozen=True)
class Strings:
    me: str
    speaker_fmt: str
    call_header_fmt: str
    pause_fmt: str
    no_speech: str
    file_prefix: str
    unrecognized_fmt: str
    quiet_mic_fmt: str
    tray_idle: str
    tray_recording: str
    tray_finalizing: str
    tray_paused: str
    menu_start_fmt: str
    menu_stop_fmt: str
    menu_finalizing: str
    menu_pause: str
    menu_resume: str
    menu_open_last: str
    menu_open_folder: str
    menu_open_config: str
    menu_open_logs: str
    menu_quit: str
    dialog_title: str
    dialog_prompt: str
    dialog_unknown: str
    dialog_countdown_fmt: str
    notify_already_running: str
    notify_hotkey_failed: str
    notify_hotkey_hint_fmt: str
    notify_config_err: str
    notify_config_defaults_fmt: str
    notify_cpu_fallback_title: str
    notify_cpu_fallback_body: str
    notify_asr_down_title: str
    notify_asr_down_body_fmt: str
    notify_recovering_title: str
    notify_recovering_body_fmt: str
    notify_recover_partial_title: str
    notify_recover_partial_body_fmt: str
    notify_rec_started_title: str
    notify_rec_started_body_fmt: str
    notify_rec_failed_title: str
    notify_rec_saved_title: str
    notify_rec_saved_body: str
    notify_finalize_failed_title: str
    notify_finalize_failed_body_fmt: str
    notify_done_title: str
    notify_long_pause_title: str
    notify_long_pause_body_fmt: str
    notify_long_silence_title: str
    notify_long_silence_body_fmt: str
    notify_route_title: str
    notify_route_body_fmt: str
    notify_missing_title: str
    notify_missing_body_fmt: str
    note_missing: str
    tray_warning: str
    live_recording: str
    live_paused: str
    live_finalizing: str
    live_waiting: str


_RU = Strings(
    me="Я",
    speaker_fmt="Собеседник {n}",
    call_header_fmt="Созвон {date}, длительность {duration}",
    pause_fmt="— пауза {start}–{end} —",
    no_speech="Речь не найдена.",
    file_prefix="созвон",
    unrecognized_fmt="Не распознано фрагментов: {n}",
    quiet_mic_fmt=(
        "Микрофон: все {total} фраз тише порога распознавания — проверьте уровень микрофона "
        "или уменьшите min_speech_rms_mic в config.toml (сейчас {rms})."
    ),
    tray_idle="Call Recorder — ожидание",
    tray_recording="Call Recorder — идёт запись",
    tray_finalizing="Call Recorder — собираю расшифровку",
    tray_paused="Call Recorder — пауза",
    menu_start_fmt="Начать запись ({hotkey})",
    menu_stop_fmt="Остановить запись ({hotkey})",
    menu_finalizing="Собираю расшифровку…",
    menu_pause="Пауза",
    menu_resume="Продолжить запись",
    menu_open_last="Открыть последнюю расшифровку",
    menu_open_folder="Папка записей",
    menu_open_config="Настройки (config.toml)",
    menu_open_logs="Открыть логи",
    menu_quit="Выход",
    dialog_title="Созвон завершён",
    dialog_prompt="Сколько было собеседников (без вас)?",
    dialog_unknown="Не знаю",
    dialog_countdown_fmt="Без ответа через {seconds} с определю сам",
    notify_already_running="Call Recorder уже запущен — значок в трее.",
    notify_hotkey_failed="Горячая клавиша не работает",
    notify_hotkey_hint_fmt="{exc}. Запись — через меню значка.",
    notify_config_err="Ошибка в config.toml",
    notify_config_defaults_fmt="{problem}. Взяты настройки по умолчанию.",
    notify_cpu_fallback_title="Переключено на CPU",
    notify_cpu_fallback_body="Intel GPU недоступна — распознавание работает на процессоре.",
    notify_asr_down_title="Распознавание недоступно",
    notify_asr_down_body_fmt="{problem}. Записи сохраняются и расшифруются позже.",
    notify_recovering_title="Дособираю незавершённый созвон…",
    notify_recovering_body_fmt="Найдено: {n}",
    notify_recover_partial_title="Не все созвоны дособраны",
    notify_recover_partial_body_fmt="Не удалось: {n}. Записи: {folder}",
    notify_rec_started_title="Запись идёт",
    notify_rec_started_body_fmt="{hotkey} — остановить",
    notify_rec_failed_title="Запись не началась",
    notify_rec_saved_title="Запись сохранена",
    notify_rec_saved_body="Распознавание недоступно — расшифрую при следующем запуске.",
    notify_finalize_failed_title="Расшифровка не собрана",
    notify_finalize_failed_body_fmt="{exc}. Запись сохранена: {folder}",
    notify_done_title="Расшифровка готова",
    notify_long_pause_title="Запись на паузе",
    notify_long_pause_body_fmt="Пауза длится уже {minutes} мин — не забудьте продолжить или остановить.",
    notify_long_silence_title="Долгая тишина на записи",
    notify_long_silence_body_fmt="Тишина уже {minutes} мин — возможно, вы забыли остановить запись?",
    notify_route_title="Переключаю собеседников",
    notify_route_body_fmt="Звук идёт на «{device}» — пишу оттуда.",
    notify_missing_title="Собеседники не записываются",
    notify_missing_body_fmt="Устройство: {device}. Файл: {file}. Проверьте вывод в приложении созвона; запись идёт.",
    note_missing="ВНИМАНИЕ: дорожка собеседников пуста — их голос не записался. Проверьте устройство вывода.",
    tray_warning="Call Recorder — НЕТ ЗВУКА СОБЕСЕДНИКОВ",
    live_recording="Идёт запись",
    live_paused="Пауза",
    live_finalizing="Собираю расшифровку…",
    live_waiting="Слушаю…",
)

_EN = Strings(
    me="Me",
    speaker_fmt="Speaker {n}",
    call_header_fmt="Call {date}, duration {duration}",
    pause_fmt="— pause {start}–{end} —",
    no_speech="No speech detected.",
    file_prefix="call",
    unrecognized_fmt="Unrecognized chunks: {n}",
    quiet_mic_fmt=(
        "Microphone: all {total} phrases are below the speech gate — check mic gain "
        "or lower min_speech_rms_mic in config.toml (currently {rms})."
    ),
    tray_idle="Call Recorder — idle",
    tray_recording="Call Recorder — recording",
    tray_finalizing="Call Recorder — finalizing transcript",
    tray_paused="Call Recorder — paused",
    menu_start_fmt="Start recording ({hotkey})",
    menu_stop_fmt="Stop recording ({hotkey})",
    menu_finalizing="Finalizing transcript…",
    menu_pause="Pause",
    menu_resume="Resume recording",
    menu_open_last="Open last transcript",
    menu_open_folder="Recordings folder",
    menu_open_config="Settings (config.toml)",
    menu_open_logs="Open logs",
    menu_quit="Quit",
    dialog_title="Call finished",
    dialog_prompt="How many remote speakers were on the call?",
    dialog_unknown="Not sure (auto)",
    dialog_countdown_fmt="Auto-detecting in {seconds} s",
    notify_already_running="Call Recorder is already running in the system tray.",
    notify_hotkey_failed="Global hotkey unavailable",
    notify_hotkey_hint_fmt="{exc}. Use the tray menu to start/stop.",
    notify_config_err="Invalid config.toml",
    notify_config_defaults_fmt="{problem}. Using default settings.",
    notify_cpu_fallback_title="Switched ASR to CPU",
    notify_cpu_fallback_body="Intel GPU unavailable — transcription is running on CPU.",
    notify_asr_down_title="Transcription unavailable",
    notify_asr_down_body_fmt="{problem}. Audio is still saved and will transcribe later.",
    notify_recovering_title="Recovering unfinished call…",
    notify_recovering_body_fmt="Found: {n}",
    notify_recover_partial_title="Some calls failed to recover",
    notify_recover_partial_body_fmt="Failed: {n}. Recordings: {folder}",
    notify_rec_started_title="Recording started",
    notify_rec_started_body_fmt="{hotkey} — stop",
    notify_rec_failed_title="Failed to start recording",
    notify_rec_saved_title="Recording saved",
    notify_rec_saved_body="Transcription unavailable — will finish on next launch.",
    notify_finalize_failed_title="Transcript failed",
    notify_finalize_failed_body_fmt="{exc}. Recording saved: {folder}",
    notify_done_title="Transcript ready",
    notify_long_pause_title="Recording is still paused",
    notify_long_pause_body_fmt="Paused for {minutes} min — resume or stop when ready.",
    notify_long_silence_title="Long silence detected",
    notify_long_silence_body_fmt="No speech for {minutes} min — did you forget to stop recording?",
    notify_route_title="Switching remote audio",
    notify_route_body_fmt="Sound is going to “{device}” — recording from there.",
    notify_missing_title="Remote audio is not being recorded",
    notify_missing_body_fmt="Device: {device}. File: {file}. Check the call app's output device; recording continues.",
    note_missing="WARNING: the remote track is empty — the other side was not recorded. Check the output device.",
    tray_warning="Call Recorder — NO REMOTE AUDIO",
    live_recording="Recording",
    live_paused="Paused",
    live_finalizing="Finalizing transcript…",
    live_waiting="Listening…",
)


def strings(lang: str = "ru") -> Strings:
    return _EN if lang == "en" else _RU
