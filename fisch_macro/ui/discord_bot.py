"""Connects your Discord bot to the app: turns what the macro does into posts in the right channels.

Lives on the UI thread; the sending and the live connection run on the hub's own threads (see
fisch_macro/discord/hub.py), so nothing here ever waits on the internet.
"""
from __future__ import annotations

import logging
import time

from PySide6.QtCore import QObject, QTimer, Signal

from fisch_macro import __version__
from fisch_macro.core import worth
from fisch_macro.discord import answers
from fisch_macro.discord.api import plain
from fisch_macro.discord.hub import DiscordHub

log = logging.getLogger("fisch_macro")

BOARD_EVERY_MS = 15_000
LOG_EVERY_MS = 30_000
HOUR_MS = 3_600_000
MAX_LOG_LINES = 15
REAL_ONLY = ("catches", "rare", "lost", "worth", "hourly", "summary", "goals")


PICTURE_MAX_W = 1280


def roblox_picture() -> bytes | None:
    """A PNG of the Roblox window's game area only (never your other windows or screens), at most
    PICTURE_MAX_W wide, or None when Roblox isn't open or is minimized. Kept only in memory."""
    from fisch_macro.core import win32
    hwnd = win32.find_roblox()
    rect = win32.client_rect(hwnd) if hwnd else None
    if not rect or rect[2] < 50 or rect[3] < 50:
        return None
    import cv2
    from fisch_macro.core.capture import Grabber
    g = Grabber()
    try:
        img = g.grab(list(rect))
    finally:
        g.close()
    h, w = img.shape[:2]
    if w > PICTURE_MAX_W:
        img = cv2.resize(img, (PICTURE_MAX_W, int(h * PICTURE_MAX_W / w)), interpolation=cv2.INTER_AREA)
    ok, buf = cv2.imencode(".png", img[:, :, :3])
    return buf.tobytes() if ok else None


