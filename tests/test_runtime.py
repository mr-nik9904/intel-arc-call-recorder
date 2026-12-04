"""Программа запускается в одном экземпляре; лог пишется в файл."""
import logging
import sys
import threading
import uuid
from pathlib import Path

from call_recorder.runtime import acquire_single_instance, setup_logging


def test_second_instance_is_refused() -> None:
    name = f"Local\\call-recorder-test-{uuid.uuid4()}"
    assert acquire_single_instance(name) is True
    assert acquire_single_instance(name) is False


def test_log_goes_to_file(tmp_path: Path) -> None:
    root = logging.getLogger()
    before = list(root.handlers)
    hooks = (sys.excepthook, threading.excepthook)
    setup_logging(tmp_path / "logs")
    try:
        logging.getLogger("t").info("проверка лога")
        for handler in root.handlers:
            handler.flush()
        assert "проверка лога" in (tmp_path / "logs" / "app.log").read_text(encoding="utf-8")
    finally:
        for handler in root.handlers[len(before):]:
            handler.close()
            root.removeHandler(handler)
        sys.excepthook, threading.excepthook = hooks
