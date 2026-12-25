"""The fishing engine interface, a demo engine, and the session controller.

`LiveEngine` (core/live_engine.py) is the real one. `DemoEngine` walks
through the same states (cast, wait, shake, reel) with made-up timings, so
the dashboard, failsafes and history can be tried without the game. It never
touches the mouse or keyboard. Both emit the same signals, so nothing else in
the app cares which one runs. Later modules (auto appraise,
Discord alerts) hook into `SessionController` signals.
"""
from __future__ import annotations

import logging
import random
import time

from PySide6.QtCore import QObject, QTimer, Signal

from fisch_macro.core import rods
from fisch_macro.core.state import MacroState
from fisch_macro.core.stats import CatchRecord, SessionStats

log = logging.getLogger("fisch_macro")

FISH_ON = (MacroState.SHAKING, MacroState.REELING)   # a fish is on the line

# Made-up names so the demo fills the Fish by rod table. Not real fish from the game.
DEMO_FISH = ("Demo Minnow", "Demo Perch", "Demo Pike", "Demo Eel", "Demo Sunfish")


class FishingEngine(QObject):
    """Base class for anything that runs the fishing loop."""

    state_changed = Signal(object)      # MacroState
    catch_finished = Signal(object)     # CatchRecord
    activity = Signal()                 # something was detected (resets the idle failsafe)
    focus_lost = Signal()               # Roblox stopped being the focused window
    reel_sample = Signal(object)        # trackview.ReelSample, only while view_on (Reel tracking window)
    calibration_progress = Signal(object)   # dict: what calibration has learned so far (live engine)

    power_read = Signal(object)         # dict: a Sovereign-enchanted rod's power level (see LiveEngine._power)

    terminus_news = Signal(object)      # dict: how a Terminus run is going (see LiveEngine._terminus)

    demo = False
    terminus = False                    # a Terminus run: only reel, never cast (set before start)
    tuner = None                        # RodTuner with this rod's learned values, or None

    def configure(self, profile: dict) -> None:
        self.profile = profile

    def start(self) -> None: ...
    def stop(self) -> None: ...
    def pause(self) -> None: ...
    def resume(self) -> None: ...

    def release_inputs(self) -> None:
        """Lets go of any held mouse button or key. Called on every stop."""


class DemoEngine(FishingEngine):
    """Pretends to fish so the app can be clicked through without the game."""

    demo = True

    def __init__(self, parent=None):
        super().__init__(parent)
        self.profile: dict = {}
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.timeout.connect(self._advance)
        self._state = MacroState.IDLE
        self._phase_started = 0.0
        self._shake_s = 0.0
        self._remaining_ms = 0
        self.speed = 4.0  # demo runs faster than real time so stats move

    def _ms(self, ms: float) -> int:
        jitter = self.profile.get("casting", {}).get("jitter_ms", 0)
        return max(50, int((ms + random.uniform(-jitter, jitter)) / self.speed))

    def _go(self, state: MacroState, after_ms: float) -> None:
        self._state = state
        self._phase_started = time.time()
        self.state_changed.emit(state)
        self._timer.start(self._ms(after_ms))

    def start(self) -> None:
        log.info("Demo mode: no input is sent to the game.")
        delay = self.profile.get("casting", {}).get("delay_before_ms", 1500)
        self._go(MacroState.CASTING, delay)

    def stop(self) -> None:
        self._timer.stop()
        self._state = MacroState.IDLE

    def pause(self) -> None:
        self._remaining_ms = max(50, self._timer.remainingTime())
        self._timer.stop()

    def resume(self) -> None:
        self.state_changed.emit(self._state)
        self._timer.start(self._remaining_ms or 200)

    def _odds(self) -> float:
        r = self.profile.get("rod", {})
        c = rods.combine_profile(r)
        return max(0.55, min(0.97, 0.8 + c.control * 0.3 + c.resilience / 400))

    def _advance(self) -> None:
        p = self.profile
        if self._state == MacroState.CASTING:
            hold = p.get("casting", {}).get("hold_ms", 900)
            log.info("Cast (hold %d ms)", hold + random.randint(-20, 20))
            self.activity.emit()
            self._go(MacroState.WAITING, random.uniform(2500, 9000))
        elif self._state == MacroState.WAITING:
            log.info("Bite detected, shaking")
            self.activity.emit()
            self._shake_s = random.uniform(1.2, 3.5)
            self._go(MacroState.SHAKING, self._shake_s * 1000)
        elif self._state == MacroState.SHAKING:
            if random.random() < 0.03:
                self._finish(False, "shake timeout", 0.0)
                return
            log.info("Shake done (%d clicks)", random.randint(3, 9))
            self.activity.emit()
            self._go(MacroState.REELING, random.uniform(3500, 11000))
        elif self._state == MacroState.REELING:
            reel_s = (time.time() - self._phase_started) * self.speed
            ok = random.random() < self._odds()
            self._finish(ok, "" if ok else "fish escaped", reel_s)
        elif self._state in (MacroState.CAUGHT, MacroState.FAILED):
            self._go(MacroState.CASTING, p.get("casting", {}).get("delay_before_ms", 1500))

    def _finish(self, ok: bool, reason: str, reel_s: float) -> None:
        fish = random.choice(DEMO_FISH) if reason != "shake timeout" else ""
        rec = CatchRecord(time.time(), ok, reel_s=reel_s, shake_s=self._shake_s, reason=reason,
                          fish=fish if ok else "", kg=round(random.uniform(0.5, 40), 1) if ok else None,
                          kind=random.choice(("calm", "calm", "fast", "erratic")) if fish else "")
        if ok:
            log.info("Reel complete, fish caught (%.1f s)", reel_s)
        else:
            log.warning("Catch failed: %s", reason)
        self.catch_finished.emit(rec)
        self._go(MacroState.CAUGHT if ok else MacroState.FAILED, 900)


