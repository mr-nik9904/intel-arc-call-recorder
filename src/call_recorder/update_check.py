"""Проверка последнего GitHub release без автозагрузки: только уведомление пользователю."""
from __future__ import annotations

import json
import logging
from collections.abc import Callable
from dataclasses import dataclass
from importlib.metadata import PackageNotFoundError, version
from urllib.request import Request, urlopen

log = logging.getLogger("update")
API = "https://api.github.com/repos/mr-nik9904/intel-arc-call-recorder/releases/latest"


@dataclass(frozen=True)
class UpdateInfo:
    tag: str
    url: str


def current_version() -> str:
    try:
        return version("intel-arc-call-recorder")
    except PackageNotFoundError:
        return "0.0.0"


def _as_tuple(tag: str) -> tuple[int, ...]:
    parts: list[int] = []
    for part in tag.lstrip("vV").split("."):
        digits = "".join(ch for ch in part if ch.isdigit())
        parts.append(int(digits) if digits else 0)
    return tuple(parts)


def _fetch(url: str, timeout: float) -> str:
    request = Request(url, headers={"User-Agent": "intel-arc-call-recorder", "Accept": "application/vnd.github+json"})
    with urlopen(request, timeout=timeout) as response:
        return str(bytes(response.read()).decode("utf-8"))


def check_for_update(current: str = "", *, timeout: float = 5.0,
                     fetch: Callable[[str, float], str] = _fetch) -> UpdateInfo | None:
    """Вернуть более новый GitHub release или None; сетевые ошибки только логируются."""
    current = current or current_version()
    try:
        data = json.loads(fetch(API, timeout))
        tag, url = str(data["tag_name"]), str(data["html_url"])
    except (OSError, ValueError, KeyError, TypeError) as exc:
        log.info("проверка обновлений недоступна: %s", exc)
        return None
    if _as_tuple(tag) <= _as_tuple(current):
        return None
    return UpdateInfo(tag, url)


def update_message(ui_lang: str, info: UpdateInfo) -> tuple[str, str]:
    if ui_lang == "en":
        return "Update available", f"Version {info.tag}. Download: {info.url}"
    return "Доступно обновление", f"Версия {info.tag}. Скачать: {info.url}"
