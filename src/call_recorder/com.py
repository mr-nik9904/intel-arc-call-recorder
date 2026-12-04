"""COM в текущем потоке: WASAPI и Core Audio без него падают с «Unanticipated host error»."""
from __future__ import annotations

import threading

_state = threading.local()


def ensure_com() -> None:
    """Инициализировать COM один раз на поток (потоки горячей клавиши, рекордера, финализации)."""
    if getattr(_state, "ready", False):
        return
    import comtypes

    comtypes.CoInitialize()
    _state.ready = True
