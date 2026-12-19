"""Sends log lines to the live log on the dashboard and to a local log file."""
from __future__ import annotations

import faulthandler
import logging
import sys
import threading
from logging.handlers import RotatingFileHandler

from PySide6.QtCore import QObject, Signal

from fisch_macro.paths import logs_dir

LEVELS = {"debug": logging.DEBUG, "info": logging.INFO, "warning": logging.WARNING}
# Big enough for a whole night at the debug level (about 1 MB an hour while fishing).
LOG_FILE_BYTES = 4_000_000
LOG_BACKUPS = 5

_crash_file = None      # kept open: Python writes to it if the app itself crashes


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
    logs = logs_dir()
    logs.mkdir(exist_ok=True)
    fh = RotatingFileHandler(logs / "fisch_macro.log", maxBytes=LOG_FILE_BYTES, backupCount=LOG_BACKUPS,
                             encoding="utf-8")
    fh.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(message)s"))
    fh.setLevel(logging.DEBUG)
    log.addHandler(fh)
    _catch_crashes(log, logs)
    return log


def _catch_crashes(log: logging.Logger, logs) -> None:
    """Errors nothing else caught go into the log, and a hard crash (Qt or a native library) leaves its
    trace in crash.log, so a crash can always be looked into afterwards."""
    global _crash_file
    if _crash_file is None:
        try:
            _crash_file = open(logs / "crash.log", "a", encoding="utf-8")
            faulthandler.enable(_crash_file, all_threads=True)
        except (OSError, RuntimeError, ValueError):
            _crash_file = None

    def on_error(kind, value, tb):
        log.critical("Unexpected error", exc_info=(kind, value, tb))

    def on_thread_error(args):
        if args.exc_type is SystemExit:
            return
        name = args.thread.name if args.thread else "?"
        log.critical("Unexpected error on the %s thread", name,
                     exc_info=(args.exc_type, args.exc_value, args.exc_traceback))

    sys.excepthook = on_error
    threading.excepthook = on_thread_error


def set_level(level: str) -> None:
    for h in logging.getLogger("fisch_macro").handlers:
        if isinstance(h, _QtHandler):
            h.setLevel(LEVELS.get(level, logging.INFO))
