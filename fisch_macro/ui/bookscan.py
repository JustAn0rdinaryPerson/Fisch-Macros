"""Runs the Bestiary scan for the app: builds the screen reader and input for it, carries its progress
to the window, saves what it found, and makes sure it never runs while the macro fishes or appraises."""
from __future__ import annotations

import logging
import re
import threading

from PySide6.QtCore import QObject, Signal

from fisch_macro.core import bookscan, win32

log = logging.getLogger("fisch_macro")


def live_book(reader) -> bookscan.BookUI:
    """A BookUI that reads the real Roblox window and sends real input (only while Roblox is focused)."""
    local = threading.local()

    def grab():
        hwnd = win32.foreground_roblox()
        rect = win32.client_rect(hwnd) if hwnd else None
        if not rect:
            return None
        if getattr(local, "grabber", None) is None:
            from fisch_macro.core.capture import Grabber
            local.grabber = Grabber()            # mss needs one per thread
        return local.grabber.grab(rect), rect

    keys = win32.Input(lambda: win32.foreground_roblox() is not None)
    return bookscan.BookUI(grab, reader.words, keys.tap_key, keys.click_at, keys.point_at, keys.scroll)


def _page_shot_saver(kind: str = ""):
    """Saves the scan's pictures into debug_screenshots/bestiary_scan, replacing that kind's last scan:
    whole-window pictures as PNG, and the grid after each scroll ("step NNN") as small JPEGs so a missed
    name can be traced to the screen it should have been read from."""
    import cv2

    from fisch_macro.paths import bestiary_shots_dir
    folder = bestiary_shots_dir()
    folder.mkdir(parents=True, exist_ok=True)
    prefix = f"{kind} " if kind else ""
    for old in list(folder.glob(f"{prefix}*.png")) + list(folder.glob(f"{prefix}*.jpg")):
        try:
            old.unlink()
        except OSError:
            pass
    saved: set[str] = set()

    def save(page: str, img) -> None:
        if page in saved:
            return
        saved.add(page)
        name = prefix + (re.sub(r"[^A-Za-z0-9 _-]+", "", page).strip() or "page")
        try:
            if page.startswith("step "):
                cv2.imwrite(str(folder / f"{name}.jpg"), img, [cv2.IMWRITE_JPEG_QUALITY, 80])
            else:
                cv2.imwrite(str(folder / f"{name}.png"), img)
        except Exception:  # noqa: BLE001 - a picture is only a help
            log.debug("Couldn't save the Bestiary scan picture of %s", page, exc_info=True)

    return save


class BookScanRunner(QObject):
    progress = Signal(object)       # dict from BookScanner.on_progress
    finished = Signal(str, object)  # why it stopped, results
    running_changed = Signal(bool)

    def __init__(self, ctx, book, parent=None):
        super().__init__(parent)
        self.ctx = ctx
        self.book = book
        self.job: bookscan.BookScanner | None = None
        self.kind = ""
        self._reader = None
        self.finished.connect(self._done)
        ctx.controller.running_changed.connect(lambda on: on and self.stop())   # fishing comes first

    @property
    def running(self) -> bool:
        return self.job is not None

    def start(self, kind: str) -> str:
        """Starts a scan of "bestiary" or "rods"; returns "" or why it can't start."""
        if self.job is not None:
            return "A scan is already running."
        if self.ctx.controller.running:
            return "Stop fishing first: the scan opens the Bestiary."
        if getattr(self.ctx, "appraise", None) is not None and self.ctx.appraise.running:
            return "Stop Auto Appraise first."
        if not win32.IS_WINDOWS:
            return "The Bestiary scan needs Windows."
        if self._reader is None:
            from fisch_macro.core.catchinfo import Reader
            self._reader = Reader()
        if not self._reader.available:
            return ("The scan reads the Bestiary with the Windows text reader, and it isn't available on this PC, "
                    "so it won't run. You can still tick things off by hand.")
        key = str(self.ctx.get("progress.bestiary_key") or "h")
        shots = _page_shot_saver("rods" if kind == "rods" else "fish") if self.ctx.get("progress.save_pages") else None
        self.kind = kind
        self.job = bookscan.BookScanner(live_book(self._reader), kind, key=key,
                                        on_progress=self.progress.emit, on_done=self.finished.emit,
                                        focused=lambda: win32.foreground_roblox() is not None,
                                        on_page_shot=shots)
        self.job.start()
        self.running_changed.emit(True)
        return ""

    def stop(self) -> None:
        if self.job is not None:
            self.job.stop()

    def _done(self, reason: str, results: dict) -> None:
        kind = self.kind
        self.job = None
        seen = results.get("seen", {}) if isinstance(results, dict) else {}
        if seen:
            changed = self.book.apply_scan(kind, seen, results.get("percents"))
            log.info("Bestiary scan saved: %d entries read, %d changed", len(seen), changed)
        self.running_changed.emit(False)
