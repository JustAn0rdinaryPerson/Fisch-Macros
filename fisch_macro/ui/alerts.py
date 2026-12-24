"""Server event alerts: runs the banner watcher and sends what it finds to Discord.

The watcher (core/events.py) runs on its own low-priority thread. This object
lives on the UI thread, starts and stops the watcher from the settings and the
fishing session, and sends each alert to your own Discord channel (the webhook
from the Discord alert card, see notify.py). Alerts go only to Discord: there
are no Windows notifications or sounds. Each one is also a log line and an
entry in Recent events under Alerts > Discord & events.
"""
from __future__ import annotations

import logging
import threading
import time
from collections import deque

from PySide6.QtCore import QObject, Signal
from fisch_macro.core import events
from fisch_macro.core.state import MacroState

log = logging.getLogger("fisch_macro")

# Steps where the fishing loop's timing matters most; the watcher reads no text during them.
BUSY_STATES = (MacroState.CASTING, MacroState.REELING, MacroState.NUKE)


class AlertsController(QObject):
    alerted = Signal(object)        # (time, Detected), on the UI thread
    status_changed = Signal(str)
    discord_result = Signal(bool, str)   # how the last Discord send went, on the UI thread
    _sent = Signal(bool, str)            # from the sending thread
    _found = Signal(object)         # from the watcher thread

    def __init__(self, ctx, parent=None, watcher_factory=None):
        super().__init__(parent)
        self.ctx = ctx
        self.recent: deque[tuple[float, events.Detected]] = deque(maxlen=50)
        self._busy = threading.Event()
        self._watcher: events.EventWatcher | None = None
        self._watcher_factory = watcher_factory or events.EventWatcher
        self.status = ""
        self._found.connect(self._on_found)
        self.last_result: tuple[bool, str] | None = None    # for a Discord tab opened after the send
        self.discord_result.connect(self._keep_result)
        self._sent.connect(self._on_sent)      # bound method of this UI-thread object, so it's queued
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

    def _on_sent(self, ok: bool, msg: str) -> None:
        self.discord_result.emit(ok, msg)

    def _keep_result(self, ok: bool, msg: str) -> None:
        self.last_result = (ok, msg)

    def notify(self, found: events.Detected, test: bool = False) -> bool:
        """Records the alert and sends it to Discord. False if it could not be sent (no webhook set)."""
        when = time.time()
        self.recent.appendleft((when, found))
        log.info("Event alert: %s (%s)", found.name, found.text)
        self.alerted.emit((when, found))
        sent = self._send_discord(found, test)
        if not sent:
            why = ("no webhook is saved (Alerts > Discord & events > Easy way)" if not self._notifier().loader()
                   else "another message was just sent; wait a few seconds")
            log.warning("Event alert not sent to Discord: %s", why)
            self.discord_result.emit(False, f"Not sent to Discord: {why}.")
        return sent

    def test(self) -> bool:
        """Sends a test alert to Discord, so you can see what an event alert looks like there."""
        return self.notify(events.Detected("test", "Test alert", "This is what an event alert looks like."),
                           test=True)

    def _notifier(self):
        if not hasattr(self.ctx, "notifier"):
            from fisch_macro.notify import Notifier
            self.ctx.notifier = Notifier()
        return self.ctx.notifier

    def _send_discord(self, found: events.Detected, test: bool) -> bool:
        banner = _plain(found.text)
        if test:
            text = f"**Test alert from Parallax:** event alerts will show up here.\n> {banner}"
        else:
            text = f"**{_plain(found.name)}** in your server.\n> {banner}"
        # wait=True: an event alert that comes right after another message is sent a moment later, not dropped.
        return self._notifier().post(text, self._sent.emit, wait=not test)


def _plain(text: str) -> str:
    """Banner text is read off the screen, so Discord formatting characters in it are shown as typed."""
    text = " ".join(str(text).split())[:400]
    for ch in "\\*_~`|>#[]()<":
        text = text.replace(ch, "\\" + ch)
    return text