def goal_fish(goals: dict, rec: CatchRecord) -> str:
    """The stop reason if this catch reaches a fish goal (a fish on the list, or heavier than the
    weight goal), else ""."""
    if not rec.ok:
        return ""
    names = [n.strip().casefold() for n in str(goals.get("stop_on_fish", "") or "").split(",") if n.strip()]
    if rec.fish and any(n in rec.fish.casefold() for n in names):
        return f"caught {rec.fish}"
    kg = float(goals.get("stop_over_kg", 0) or 0)
    if kg and rec.kg is not None and rec.kg >= kg:
        return f"caught a {rec.kg:g} kg fish{' (' + rec.fish + ')' if rec.fish else ''}"
    return ""


class SessionController(QObject):
    """Runs one engine, keeps session stats and enforces the safety settings."""

    running_changed = Signal(bool)
    paused_changed = Signal(bool)
    state_changed = Signal(object)
    stats_changed = Signal()
    tick = Signal(float)                # active seconds
    session_ended = Signal(object, str)  # SessionStats, stop reason
    catch_recorded = Signal(object)      # CatchRecord, after the session stats took it
    calibration_ended = Signal(object, bool)   # RodTuner, reached its catches in a row
    calibration_progress = Signal(object)      # dict: how calibration is going (see calibration_info)
    reel_sample = Signal(object)        # the engine's reel frames, for the Reel tracking window
    power_read = Signal(object)         # the engine's power level readings and refills (dict)
    terminus_news = Signal(object)      # the engine's Terminus run: which boss is on, how it ended (dict)
    no_catch = Signal(int)              # still fishing, but nothing caught for this many minutes
    start_blocked = Signal(object)      # list of health.Finding: why Start didn't start

    def __init__(self, engine: FishingEngine, get_profile, parent=None):
        super().__init__(parent)
        self.engine: FishingEngine | None = None
        self.get_profile = get_profile   # callable -> (profile name, profile values)
        self.make_tuner = None           # callable (name, profile, calibrating) -> RodTuner, set by the app
        self.make_watch = None           # callable () -> gamewatch.GameWatch for real fishing, set by the app
        self.watch = None
        self.trouble = False             # it stopped because Roblox closed, crashed or disconnected
        self.preflight = None            # callable () -> list of problems that stop real fishing starting
        self.tuner = None
        self.calibrating = False
        self.terminus = False            # this session is a Terminus run (kept after it ends)
        self.goal_reached = False
        self.calibration_info: dict = {}
        self.stats = SessionStats()
        self.running = False
        self.paused = False
        self.state = MacroState.IDLE
        self._stop_after_fish: tuple[str, bool] | None = None   # a stop waiting for the fish on the line
        self._last_activity = time.time()
        self._dry_from = 0.0             # fishing time (stats.elapsed) at the last catch or the start
        self._dry_told = False           # no_catch was sent for this dry spell
        self._next_break_at: float | None = None
        self._break_until: float | None = None
        self._view_on = False
        self._clock = QTimer(self)
        self._clock.setInterval(1000)
        self._clock.timeout.connect(self._on_tick)
        self.set_engine(engine)

    def set_engine(self, engine: FishingEngine) -> None:
        """Swaps the engine (real or demo). Only while stopped."""
        if self.running:
            raise RuntimeError("stop the session before switching engines")
        old = self.engine
        if old is not None:
            for sig in (old.state_changed, old.catch_finished, old.activity, old.focus_lost, old.reel_sample,
                        old.calibration_progress, old.power_read, old.terminus_news):
                try:
                    sig.disconnect()
                except (RuntimeError, TypeError):
                    pass
            old.deleteLater()
        self.engine = engine
        engine.setParent(self)
        engine.state_changed.connect(self._on_state)
        engine.catch_finished.connect(self._on_catch)
        engine.activity.connect(self._on_activity)
        engine.focus_lost.connect(self._on_focus_lost)
        engine.reel_sample.connect(self.reel_sample)
        engine.calibration_progress.connect(self._on_calibration_progress)
        engine.power_read.connect(self.power_read)
        engine.terminus_news.connect(self._on_terminus)
        engine.view_on = self._view_on

    def set_view(self, on: bool) -> None:
        """A reel viewer (the Reel tracking window or the live overlay) opened or closed: the engine
        only sends frames while at least one is open."""
        self._viewers = max(0, getattr(self, "_viewers", 0) + (1 if on else -1))
        self._view_on = self._viewers > 0
        if self.engine is not None:
            self.engine.view_on = self._view_on

    # ------------------------------------------------------------ controls
    def toggle(self) -> None:
        self.stop("stopped by you") if self.running else self.start()

    def start(self, calibrate: bool = False, watch: bool = False, full: bool = False, terminus: bool = False) -> None:
        """Starts fishing. calibrate: a calibration run, which fishes until it catches
        learning.calibration_streak fish in a row (or learning.preset_check_streak for a rod started
        from a preset, unless full); watch: you reel the first few fish yourself while the macro only
        watches. terminus: a run through the Terminus challenge: it only reels, boss after boss, and
        stops when the challenge is over."""
        if self.running:
            return
        name, profile = self.get_profile()
        if not self._preflight_ok(profile):
            return
        self.profile = profile
        self.calibrating = calibrate
        self.tuner = self.make_tuner(name, profile, calibrate) if self.make_tuner else None
        self._full_calibration = full
        self.calibration_info = {"phase": "watch" if watch else "macro", "goal": self._calibration_target(),
                                 "streak": 0, "best": 0, "reels": 0, "preset": self.preset_check} if calibrate else {}
        if hasattr(self.engine, "calibration"):
            self.engine.calibration = {"watch": watch, "goal": self._calibration_target()} if calibrate else None
        self.terminus = self.engine.terminus = terminus and not self.engine.demo
        self.engine.tuner = self.tuner
        self.stats = SessionStats(profile=name, rod=profile.get("rod", {}).get("name", ""))
        self.stats.resume_clock()
        self.engine.configure(profile)
        self.watch = None
        if self.make_watch is not None and not self.engine.demo and \
                profile.get("safety", {}).get("stop_on_disconnect", True):
            try:
                self.watch = self.make_watch()
            except Exception:  # never stop you fishing because the watcher couldn't start
                log.exception("Couldn't start watching for Roblox closing or disconnecting")
        self.running, self.paused = True, False
        self._last_activity = time.time()
        self._dry_from, self._dry_told = 0.0, False
        if self.terminus:
            self._next_break_at = None         # a break would lose the run
        else:
            self._schedule_break()
        self._clock.start()
        if calibrate and self.preset_check:
            log.info("Quick check of the preset (%s) with profile \"%s\": it fishes until it catches %d in a row",
                     self.tuner.state.preset.get("from", ""), name, self._calibration_target())
        elif self.terminus:
            log.info("Terminus run started with profile \"%s\": use the Terminus item now. The macro only reels, "
                     "it never casts", name)
        elif calibrate:
            log.info("Calibration started with profile \"%s\": it learns this rod's reel and keeps going until "
                     "it catches %d fish in a row", name, self._calibration_target())
        else:
            log.info("Session started with profile \"%s\"", name)
        self.running_changed.emit(True)
        self.stats_changed.emit()
        self.engine.start()

    def _preflight_ok(self, profile: dict) -> bool:
        """The Start check: real fishing doesn't start while something it needs is missing (Roblox
        closed, a Roblox setting the chosen shake mode needs). Demo never needs the game."""
        if self.engine.demo or self.preflight is None:
            return True
        if not profile.get("safety", {}).get("check_on_start", True):
            return True
        try:
            problems = list(self.preflight())
        except Exception:  # a broken check must never stop you fishing
            log.exception("The Start check hit an error, starting anyway")
            return True
        if not problems:
            return True
        for f in problems:
            log.warning("Can't start yet: %s. %s", f.title, f.detail)
        self.start_blocked.emit(problems)
        return False

    def stop(self, reason: str = "stopped by you", goal: bool = False, trouble: bool = False) -> None:
        """Stops fishing. goal: it stopped because a session goal was reached (see goal_reached);
        trouble: Roblox closed, crashed or disconnected (see trouble)."""
        self._stop_after_fish = None
        if not self.running:
            return
        self.goal_reached = goal
        self.trouble = trouble
        self.watch = None
        # Not running any more before the engine stops: stopping it can still hand over the last catch
        # (its name was being read), which is counted but must not stop the session a second time.
        self.running = False
        self.engine.stop()
        self.engine.release_inputs()
        self.stats.pause_clock()
        self._clock.stop()
        self.running, self.paused = False, False
        self._break_until = None
        self._set_state(MacroState.IDLE)
        log.info("Session stopped: %s", reason)
        if self.calibrating and self.tuner is not None:
            self.calibration_ended.emit(self.tuner, self.stats.best_streak >= self._calibration_target())
        self.calibrating = False
        self.running_changed.emit(False)
        self.session_ended.emit(self.stats, reason)

    def emergency_stop(self) -> None:
        log.warning("Emergency stop")
        self.engine.release_inputs()
        self.stop("emergency stop")

    def toggle_pause(self) -> None:
        if not self.running:
            return
        if self.paused:
            self.paused = False
            if self._break_until:
                self._break_until = None
                self._schedule_break()
            self.stats.resume_clock()
            self._last_activity = time.time()
            self.engine.resume()
            log.info("Resumed")
        else:
            self.paused = True
            self.engine.pause()
            self.engine.release_inputs()
            self.stats.pause_clock()
            self._set_state(MacroState.PAUSED)
            log.info("Paused")
        self.paused_changed.emit(self.paused)

    def reset_stats(self) -> None:
        name, profile = self.get_profile()
        self.stats = SessionStats(profile=name, rod=profile.get("rod", {}).get("name", ""))
        if self.running and not self.paused:
            self.stats.resume_clock()
        self._dry_from, self._dry_told = 0.0, False
        self.stats_changed.emit()
        self.tick.emit(0.0)

    # ------------------------------------------------------------- signals
    def _set_state(self, state: MacroState) -> None:
        self.state = state
        self.state_changed.emit(state)

    def _on_state(self, state: MacroState) -> None:
        if self.running and not self.paused:
            self._set_state(state)
            if self._stop_after_fish is not None and state not in FISH_ON:
                reason, goal = self._stop_after_fish
                self.stop(reason, goal=goal)

    def _stop_when_free(self, reason: str, goal: bool = False) -> None:
        """Stops for a reason the session itself reached (calibration done, a catch goal). A catch
        is only counted once its name is read, a few seconds after its reel, and by then the next
        fish can be on the line: stopping right away dropped that fish halfway through its reel
        (it looked like the macro gave up). So with a fish on, it stops once that fish is done."""
        if self.state in FISH_ON:
            if self._stop_after_fish is None:
                log.info("%s: stopping once the fish on the line is reeled in", reason.capitalize())
            self._stop_after_fish = (reason, goal)
            return
        self.stop(reason, goal=goal)

    def _on_focus_lost(self) -> None:
        if self.running and not self.paused and self.profile.get("safety", {}).get("stop_on_focus_loss", True):
            log.warning("Roblox lost focus, pausing. Click back into Roblox and press Pause again to carry on.")
            self.toggle_pause()

    def _on_activity(self) -> None:
        self._last_activity = time.time()

    @property
    def preset_check(self) -> bool:
        """This calibration is only the short check of a rod started from a preset."""
        from fisch_macro.core import presets
        return (self.tuner is not None and not getattr(self, "_full_calibration", False)
                and presets.needs_check(self.tuner.state))

    def _calibration_target(self) -> int:
        learning = self.profile.get("learning", {})
        if self.preset_check:
            return max(1, int(learning.get("preset_check_streak", 3)))
        return max(1, int(learning.get("calibration_streak", 10)))

    def _on_calibration_progress(self, info: dict) -> None:
        if not self.calibrating:
            return
        self.calibration_info.update({k: v for k, v in info.items()})
        self.calibration_progress.emit(dict(self.calibration_info))

    def _on_terminus(self, news: dict) -> None:
        """News from a Terminus run. The engine has stopped reeling by itself when it says it is over."""
        if not (self.running and self.terminus):
            return
        self.terminus_news.emit(news)
        if news.get("over"):
            self.stop(news.get("text", "the Terminus run is over"), goal=news["over"] == "done")

    def _on_catch(self, rec: CatchRecord) -> None:
        self.stats.record(rec)
        self._last_activity = time.time()
        if rec.ok:
            self._dry_from, self._dry_told = self.stats.elapsed(), False
        self.stats_changed.emit()
        self.catch_recorded.emit(rec)
        if self.calibrating:
            self.calibration_info.update({"phase": "macro", "streak": self.stats.streak,
                                          "best": self.stats.best_streak, "reels": len(self.stats.records)})
            self.calibration_progress.emit(dict(self.calibration_info))
            if self.stats.streak >= self._calibration_target():
                self._stop_when_free("calibration finished")
                return
        safety = self.profile.get("safety", {})
        limit = safety.get("stop_after_catches", 0)
        if limit and self.stats.caught >= limit:
            self._stop_when_free(f"reached {limit} catches", goal=True)
            return
        goal = goal_fish(self.profile.get("goals", {}), rec)
        if goal:
            self._stop_when_free(goal, goal=True)
            return
        max_fail = safety.get("max_failed_in_row", 0)
        if max_fail and self.calibrating:
            max_fail = max(max_fail, 10)       # a rod still being learned misses more at first
        if max_fail and self.stats.failed_in_row >= max_fail:
            self.stop(f"{max_fail} failed catches in a row")

    def _on_tick(self) -> None:
        now = time.time()
        self.tick.emit(self.stats.elapsed(now))
        if self.watch is not None:
            problem = self.watch.poll()
            if problem:
                log.warning("%s, so the macro stopped", problem)
                self.stop(problem, trouble=True)
                return
        if self.paused:
            return
        safety = self.profile.get("safety", {})
        if self._break_until:
            if now >= self._break_until:
                self._break_until = None
                self.stats.resume_clock(now)
                self._last_activity = now
                self._schedule_break()
                log.info("Break over, fishing again")
                self.engine.resume()
            return
        minutes = safety.get("stop_after_minutes", 0)
        if minutes and self.stats.elapsed(now) >= minutes * 60:
            self.stop(f"reached {minutes} minutes", goal=True)
            return
        idle = safety.get("idle_timeout_s", 120)
        if now - self._last_activity >= idle:
            self.stop(f"nothing detected for {idle} s")
            return
        self._check_dry_spell(now)
        if self._next_break_at and now >= self._next_break_at:
            lo, hi = sorted((safety.get("break_length_min", 30), safety.get("break_length_max", 120)))
            length = random.uniform(lo, hi)
            self._break_until = now + length
            self.engine.pause()
            self.engine.release_inputs()
            self.stats.pause_clock(now)
            self._set_state(MacroState.BREAK)
            log.info("Taking a random break for %d s", length)

    def _check_dry_spell(self, now: float) -> None:
        """Says once that nothing has been caught for a while. Casting counts as activity, so the idle
        failsafe doesn't notice when the macro casts onto land for hours."""
        minutes = self.profile.get("safety", {}).get("no_catch_alert_min", 5)
        if not minutes or self._dry_told or self.terminus:      # a Terminus run's bosses aren't counted as catches
            return
        dry = self.stats.elapsed(now) - self._dry_from
        if dry >= minutes * 60:
            self._dry_told = True
            log.info("Nothing caught for %d minutes, still fishing", int(dry // 60))
            self.no_catch.emit(int(dry // 60))

    def _schedule_break(self) -> None:
        safety = self.profile.get("safety", {})
        if not safety.get("breaks_enabled"):
            self._next_break_at = None
            return
        lo, hi = sorted((safety.get("break_every_min", 20), safety.get("break_every_max", 40)))
        self._next_break_at = time.time() + random.uniform(lo, hi) * 60
