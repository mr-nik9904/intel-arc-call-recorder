"""Аудиодиагностика --doctor: роли, активные выходы и предупреждение о чужом endpoint."""
from __future__ import annotations

from call_recorder.audio_route import RenderDevice, SessionInfo
from call_recorder.doctor_audio import RoleDefault, routing_report


def device(name: str, peak: float = 0.0, sessions: tuple[SessionInfo, ...] = (), *,
           id: str | None = None) -> RenderDevice:
    return RenderDevice(id=id or name, name=name, peak=peak, sessions=sessions)


def test_report_shows_roles_devices_and_selection() -> None:
    report = routing_report(
        roles=lambda: (RoleDefault("console", "hp", "HP 24f"),
                       RoleDefault("communications", "buds", "Buds3 Pro")),
        probe=lambda: (device("HP 24f", id="hp"),
                       device("Buds3 Pro", id="buds", sessions=(SessionInfo(7, "YandexTelemost.exe", True),))),
        defaults=lambda: frozenset({"hp"}),
    )
    text = "\n".join(report)
    assert "console=«HP 24f»" in text
    assert "communications=«Buds3 Pro»" in text
    assert "selected loopback: «Buds3 Pro»" in text


def test_report_warns_when_meeting_session_is_on_another_device() -> None:
    report = routing_report(
        roles=lambda: (RoleDefault("console", "hp", "HP 24f"),),
        probe=lambda: (device("HP 24f", id="hp"),
                       device("Buds3 Pro", id="buds", sessions=(SessionInfo(7, "YandexTelemost.exe", False),))),
        defaults=lambda: frozenset({"hp"}),
    )
    text = "\n".join(report)
    assert "meeting audio session" in text
    assert "Buds3 Pro" in text


def test_report_survives_probe_failure() -> None:
    def broken() -> tuple[RenderDevice, ...]:
        raise RuntimeError("COM упал")

    report = routing_report(roles=lambda: (), probe=broken, defaults=lambda: frozenset())
    assert any("routing probe" in line and "COM упал" in line for line in report)
