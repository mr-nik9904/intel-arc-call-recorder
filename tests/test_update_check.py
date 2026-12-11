"""Проверка обновлений: сравнение версий, сетевые ошибки и тексты уведомлений."""
from __future__ import annotations

import json

from call_recorder.update_check import UpdateInfo, check_for_update, update_message


def _payload(tag: str) -> str:
    return json.dumps({"tag_name": tag, "html_url": f"https://example.test/{tag}"})


def test_newer_release_is_reported() -> None:
    info = check_for_update("0.1.3", fetch=lambda url, timeout: _payload("v0.1.4"))
    assert info == UpdateInfo("v0.1.4", "https://example.test/v0.1.4")


def test_same_or_older_release_is_ignored() -> None:
    assert check_for_update("0.1.4", fetch=lambda url, timeout: _payload("v0.1.4")) is None
    assert check_for_update("0.2.0", fetch=lambda url, timeout: _payload("v0.1.9")) is None


def test_network_or_json_error_is_not_fatal() -> None:
    def broken(url: str, timeout: float) -> str:
        raise OSError("offline")

    assert check_for_update("0.1.3", fetch=broken) is None


def test_update_message_is_localized() -> None:
    info = UpdateInfo("v0.1.4", "https://example.test")
    assert update_message("ru", info)[0].startswith("Доступно")
    assert update_message("en", info)[0].startswith("Update")
