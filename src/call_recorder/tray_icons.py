"""Иконки трея: обычные состояния и тревожный значок «нет звука собеседников»."""
from __future__ import annotations

from PIL import Image, ImageDraw

from call_recorder.controller import ControllerState

_COLORS: dict[ControllerState, tuple[int, int, int]] = {
    "idle": (148, 163, 184),
    "recording": (239, 68, 68),
    "finalizing": (245, 158, 11),
}


def icon(state: ControllerState) -> Image.Image:
    image = Image.new("RGBA", (64, 64), (0, 0, 0, 0))
    draw = ImageDraw.Draw(image)
    draw.ellipse((4, 4, 60, 60), fill=(15, 23, 42, 255))
    draw.ellipse((16, 16, 48, 48), fill=(*_COLORS[state], 255))
    return image


def warning_icon() -> Image.Image:
    image = Image.new("RGBA", (64, 64), (0, 0, 0, 0))
    draw = ImageDraw.Draw(image)
    draw.ellipse((4, 4, 60, 60), fill=(15, 23, 42, 255))
    draw.ellipse((16, 16, 48, 48), fill=(245, 158, 11, 255))
    draw.rectangle((30, 22, 34, 40), fill=(255, 255, 255, 255))
    draw.rectangle((30, 44, 34, 48), fill=(255, 255, 255, 255))
    return image