class DiscordBridge(QObject):
    status_changed = Signal(str, bool)     # on the UI thread
    _status = Signal(str, bool)            # from the bot's threads
    _command = Signal(str)                 # a remote control command, carried to the UI thread

    def __init__(self, ctx, parent=None, hub: DiscordHub | None = None):
        super().__init__(parent)
        self.ctx = ctx
        c = ctx.controller
        self.hub = hub or DiscordHub(source=answers.Source(history_path=None, live=self._live))
        self.hub.source.live = self._live
        self.hub.on_status.append(self._status.emit)
        self._status.connect(self.status_changed)
        self._command.connect(self._run_command)
        self.hub.control = self._control
        self.hub.snapshot = roblox_picture
        self._log_lines: list[str] = []
        self._best = 0
        self._hour_mark = 0
        self._board = QTimer(self)
        self._board.setSingleShot(True)
        self._board.timeout.connect(self._update_board)
        self._logs = QTimer(self)
        self._logs.setSingleShot(True)
        self._logs.timeout.connect(self._flush_logs)
        self._hourly = QTimer(self)
        self._hourly.setInterval(HOUR_MS)
        self._hourly.timeout.connect(self._hourly_report)
        c.running_changed.connect(self._running_changed)
        c.paused_changed.connect(self._paused_changed)
        c.catch_recorded.connect(self._catch)
        c.session_ended.connect(self._ended)
        c.no_catch.connect(self._no_catch)
        self._power_warned = False
        ctx.power_changed.connect(self._power)
        ctx.bus.line.connect(self._log_line)
        ctx.setting_changed.connect(lambda path, _v: path.startswith("discord.") and self.apply_settings())
        ctx.values_reloaded.connect(self.apply_settings)
        self.apply_settings()

    # ------------------------------------------------------------ setup
    def apply_settings(self) -> None:
        get = self.ctx.get
        self.hub.enabled = {k: bool(get(f"discord.{k}")) for k in
                            ("catches", "lost", "worth", "hourly", "summary", "status", "goals", "logs", "updates")}
        self.hub.enabled["rare"] = True
        self.hub.owner_only = bool(get("discord.owner_only"))
        self.hub.remote = bool(get("discord.remote"))
        self.hub.sync_commands()
        self.hub.source.include_demo = bool(get("discord.include_demo"))
        from fisch_macro import paths
        self.hub.source.history_path = paths.history_file()

    def start(self) -> None:
        """Connects the bot if it's set up, and says so if the app was just updated."""
        self.hub.start()
        last = self.hub.config.get("last_version")
        if self.hub.config.ready and last != __version__:
            if last:
                self._post("updates", f"**Parallax {__version__}** is installed (was {plain(last, 20)}).")
            self.hub.config.set(last_version=__version__)
        updater = getattr(self.ctx, "updater", None)
        if updater is not None:
            updater.changed.connect(lambda: self._update_state(updater))

    def shutdown(self) -> None:
        self._flush_logs()
        self.hub.shutdown()

    def _control(self, name: str) -> str:
        """Called on the bot's thread: answers right away and does the command on the UI thread."""
        c = self.ctx.controller
        if not c.running:
            return "The macro isn't running." if name != "stop" else "The macro is already stopped."
        if name == "pause" and c.paused:
            return "Already paused."
        if name == "resume" and not c.paused:
            return "It isn't paused."
        self._command.emit(name)
        return {"stop": "Stopping the macro.", "pause": "Pausing the macro.",
                "resume": "Resuming. Roblox must be the focused window on your PC for it to fish."}[name]

    def _run_command(self, name: str) -> None:
        c = self.ctx.controller
        if not c.running:
            return
        if name == "stop":
            c.stop("stopped from Discord")
        elif name == "pause" and not c.paused:
            log.info("Paused from Discord")
            c.toggle_pause()
        elif name == "resume" and c.paused:
            log.info("Resumed from Discord")
            c.toggle_pause()

    def _live(self) -> answers.Live:
        c = self.ctx.controller
        return answers.Live(stats=c.stats, running=c.running, paused=getattr(c, "paused", False),
                            rod=self.ctx.get("rod.name") or "", demo=c.engine.demo)

    # ------------------------------------------------------------ helpers
    def _counts(self) -> bool:
        """False for demo sessions, unless Include demo sessions is on."""
        return not self.ctx.controller.engine.demo or bool(self.ctx.get("discord.include_demo"))

    def _post(self, channel: str, text: str) -> bool:
        if channel in REAL_ONLY and not self._counts():
            return False
        return self.hub.post(text, channel=channel)

    def _tag(self) -> str:
        return " (demo)" if self.ctx.controller.engine.demo else ""

    # ------------------------------------------------------------ session events
    def _running_changed(self, running: bool) -> None:
        if running:
            self._best = 0
            self._hour_mark = 0
            self._power_warned = False
            self.hub.new_board("worth")
            rod = self.ctx.get("rod.name")
            self._post("status", f"**Started fishing**{self._tag()}" + (f" with {plain(rod, 60)}." if rod else "."))
            self._hourly.start()
        else:
            self._hourly.stop()

    def _paused_changed(self, paused: bool) -> None:
        if self.ctx.controller.running:
            self._post("status", "**Paused.**" if paused else "**Resumed fishing.**")

    def _no_catch(self, minutes: int) -> None:
        """The macro is still fishing but hasn't caught anything for a while: one message per dry spell."""
        if not self._counts():
            return
        rod = self.ctx.controller.stats.rod
        self._post("status" if self.hub.can_post("status") else "alerts",
                   f"⚠️ **Nothing caught for {minutes} minute{'' if minutes == 1 else 's'}**"
                   + (f" with {plain(rod, 60)}" if rod else "") + ". The macro is still running, so check that your "
                   "character faces the water.")

    def _catch(self, rec) -> None:
        if not self._counts():
            return
        if rec.ok:
            line, p = answers.catch_line(rec.fish, rec.kg)
            if not rec.fish:
                line = "A fish (name not read)" + (f" ({rec.kg:g} kg)" if rec.kg else "")
            extra = f" · {p.rarity}" if p.rarity else ""
            self._post("catches", f"🎣 {line}{extra} · reeled in {rec.reel_s:.1f} s")
            threshold = int(self.ctx.get("discord.rare_value") or 0)
            if p.rare or p.mutations or (threshold and p.value is not None and p.value >= threshold):
                why = p.rarity if p.rare else "mutated" if p.mutations else "big value"
                self._post("rare", f"✨ **{line}** ({why})")
            s = self.ctx.controller.stats
            if s.streak >= 5 and s.streak % 5 == 0 and s.streak > self._best:
                self._best = s.streak
                self._post("goals", f"🔥 **{s.streak} in a row!** Best streak this session.")
            if not self._board.isActive():
                self._board.start(BOARD_EVERY_MS)
        else:
            what = plain(rec.fish, 60) if rec.fish else "A fish"
            self._post("lost", f"💨 {what} got away: {plain(rec.reason or 'escaped', 80)}")

    def _power(self, info: dict) -> None:
        """A Sovereign-enchanted rod's power level: one message when it gets low, one when refills stop."""
        rod, level = plain(info["rod"], 60), info["power"]
        profile = self.ctx.controller.profile.get("power", {})
        if info.get("problem"):
            self._post("status", f"⚡ **Power refills stopped:** {plain(info['problem'], 120)}. {rod} is at {level:g}%.")
        warn = float(profile.get("warn_below", 0) or 0)
        if level >= warn:
            self._power_warned = False
        elif not self._power_warned:
            self._power_warned = True
            self._post("status", f"⚡ **Low power:** {rod} is down to {level:g}%. Enchant or Exalted Relics refill it.")

    def _update_board(self) -> None:
        if self._counts():
            c = self.ctx.controller
            self.hub.board("worth", answers.worth_board(c.stats, c.running))

    def _ended(self, stats, reason: str) -> None:
        self._hourly.stop()
        self._board.stop()
        goal = bool(getattr(self.ctx.controller, "goal_reached", False))
        self._post("status", f"**Stopped{self._tag()}:** {plain(reason, 120)}.")
        if goal:
            self._post("goals", f"🏁 **Goal reached:** {plain(reason, 120)}.")
        if not stats.records:
            return
        self._update_board()
        total, unpriced, priced = answers.run_worth(stats.records)
        hours = stats.elapsed() / 3600
        lines = [f"## Session ended{self._tag()}", f"**Why:** {plain(reason, 120)}",
                 f"**Time:** {answers.duration(stats.elapsed())}" + (f" with {plain(stats.rod, 60)}" if stats.rod else ""),
                 f"**Caught:** {stats.caught}, lost {stats.failed} ({stats.success_rate:.0%} landed), "
                 f"{stats.per_hour():.0f} per hour",
                 f"**Worth:** {worth.money(total)}" + (f" ({worth.money(total / hours)} per hour)" if hours > 0.05 else ""),
                 f"**Best streak:** {stats.best_streak} · average reel {stats.avg_reel_s:.1f} s"]
        if priced:
            lines.append("**Most valuable:** " + ", ".join(answers.catch_line(f, k)[0] for _v, f, k in priced[:3]))
        if unpriced:
            lines.append(f"-# {unpriced} catches not valued: the name or weight wasn't read.")
        self._post("summary", "\n".join(lines))

    def _hourly_report(self) -> None:
        c = self.ctx.controller
        if not c.running or not self._counts():
            return
        recent = [r for r in c.stats.records[self._hour_mark:]]
        self._hour_mark = len(c.stats.records)
        caught = [r for r in recent if r.ok]
        total, unpriced, priced = answers.run_worth(recent)
        text = (f"🕐 **Last hour:** {len(caught)} caught, {len(recent) - len(caught)} lost, worth "
                f"**{worth.money(total)}**. Session so far: {c.stats.caught} fish.")
        if priced:
            text += f"\nBest: {answers.catch_line(priced[0][1], priced[0][2])[0]}"
        self._post("hourly", text)

    # ------------------------------------------------------------ logs and updates
    def _log_line(self, text: str, level: int) -> None:
        if level < logging.WARNING or "Discord" in text or not self.hub.can_post("logs"):
            return
        self._log_lines.append(text)
        del self._log_lines[:-MAX_LOG_LINES]
        if not self._logs.isActive():
            self._logs.start(LOG_EVERY_MS)

    def _flush_logs(self) -> None:
        if not self._log_lines:
            return
        body = "\n".join(line.replace("```", "'''") for line in self._log_lines)[:1800]
        self._log_lines.clear()
        self.hub.post(f"```\n{body}\n```", channel="logs")

    def _update_state(self, updater) -> None:
        info = getattr(updater, "info", None)
        if updater.state == "available" and info is not None:
            if self.hub.config.ready and self.hub.config.get("announced") != info.version:
                self.hub.config.set(announced=info.version)
                self._post("updates", f"**Parallax {plain(info.version, 20)}** is ready to install "
                                      f"(you have {__version__}). Update from the app's top bar.")
