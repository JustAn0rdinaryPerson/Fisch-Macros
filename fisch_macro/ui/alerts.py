"""Server event alerts: runs the banner watcher and turns what it finds into notifications.

The watcher (core/events.py) runs on its own low-priority thread. This object
lives on the UI thread, starts and stops the watcher from the settings and the
fishing session, and shows each alert as a Windows notification, a sound, a
log line and an entry in Recent events. It never sends anything online.
"""
from __future__ import annotations

import logging
import sys
import threading
import time
from collections import deque

from PySide6.QtCore import QObject, Signal
from PySide6.QtWidgets import QApplication, QSystemTrayIcon

from fisch_macro import APP_NAME
from fisch_macro.core import events
from fisch_macro.core.state import MacroState

log = logging.getLogger("fisch_macro")

# Steps where the fishing loop's timing matters most; the watcher reads no text during them.
BUSY_STATES = (MacroState.CASTING, MacroState.REELING)


class AlertsController(QObject):
    alerted = Signal(object)        # (time, Detected), on the UI thread
    status_changed = Signal(str)
    _found = Signal(object)         # from the watcher thread

    def __init__(self, ctx, parent=None, watcher_factory=None):
        super().__init__(parent)
        self.ctx = ctx
        self.recent: deque[tuple[float, events.Detected]] = deque(maxlen=50)
        self._busy = threading.Event()
        self._watcher: events.EventWatcher | None = None
        self._watcher_factory = watcher_factory or events.EventWatcher
        self._tray: QSystemTrayIcon | None = None
        self.status = ""
        self._found.connect(self._on_found)
        ctx.setting_changed.connect(lambda path, _v: path.startswith("alerts.") and self.sync())
        ctx.values_reloaded.connect(self.sync)
        ctx.controller.running_changed.connect(lambda _r: self.sync())
        ctx.controller.state_changed.connect(self._on_state)

    # ------------------------------------------------------------ settings
    def options(self) -> events.WatchOptions:
        get = self.ctx.get
        return events.WatchOptions(
            interval_s=int(get("alerts.check_every_ms")) / 1000,
            picked=frozenset(get("alerts.events")),
            other=bool(get("alerts.other_banners")),
            cooldown_s=int(get("alerts.cooldown_min")) * 60,
        )

    def should_watch(self) -> bool:
        get = self.ctx.get
        if not get("alerts.enabled"):
            return False
        return get("alerts.when") == "always" or self.ctx.controller.running

    def sync(self) -> None:
        """Start, stop or update the watcher to match the settings and the session."""
        if not self.should_watch():
            self._stop_watcher()
            self._set_status("Off" if not self.ctx.get("alerts.enabled") else "Waiting for you to start fishing")
            return
        opts = self.options()
        if self._watcher is None:
            self._watcher = self._watcher_factory(self._found.emit, self._region, self._busy.is_set, opts)
            self._watcher.start()
            log.info("Event alerts: watching the banner for %d event%s", len(opts.picked),
                     "" if len(opts.picked) == 1 else "s")
        else:
            self._watcher.options = opts
        self._set_status(f"Watching for {len(opts.picked)} event{'' if len(opts.picked) == 1 else 's'}"
                         + (" and unknown banners" if opts.other else ""))

    def shutdown(self) -> None:
        self._stop_watcher()
        if self._tray is not None:
            self._tray.hide()

    def _stop_watcher(self) -> None:
        if self._watcher is not None:
            self._watcher.stop()
            self._watcher = None
            log.info("Event alerts: stopped watching")

    def _set_status(self, text: str) -> None:
        if text != self.status:
            self.status = text
            self.status_changed.emit(text)

    def _on_state(self, state) -> None:
        if state in BUSY_STATES:
            self._busy.set()
        else:
            self._busy.clear()

    # ------------------------------------------------------ watcher thread
    def _region(self):
        """The game area and its scale, or None unless Roblox is the window in front (runs on the watcher)."""
        from fisch_macro.core import capture, win32
        if not win32.foreground_roblox():
            return None
        return capture.watch_region(self.ctx.store.get)

    # -------------------------------------------------------------- alerts
    def _on_found(self, found: events.Detected) -> None:
        self.notify(found)

    def notify(self, found: events.Detected) -> None:
        when = time.time()
        self.recent.appendleft((when, found))
        log.info("Event alert: %s (%s)", found.name, found.text)
        if self.ctx.get("alerts.desktop_notification"):
            self._show_toast(found)
        if self.ctx.get("alerts.sound"):
            _beep()
        self.alerted.emit((when, found))

    def test(self) -> None:
        """Shows what an alert looks like, with the current notification and sound settings."""
        self.notify(events.Detected("test", "Test alert", "This is what an event alert looks like."))

    def _show_toast(self, found: events.Detected) -> None:
        if not QSystemTrayIcon.isSystemTrayAvailable():
            return
        if self._tray is None:
            from fisch_macro.ui import icons
            self._tray = QSystemTrayIcon(icons.app_icon(), self)
            self._tray.setToolTip(f"{APP_NAME}: event alerts")
        self._tray.show()
        self._tray.showMessage(f"{found.name}", found.text, QSystemTrayIcon.Information, 8000)


def _beep() -> None:
    if sys.platform == "win32":
        try:
            import winsound
            winsound.MessageBeep(winsound.MB_ICONASTERISK)
            return
        except Exception:  # noqa: BLE001
            pass
    app = QApplication.instance()
    if app is not None:
        app.beep()
