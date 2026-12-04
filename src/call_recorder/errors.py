"""Ошибки настроек — отдельно, чтобы config и hotkey не импортировали друг друга по кругу."""
from __future__ import annotations


class ConfigError(ValueError):
    pass
