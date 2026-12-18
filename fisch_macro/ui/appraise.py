"""Runs Auto Appraise for the app: builds the screen reader and input for it, carries its progress
to the window, and makes sure it never runs while the macro fishes."""
from __future__ import annotations

import logging
import threading

from PySide6.QtCore import QObject, Signal

from fisch_macro.core import appraise, invui, win32

log = logging.getLogger("fisch_macro")


def live_inventory(reader) -> invui.Inventory:
    """An Inventory that reads the real screen and sends real input (only while Roblox is focused)."""
    local = threading.local()

    def grab(rect):
        if getattr(local, "grabber", None) is None:
            from fisch_macro.core.capture import Grabber
            local.grabber = Grabber()            # mss needs one per thread
        return local.grabber.grab(rect)

    def window():
        hwnd = win32.foreground_roblox()
        return win32.client_rect(hwnd) if hwnd else None

    keys = win32.Input(lambda: win32.foreground_roblox() is not None)
    return invui.Inventory(grab, reader.words, window, keys.tap_key, keys.click_at)


class AppraiseRunner(QObject):
    progress = Signal(object)    # dict from Appraiser.on_progress
    finished = Signal(str)       # why it stopped
    running_changed = Signal(bool)

    def __init__(self, ctx, parent=None):
        super().__init__(parent)
        self.ctx = ctx
        self.job: appraise.Appraiser | None = None
        self._reader = None
        self.finished.connect(self._done)
        ctx.controller.running_changed.connect(lambda on: on and self.stop())   # fishing comes first

    @property
    def running(self) -> bool:
        return self.job is not None

    def start(self) -> str:
        """Starts it; returns "" or why it can't start."""
        if self.job is not None:
            return "Auto Appraise is already running."
        if self.ctx.controller.running:
            return "Stop fishing first: Auto Appraise uses the inventory."
        if not win32.IS_WINDOWS:
            return "Auto Appraise needs Windows."
        if self._reader is None:
            from fisch_macro.core.catchinfo import Reader
            self._reader = Reader()
        if not self._reader.available:
            return ("Auto Appraise reads every button before it clicks it, and the Windows text reader isn't "
                    "available on this PC, so it won't run.")
        goal = appraise.Goal.from_settings(self.ctx.get)
        if not goal.mutations and not goal.min_kg:
            return "Set what you want first: mutations to stop on, or a weight."
        from fisch_macro.core import worth
        self.job = appraise.Appraiser(live_inventory(self._reader), goal, worth.mutation_names(),
                                      on_progress=self.progress.emit, on_done=self.finished.emit,
                                      focused=lambda: win32.foreground_roblox() is not None)
        self.job.start()
        self.running_changed.emit(True)
        return ""

    def stop(self) -> None:
        if self.job is not None:
            self.job.stop()

    def _done(self, _reason: str) -> None:
        self.job = None
        self.running_changed.emit(False)
