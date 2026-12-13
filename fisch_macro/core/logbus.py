"""Sends log lines to the live log on the dashboard and to a local log file."""
from __future__ import annotations

import logging
from logging.handlers import RotatingFileHandler

from PySide6.QtCore import QObject, Signal

from fisch_macro.paths import data_dir

LEVELS = {"debug": logging.DEBUG, "info": logging.INFO, "warning": logging.WARNING}


class LogBus(QObject):
    line = Signal(str, int)  # formatted text, level number


class _QtHandler(logging.Handler):
    def __init__(self, bus: LogBus):
        super().__init__()
        self.bus = bus
        self.setFormatter(logging.Formatter("%(asctime)s  %(message)s", "%H:%M:%S"))

    def emit(self, record: logging.LogRecord) -> None:
        try:
            self.bus.line.emit(self.format(record), record.levelno)
        except RuntimeError:  # bus already deleted while the app closes
            pass


def setup(bus: LogBus, level: str = "info") -> logging.Logger:
    log = logging.getLogger("fisch_macro")
    log.setLevel(logging.DEBUG)
    log.handlers.clear()
    ui = _QtHandler(bus)
    ui.setLevel(LEVELS.get(level, logging.INFO))
    log.addHandler(ui)
    logs = data_dir() / "logs"
    logs.mkdir(exist_ok=True)
    fh = RotatingFileHandler(logs / "fisch_macro.log", maxBytes=1_000_000, backupCount=3, encoding="utf-8")
    fh.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(message)s"))
    fh.setLevel(logging.DEBUG)
    log.addHandler(fh)
    return log


def set_level(level: str) -> None:
    for h in logging.getLogger("fisch_macro").handlers:
        if isinstance(h, _QtHandler):
            h.setLevel(LEVELS.get(level, logging.INFO))
