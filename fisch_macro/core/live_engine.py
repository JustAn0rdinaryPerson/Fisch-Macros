"""The real fishing engine: watches the screen and plays cast, shake and reel.

Runs on its own thread so the dashboard stays smooth. It talks to the rest of
the app only through the `FishingEngine` signals, which Qt delivers safely to
the main thread.

Safety rules, all enforced here:
- Input goes out only while the engine is running, not paused, and Roblox is
  the focused window (checked right before every click or key press).
- Every stop, pause, break and focus loss lets go of the mouse.
- Each step has a timeout so the engine never waits forever.
- Nothing is sent over the network and nothing is saved except optional
  debug screenshots in the app's own data folder.
"""
from __future__ import annotations

import logging
from dataclasses import replace
import random
import threading
import time
from datetime import datetime

from fisch_macro import __version__, paths
from fisch_macro.core import bosses, camera, catchinfo, interactions, invui, power, recorder, reellook, refill, relics, rods, trackview, vision, win32, worth
from fisch_macro.core import blackfairy, musicgame, nuke, reeldesign, skills, terminus
from fisch_macro.core.calibration import ReelLearner
from fisch_macro.core import castlook
from fisch_macro.core.castlook import CastLearner
from fisch_macro.core.capture import Grabber, region_is_window, watch_region
from fisch_macro.core.engine import FishingEngine
from fisch_macro.core.minigame import MinigameTracker
from fisch_macro.core.reeltrack import ReelTracker
from fisch_macro.core.reel import (NEAR_FULL, BarModel, BellController, ChargeController, FinishLine, GlitchFilter, ProgressTrail, Pwm,
                                    ReelController, RhythmController, SmartController, bell_rod, flip_point, rhythm_rod,
                                    RHYTHM_BEAT_S, rhythm_summary)
from fisch_macro.core.state import MacroState
from fisch_macro.core.stats import CatchRecord
from fisch_macro.core.tuning import ReelReport, ReelWatcher, RodTuner

log = logging.getLogger("fisch_macro")

# How long the reel minigame must be gone before the catch counts as over.
HOTBAR_BARE_FRAMES = 5       # a reel read this many frames in a row without the hotbar: the game hides it for reels
REEL_GONE_S = 0.6
SURE_REEL_GAP_S = 0.03     # a reel must show in two frames this far apart before reeling starts
# How long to wait before trying again after a pause or focus loss.
FOCUS_POLL_S = 0.25


MUSIC_LONGEST_S = 240.0    # a song on a boss fish goes on for minutes

NUKE_LOOK_S = 0.15         # how often to look for a nuke's dial while not reeling (its needle needs 1.2 s to fall)
NUKE_SURE_S = 0.3          # a dial that is partly covered has to show its needle moving within this long
NUKE_CLEAR = 60            # ... unless it is as clear as this
NUKE_DONE_S = 1.5          # from a balanced nuke's dial closing to turning the camera back
NUKE_BOOM_S = 5.0          # ... and from one that went off: it flies up first
NUKE_DOUBT_S = 1.0         # not looking again for this long after something that wasn't a dial

# The progress bar fills to the end on a catch; an escape drains it first.
CAUGHT_PROGRESS = 0.75


class MusicGame(vision.ReelReading):
    """Tranquility's four lanes on screen: a reel without a bar (core/musicgame.py)."""


def _pct(share: float | None) -> str:
    """A track share for the log."""
    return "?" if share is None else f"{share * 100:.0f}%"


def reel_outcome(progress: list[tuple[float, float]], end: float, window_s: float = 1.5) -> tuple[bool, float]:
    """(caught, peak progress) from the progress readings in the last moments of a reel."""
    recent = [p for at, p in progress if at >= end - window_s]
    peak = max(recent) if recent else 0.0
    return peak >= CAUGHT_PROGRESS, peak


NAV_SETTLE_S = 0.4          # Navigation shake: wait this long after the cast before turning navigation on
NAV_PRESS_MIN_S = 0.08      # Navigation shake: at most one Enter per this long
SHAKE_NEVER_SEEN_S = 4.0     # no button at all since shaking started: only then fall back to the keyboard
SHAKE_LOST_S = 1.5          # Click shake: no button seen this long, so also press Enter
PERFECT_MAX_WAIT_S = 4.0     # Perfect cast gives up and lets go after this long
PERFECT_CHECK_S = 0.5        # after letting go, watch this long for the bar to flash green (a Perfect cast)
READ_NAME_S = 9.0            # after a catch, watch this long (in the background) for the catch message

ROD_MISSES = 2               # casts in a row with no power bar / no bite before the rod's hotbar key is pressed
ROD_PRESSES = 3              # presses of the hotbar key without the rod coming back before giving up
REEQUIP_SETTLE_S = 0.8       # time for the rod to come out after its hotbar key
COOLDOWN_WAITS = (3, 5, 8, 12, 15, 20, 30)   # seconds before trying a relic the game didn't take again
COOLDOWN_MOST_S = 120.0      # no cooldown between relics is taken to be longer than this
REFILL_AGAIN_S = 120         # a refill that didn't work out is tried again after this long ...
REFILL_FAILS = 3             # ... until this many in a row got nothing done
POWER_UNREAD = 5             # low on power this many times without reading the word Power: say so
RISING_FILL = 0.9           # Perfect cast: a fill below this shows the bar belongs to this cast
CAST_TIMED_S = 2.6           # Perfect cast: let go on seeing the fill at the top if its speed isn't known by now
CAST_REEL_CHECK_S = 0.6      # Perfect cast with no power bar this long: check for a reel ...
CAST_REEL_EVERY_S = 0.25     # ... this often
BACKGROUND_MAX_AGE_S = 1.5   # older than this, the frame before the reel is not trusted as its background
REEL_RESUMES = 3             # times one reel may be lost for a moment and picked back up
CATCH_LOOK_S = 1.2           # after a reel, look this long for "You just caught a ..."
DEFAULT_FISH_COLOR = "#454958"   # the usual fish line (dark grey-blue)
BLIND_HOLD_S = 0.1           # the mouse may stay held this long after the reel was last seen, never pressed anew
NEW_REEL_FROM = 0.6          # progress read at least this full, then ...
NEW_REEL_TO = 0.15           # ... this low or less ...
NEW_REEL_FRAMES = 3          # ... in this many frames in a row: a new reel started, the last one is over
CLOSE_WAIT_S = 2.0          # after a catch, wait at most this long for the closing reel to slide away
DROP_BELIEVED_S = 1.0        # a near-empty progress mid-reel (bar off-center) is only believed after this long
BAR_MID_SHARE = 0.06         # a new reel's control bar starts this close to the track's middle (share of width)
LEARN_MIN_FRAMES = 25        # a reel read in fewer frames teaches the rod nothing (a reel sliding away)
SCAN_FRAMES = (12, 24, 36)   # reel frames on which the bar is scanned (colors and width) for this rod
BOSS_SHOTS = 3               # debug pictures saved per boss fight (one per attack, the first few)
BOSS_RESIZE_S = 0.3          # while a boss attack is on, the bar's read width is believed this long
DESIGN_BAR_S = 0.5            # this long after the rod's reel design last read the bar, another reader must agree on its
DESIGN_BAR_OFF = 0.25         # ... width to within this share, or only its fish is taken
FISH_AGREES = 12              # px: this near each other, two readers mean the same fish line
LOOKAHEAD_MAX_S = 0.12        # aiming further ahead than this sends the bar the wrong way when the fish turns


def _bar_mid_reel(r: vision.ReelReading) -> bool:
    """The control bar is read and away from the track's middle, where every new reel puts it."""
    if r.bar_left is None or r.bar_right is None or r.track.width <= 0:
        return False
    mid = (r.bar_left + r.bar_right) / 2
    return abs(mid - (r.track.left + r.track.right) / 2) > BAR_MID_SHARE * r.track.width


def _set_smart(ctl: SmartController, params: dict, track_px: float | None) -> None:
    """The profile's reel settings in the smart controller's terms: sensitivity sets how close to
    the fastest safe speed it goes, prediction how far ahead it aims, dead zone how far off center
    still counts as centered. The controller makes up for the screen's delay by itself, so prediction
    adds only a little: a fish that turns is then not followed the wrong way."""
    ctl.gain = max(0.4, min(0.85, 1.6 * params["sensitivity"]))
    ctl.lookahead = max(0.0, min(LOOKAHEAD_MAX_S, 0.2 * params["prediction"]))
    if track_px:
        ctl._track_px = track_px
    ctl.dead_zone = params["dead_zone_px"] / max(100.0, getattr(ctl, "_track_px", 778.0))


def _agreeing_scan(scans: list[tuple[list[str], float]]) -> tuple[list[str], float] | None:
    """A bar scan two of three looks agree on (same main color, same width), else None."""
    good = [s for s in scans if s[0] and s[1] > 0]
    for i, (cols, frac) in enumerate(good):
        for cols2, frac2 in good[i + 1:]:
            a, b = vision.hex_to_bgr(cols[0]), vision.hex_to_bgr(cols2[0])
            if max(abs(x - y) for x, y in zip(a, b)) <= 30 and abs(frac - frac2) <= 0.04:
                return cols, (frac + frac2) / 2
    return None


class _Stopped(Exception):
    """The session was stopped."""


class _InstantCatch(Exception):
    """The catch message showed up before any reel: the fish was caught straight away."""


class _Interrupted(Exception):
    """Paused, on a break or Roblox lost focus: start the cycle over afterwards."""


class _Nuke(_Interrupted):
    """A nuke came up with the fish: its dial is on screen."""

    def __init__(self, dial: nuke.Dial):
        super().__init__("nuke")
        self.dial = dial


def _no_pointer(img, scale: float, whole: bool = False):
    """The frame without the mouse pointer where a reel can be: the middle of the width, and of a whole
    window (not a cut-out around the reel) only the lower part. Elsewhere it does no harm."""
    h, w = img.shape[:2]
    y0 = int(h * 0.65) if whole else 0
    half = int(520 * scale)
    x0, x1 = max(0, w // 2 - half), min(w, w // 2 + half)
    part = img[y0:, x0:x1]
    clean = vision.without_pointer(part)
    if clean is part:
        return img
    out = img.copy()
    out[y0:, x0:x1] = clean
    return out


class LiveEngine(FishingEngine):
    demo = False

    def __init__(self, parent=None):
        super().__init__(parent)
        self.profile: dict = {}
        self.view_on = False                    # the Reel tracking window is open: send it reel frames
        self._view_gate = trackview.Throttle()
        self._thread: threading.Thread | None = None
        self._stop = threading.Event()
        self._paused = threading.Event()
        self._running = threading.Event()
        self.input = win32.Input(self._may_send)
        self.rec = recorder.Recorder()          # records casts and reels (Save debug screenshots)
        self._last_frame = None
        self._bad_reel_region_said = False
        self._design_width: float | None = None  # width of the bar last read by the rod's design
        self._design_at = 0.0                   # ... and when that was
        self._placed = False                    # the watched region is the whole Roblox window
        self._hotbar_hides = False              # a reel was seen without the hotbar: the game hides it for reels
        self._misplaced_said = 0.0
        # The frame before the latest one, with where and when it was grabbed: the screen just
        # before a reel showed, used to tell the reel's bar from a bright, busy scene behind it.
        self._prev_full: tuple[object, list[int], float] | None = None
        self._cur_full: tuple[object, list[int], float] | None = None
        self._focus_reported = False
        self.tuner: RodTuner | None = None     # learned values for this profile and rod (set before start)
        self._reader: catchinfo.Reader | None = None
        # A catch waiting for its name: (CatchRecord, CatchNamer). It is sent once the name is read or the
        # namer gives up, and always before the next catch, so catches stay in order.
        self._pending: tuple[CatchRecord, catchinfo.CatchNamer] | None = None
        self._pending_report: ReelReport | None = None
        self._pending_boss: tuple[bosses.BossReel, bosses.WarningSpotter | None] | None = None
        self._settle_lock = threading.RLock()
        self._last_catch_key = ""
        self._where: tuple[list[int], float] | None = None
        self.tracker = MinigameTracker()
        self._ended_at = 0.0
        self.calibration: dict | None = None    # {"watch": bool}: a calibration run (set before start)
        self.learner: ReelLearner | None = None
        self._cast_reel: vision.ReelReading | None = None   # a reel that came up while casting
        self._msg_reader: catchinfo.Reader | None = None      # reads a catch message that might be the last one
        self.cast_learner: CastLearner | None = None
        self._rod_misses = 0                    # casts in a row that looked like no rod was in hand
        self._equip_presses = 0                 # hotbar key presses since the rod last worked
        self._equip_said = False
        self._camera_due = False                # put the camera in its usual spot before the next cast
        self._grabber: Grabber | None = None    # the fishing thread's own, only while it runs
        self._state = MacroState.IDLE
        self._nuke_next = 0.0                   # not looking for a nuke's dial before this (time.monotonic)
        self._nuke_blind = False                # not now: its dial can't be up, or it is being balanced
        self._nuke_after = 0.0                  # a nuke was up: put camera and rod back after this time (0: no)
        self._compass = None                    # how the compass looks from your fishing spot
        self._compass_new = None                # ... seen once, not sure yet
        self._power: power.Watcher | None = None   # reads a Sovereign-enchanted rod's power bar
        self._inv: invui.Inventory | None = None
        self._power_catches: int | None = None  # fish caught since the last power reading (None: no reading yet)
        self._relics_used = 0                   # this session
        self._refill_off = ""                   # why refilling is off for the rest of the session
        self._power_unread = 0                  # times in a row the writing on a low power bar couldn't be read
        self._refill_fails = 0                  # refills in a row that got nothing done
        self._refill_again = 0.0                # not before this time (time.monotonic)
        self._enchant_at = 0.0                  # when the last relic was taken
        self._enchant_gap = 0.0                 # the game's cooldown between relics, once seen
        self._terminus_run: terminus.Run | None = None   # only while a Terminus run is on
        self._refilling = False                 # part way: the inventory may be open and the rod put away

    # ------------------------------------------------------------ controls
    def start(self) -> None:
        if not win32.IS_WINDOWS:
            log.warning("Real fishing only works on Windows. Switch to Demo in Settings to try the app.")
        self._stop.clear()
        self._paused.clear()
        self._running.set()
        self._rod_misses = self._equip_presses = 0
        self._equip_said = False
        self._camera_due = True
        self._nuke_next = self._nuke_after = 0.0
        self._nuke_blind = False
        self._compass = self._compass_new = None
        self._power = self._inv = self._power_catches = None
        self._relics_used, self._refill_off, self._refilling = 0, "", False
        self._power_unread = self._refill_fails = 0
        self._refill_again = self._enchant_at = self._enchant_gap = 0.0
        self._thread = threading.Thread(target=self._run, name="fishing", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._running.clear()
        self._stop.set()
        self.input.release_all()
        t = self._thread
        if t and t.is_alive() and t is not threading.current_thread():
            t.join(timeout=2)
        self._thread = None
        self._settle(force=True)      # the last catch counts even if its name wasn't read yet

    def pause(self) -> None:
        self._paused.set()
        self.input.release_all()
        self._settle(force=True)

    def resume(self) -> None:
        self._paused.clear()
        self._focus_reported = False
        self._camera_due = True                 # you may have moved the camera while paused

    def release_inputs(self) -> None:
        self.input.release_all()

    # ------------------------------------------------------------ helpers
    def _may_send(self) -> bool:
        return (self._running.is_set() and not self._stop.is_set() and not self._paused.is_set()
                and win32.foreground_roblox() is not None)

    def _p(self, group: str, key: str, default=None):
        return self.profile.get(group, {}).get(key, default)

    def _get(self, path: str):
        group, key = path.split(".", 1)
        return self._p(group, key)

    def _jitter(self, ms: float) -> float:
        j = self._p("casting", "jitter_ms", 0) or 0
        return max(0.0, ms + random.uniform(-j, j))

    def _check(self) -> None:
        if self._pending is not None and self._pending[1].done:
            self._settle()
        if self._stop.is_set():
            raise _Stopped
        if self._paused.is_set():
            raise _Interrupted
        if win32.foreground_roblox() is None:
            self.input.release_all()
            if not self._focus_reported:
                self._focus_reported = True
                log.warning("Roblox is not the focused window, so no input is sent.")
                # A Terminus run is started from the app, so Roblox isn't focused yet, and the next boss doesn't
                # wait for anyone to press Pause again: it carries on by itself once Roblox is.
                if self._terminus_run is None:
                    self.focus_lost.emit()
            raise _Interrupted
        self._focus_reported = False
        self._watch_for_nuke()

    def _sleep(self, seconds: float) -> None:
        end = time.monotonic() + max(0.0, seconds)
        while True:
            self._check()
            left = end - time.monotonic()
            if left <= 0:
                return
            time.sleep(min(left, 0.02))

    def _go(self, state: MacroState) -> None:
        self._state = state
        self.state_changed.emit(state)

    # ------------------------------------------------------------ main loop
    def _run(self) -> None:
        grabber = None
        try:
            grabber = self._grabber = Grabber()
            self.rec.on = bool(self._p("detection", "debug_screenshots", False))
            region, scale = watch_region(self._get)
            log.info("Watching the screen at x %d, y %d, %d x %d (sizes scaled x%.2f)", *region, scale)
            self._start_learner()
            if self.terminus:
                self._terminus(grabber)
                return
            if self.calibration and self.calibration.get("watch"):
                self._watch_reels(grabber)
            first = True
            while not self._stop.is_set():
                try:
                    if self._paused.is_set():
                        time.sleep(0.1)
                        continue
                    self._cycle(grabber, first)
                    first = False
                except _Interrupted:
                    self.input.release_all()
                    self.rec.stop()
                    self._camera_due = True     # you may have moved the camera while away
                    time.sleep(FOCUS_POLL_S)
        except _Stopped:
            pass
        except Exception:  # never leave the mouse held because of a bug
            log.exception("The fishing loop hit an error and stopped")
        finally:
            self.input.release_all()
            self.rec.stop()
            self._grabber = None
            if grabber:
                grabber.close()

    # ------------------------------------------------------------ the Terminus challenge
    def _terminus(self, grabber: Grabber) -> None:
        """25 boss fish in a row (core/terminus.py): waits for each boss's reel and plays it. The only thing it
        ever sends is the left button, and only while a reel is on screen."""
        run = self._terminus_run = terminus.Run()
        self._nuke_blind = True                 # its keys would do something else in there
        self._hotbar_hides = True               # a reel is only taken as one while the hotbar is away
        self.rec.uncast = True                  # and every reel comes without a cast
        self._terminus_say(run)
        log.info("Terminus run: waiting for the first boss")
        bar_since = None                        # the hotbar is on screen since then
        top, sliding = None, 0.0                # where the reel's track was in the last frame, and since when it is up
        ended = time.monotonic()
        try:
            while True:
                try:
                    if self._paused.is_set():
                        time.sleep(0.1)
                        if self._stop.is_set():
                            return
                        ended, bar_since = time.monotonic(), None
                        continue
                    self._check()
                    if self._state is not MacroState.WAITING:
                        self._go(MacroState.WAITING)
                    tol, _shake, fish_color = self._colors()
                    img, region, scale = self._frame(grabber)
                    now = time.monotonic()
                    if run.note_counter(terminus.read_counter(img, scale)):
                        self._terminus_say(run)
                    if run.restarted:
                        self._terminus_over(run, "lost", img)
                        return
                    reel = self._sure_reel(grabber, self._find_reel(img, fish_color, tol, scale, region), fish_color, tol)
                    top, was = None if reel is None else reel.track.top, top
                    sliding = now if was is None else sliding
                    if reel is not None and (was is None or abs(top - was) > 2 * scale) and now - sliding < terminus.SLIDE_S:
                        time.sleep(1 / 60)
                        continue                # still sliding in: played from here it would be lost again
                    if reel is not None:
                        run.reel_begins(time.monotonic())
                        self._terminus_say(run)
                        self._reel(grabber, 0.0, reel, region, scale)
                        ended, bar_since = time.monotonic(), None
                        if run.restarted:
                            self._terminus_over(run, "lost", self._last_frame)
                            return
                        continue
                    if run.reels:
                        result = terminus.challenge_result(img, scale)
                        if result:
                            self._terminus_over(run, result, img)
                            return
                        there = vision.hotbar_shown(img, (0, 0), (region[2], region[3]), scale)
                        bar_since = (bar_since or now) if there else None
                        if (bar_since is not None and now - bar_since >= terminus.HOTBAR_END_S) \
                                or now - ended >= terminus.NEXT_BOSS_S:
                            won = run.boss == terminus.COUNT and run.caught_last
                            self._terminus_over(run, "done" if won else "lost", img)
                            return
                    time.sleep(1 / 30)
                except _Interrupted:
                    self.input.release_all()
                    self.rec.stop()
                    time.sleep(FOCUS_POLL_S)
                    ended, bar_since = time.monotonic(), None
        finally:
            self._terminus_run = None
            self.rec.uncast = False

    def _terminus_say(self, run: terminus.Run, **more) -> None:
        self.activity.emit()
        expect = terminus.PROFILES[run.boss].expect if run.boss else ""
        self.terminus_news.emit({"boss": run.boss, "name": run.name, "sure": run.sure, "reels": run.reels,
                                 "expect": expect, **more})

    def _terminus_over(self, run: terminus.Run, how: str, img) -> None:
        """The challenge is over. The session stops when the app hears of it."""
        self.input.release_all()
        if run.restarted:
            run.boss = run.lost_at
        at = f"boss {run.boss}, {run.name}" if run.boss else "a boss whose number was not read"
        beaten = terminus.COUNT if how == "done" else max(0, (run.boss or 1) - 1)
        text = "Terminus challenge complete" if how == "done" else f"Terminus run lost at {at}"
        terminus.Book(paths.terminus_file()).add(beaten, how, run.boss)
        if how != "done" and img is not None:
            self._save_debug("terminus lost", img)
        log.info("%s", text)
        self._terminus_say(run, over=how, text=text)

    def _terminus_counter(self, grabber: Grabber, run: terminus.Run, region: list[int], scale: float) -> None:
        """Reads the boss counter while a reel is on (or closing)."""
        h = min(region[3], int(230 * scale))
        if run.note_counter(terminus.read_counter(grabber.grab([region[0], region[1], region[2], h]), scale)):
            log.info("Terminus: boss %d of %d, %s", run.boss, terminus.COUNT, run.name)
            self._terminus_say(run)

    def _terminus_reeled(self, run: terminus.Run, caught: bool, reel_s: float, seen: float | None = None) -> None:
        """One boss's reel is over. Bosses aren't counted as catches: only the run counts."""
        run.reel_ends(time.monotonic() if seen is None else seen, caught)
        self.rec.end_reel(caught, "" if caught else "terminus boss")
        if not caught:
            self._save_debug("terminus reel over")
        log.info("Terminus: the reel of %s is over after %.1f s%s%s", terminus.boss_name(run.reel_boss) or "a boss", reel_s,
                 "" if caught else " (its progress was not read as full)",
                 "".join(f", {k} in {n} frames" for k, n in run.seen_how.items())
                 + (f", {run.hits} attacks took progress" if run.hits else "")
                 + (f", bar kept off {run.dodged} attacks" if run.dodged else "")
                 + (f", clicked again {run.grip.clicks} times for a thrown bar" if run.grip.clicks else "")
                 + "".join(f", {n} {k} marks" for k, n in run.marked.items()))
        self._ended_at = time.monotonic()
        self._terminus_say(run)

    # ------------------------------------------------------------ reel look
    def _start_learner(self) -> None:
        tol, _shake, fish_color = self._colors()
        bar = rods.combine_profile(self.profile.get("rod", {})).bar
        self.learner = ReelLearner(self.tuner, self._style(), fish_color, tol,
                                   on_change=lambda info: self.calibration_progress.emit(info), expected_width=bar,
                                   designs=self._designs())
        look = self.learner.look
        if look is not None and self._style() == "castbound" and look.bar.colors \
                and vision.castbound_track_color(look.bar.colors[0]):
            # Learned on the track's own purple-grey instead of the bar (before the Dec 19 fix).
            log.warning("This rod's learned reel look took Castbound's track for the bar, so it is "
                        "dropped. Run Calibrate again to learn the bar's real colors.")
            self.learner.look = look = None
            if self.tuner is not None:
                self.tuner.drop_look()
        if look is not None and look.took_track_for_bar(self._designs()):
            log.warning("This rod's learned reel look has the track's color as one of your bar's, so it is learned "
                        "again from the saved reference shots.")
            self.learner.look = look = None
            if self.tuner is not None:
                self.tuner.drop_look()
        if look is not None:
            look.expected = bar    # the rod's enchants may have changed since it was learned
            log.info("Using this rod's learned reel look: %s", look.summary())
        elif self.tuner is not None:
            from fisch_macro.core import shots
            folder = shots.rod_folder(self.tuner.profile_name, self.tuner.state.key)
            if self.learner.learn_from_refs(folder, self.tuner.profile_name, self.tuner.state.key):
                log.info("Learning this rod's reel look again from its saved reference shots")
        self.cast_learner = CastLearner(self.tuner)
        if self.cast_learner.power is not None or self.cast_learner.shake is not None:
            log.info("Using this rod's learned %s", " and ".join(
                n for n, ok in (("power bar", self.cast_learner.power), ("shake button", self.cast_learner.shake)) if ok))
        self.calibration_progress.emit(dict(self.learner.info(), **self.cast_learner.info()))

    def _rod_ids(self) -> tuple[str, str]:
        if self.tuner is None:
            return "", ""
        return self.tuner.profile_name, self.tuner.state.key

    def _designs(self) -> tuple:
        """How this rod draws its reel, if the wiki shows it (core/reeldesign.py). Castbound, Nate's
        Blade and the double reels have readers of their own."""
        if self._dual() or self._style() == "castbound":
            return ()
        return reeldesign.for_rod(str(self._p("rod", "name", "") or ""),
                                  self.tuner.profile_name if self.tuner is not None else "")

    def _read_reel(self, img, scale: float, origin: tuple[int, int], known: vision.Track | None,
                   generic, last_fish: float | None = None, last_bar: float | None = None,
                   region: list[int] | None = None):
        """The reel by this rod's own design first, then its learned look; the general reader (generic(), a
        callable) when the look finds no bar. Returns (reading or None, read by the look).
        A reading whose track is not where a reel sits in `region` (the watched window) is
        dropped: that is the hotbar or some other strip, not the reel."""
        look = self.learner.look if self.learner else None
        if self._style() == "castbound":
            # Castbound's own reader knows the sword and the bar's frame; a learned look only
            # fills in when it finds nothing (a look learned before Dec 19 took the track for the bar).
            r = generic()
            if r is not None and r.bar_found and self._in_place(r, origin, region, scale):
                return r, False
        designs = self._designs()
        only_fish = None                 # the fish this rod's design is sure of while the bar is hidden
        if designs:
            r = reeldesign.read(img, designs, scale, origin, known, last_fish, last_bar,
                                self._design_width if last_bar is not None else None,
                                hint=rods.combine_profile(self.profile.get("rod", {})).bar * reeldesign.TRACK_W * scale)
            if r is not None and not (any(d.elsewhere for d in designs) or self._in_place(r, origin, region, scale)):
                r = None
            only_fish = r if r is not None and not r.bar_found else None
            if r is not None and r.bar_found:
                self._design_width, self._design_at = r.bar_width, time.monotonic()
                if self._style() == "requiem":
                    green = vision.requiem_progress(img, r.track, scale)
                    r = r if green is None else replace(r, progress=green)
                return r, False
        if look is not None and not self._dual():
            t = known if known is not None else look.track_at(scale, origin)
            r = look.read(img, t, scale, last_fish, last_bar)
            if r is not None and self._style() == "requiem":
                green = vision.requiem_progress(img, r.track, scale)
                r = r if green is None else replace(r, progress=green)
            if r is not None and r.bar_found and self._in_place(r, origin, region, scale):
                return r, True
        r = generic()
        if only_fish is not None and (r is None or r.fish_x is None
                                      or abs(r.fish_x - only_fish.fish_x) > FISH_AGREES * scale):
            return only_fish, False      # the usual reader took something else for the fish
        if r is not None and r.bar_found and designs and last_bar is not None and self._design_width \
                and time.monotonic() - self._design_at < DESIGN_BAR_S \
                and abs(r.bar_width - self._design_width) > DESIGN_BAR_OFF * self._design_width:
            # Something hides the bar this rod's design read a moment ago, and what the usual reader
            # took for it is another size: keep the fish, and carry the bar on from where it was.
            r = replace(r, bar_left=None, bar_right=None)
        return (r if self._in_place(r, origin, region, scale) else None), False

    def _reel_over(self, img, origin: tuple[int, int], region: list[int], scale: float) -> bool:
        """The hotbar is back, so the fish is caught or lost, whatever the reel still on screen shows. The game
        takes a click as a cast from then on. Only trusted once a reel was seen without the hotbar."""
        return self._hotbar_hides and vision.hotbar_shown(img, origin, (region[2], region[3]), scale)

    def _in_place(self, r, origin: tuple[int, int], region: list[int] | None, scale: float) -> bool:
        if r is None or region is None or self._dual():
            return True
        if vision.reel_in_place(r.track, origin, (region[2], region[3]), scale, self._placed):
            return True
        now = time.monotonic()
        if now - self._misplaced_said > 5:
            self._misplaced_said = now
            log.debug("Ignored a reel reading out of place (track x %d-%d y %d-%d): not the reel",
                      r.track.left + origin[0], r.track.right + origin[0],
                      r.track.top + origin[1], r.track.bottom + origin[1])
        return False

    def _watch_reels(self, grabber: Grabber) -> None:
        """Calibration, first step: you reel a few fish yourself while the macro only watches and
        learns this rod's reel. Nothing is clicked or typed. Then the macro takes over."""
        need = int(self.calibration.get("watch_reels", 3))
        tol, _shake, fish_color = self._colors()
        watched = 0
        self._go(MacroState.WAITING)
        log.info("Calibration: reel %d fish yourself. The macro only watches (no clicks) and learns the reel.", need)
        self.calibration_progress.emit({"phase": "watch", "watched": 0, "need": need})
        active_since = last_seen = None
        while watched < need:
            self._check_watch()
            img, region, scale = self._frame(grabber)
            now = time.monotonic()
            img = _no_pointer(img, scale, whole=True)
            r, _by_look = self._read_reel(img, scale, (0, 0), None,
                                          lambda: vision.find_reel(img, fish_color, tol, scale, style=self._style()),
                                          region=region)
            pressed = win32.left_button_down()
            if r is not None or (pressed and active_since is not None):
                if active_since is None:
                    active_since = now
                    self.learner.start_reel()
                last_seen = now
                self.learner.record(img, (0, 0), r.track if r is not None else None, scale)
                self.learner.learn_now(scale, region[3], *self._rod_ids())
                self.activity.emit()
            elif active_since is not None and now - last_seen > 1.2:
                long_enough = last_seen - active_since >= 2.0
                active_since = None
                if long_enough and self.learner.end_reel(scale, region[3], *self._rod_ids(), force=True, wait=True):
                    watched += 1
                    log.info("Calibration: recorded reel %d of %d", watched, need)
                    info = self.learner.info()
                    info.update({"phase": "watch", "watched": watched, "need": need})
                    self.calibration_progress.emit(info)
            time.sleep(1 / 30)
        self.calibration_progress.emit({"phase": "handover", "watched": watched, "need": need})
        log.info("Calibration: let go of the mouse. The macro takes over in 5 seconds and fishes until it "
                 "catches %d in a row.", int(self.calibration.get("goal", 10)))
        end = time.monotonic() + 5
        while time.monotonic() < end:
            self._check_watch()
            time.sleep(0.05)
        self.calibration_progress.emit({"phase": "macro"})

    def _check_watch(self) -> None:
        """Like _check, for watching only: stop and pause count, Roblox need not be focused."""
        if self._stop.is_set():
            raise _Stopped
        while self._paused.is_set():
            if self._stop.is_set():
                raise _Stopped
            time.sleep(0.1)

    def _frame(self, grabber: Grabber):
        region, scale = watch_region(self._get)
        self._placed = region_is_window(self._get)
        img = grabber.grab(region)
        self._last_frame = img
        self._where = (list(region), scale)
        self._prev_full, self._cur_full = self._cur_full, (img, list(region), time.monotonic())
        return img, region, scale

    def _background(self, region: list[int], roi: list[int], scale: float):
        """The roi's part of the frame grabbed just before the reel was found, if it is recent and
        of the same spot (so the scene behind the reel has not had time to change)."""
        prev = self._prev_full
        if prev is None:
            return None
        img, where, at = prev
        if where != list(region) or time.monotonic() - at > BACKGROUND_MAX_AGE_S:
            return None
        y0, x0 = roi[1] - region[1], roi[0] - region[0]
        crop = img[y0:y0 + roi[3], x0:x0 + roi[2]]
        if crop.shape[:2] != (roi[3], roi[2]):
            return None
        _tol, shake_color, _fish = self._colors()
        if vision.find_shake_buttons(crop, shake_color, _tol, scale):
            return None     # a shake button over that spot would read as part of the bar later
        return crop

    def _known(self, region: list[int]) -> vision.Track | None:
        """The Reel bar area set by the user, as a track inside the watched region."""
        rr = list(self._p("detection", "reel_region", [0, 0, 0, 0]) or [0, 0, 0, 0])
        if not any(rr):
            return None
        x, y = rr[0] - region[0], rr[1] - region[1]
        _, scale = watch_region(self._get)
        # A Reel bar area drawn somewhere a reel never is (too tall, or up in the top half of the
        # screen) made the macro "find" reels in the scene there. Ignore it and say so once.
        if rr[3] > 2 * vision.TRACK_MAX_H * scale or y + rr[3] / 2 < 0.6 * region[3]:
            if not self._bad_reel_region_said:
                self._bad_reel_region_said = True
                log.warning("The Reel bar area set for this profile (%s) is not where a reel shows, so it is "
                            "ignored. Clear it, or draw it again over the reel with Freeze screen (F10).", rr)
            return None
        return vision.Track(y, y + rr[3], x, x + rr[2])

    def _view(self, img, readings: list, held: list, ended: bool = False, guesses: list | None = None) -> None:
        """Sends a reel frame to the Reel tracking window and the live overlay, if either is open
        (a few dozen a second), and to the recording of this reel."""
        if not ended:
            self.rec.reel_frame(img, readings, held, guesses, getattr(self.input, "changed_at", 0.0), self._rec_info)
        if not self.view_on or not (ended or self._view_gate.ready()):
            return
        small, rs = trackview.shrink(img, readings) if img is not None else (None, list(readings))
        gs = list(guesses or [])
        if img is not None and gs:
            gs = trackview.scale_readings(gs, trackview.shrink_factor(img))
        region = None
        if img is not None:
            r, _scale = watch_region(self._get)
            region = (r[0], r[1], img.shape[1], img.shape[0])
        self.reel_sample.emit(trackview.ReelSample(time.monotonic(), small, rs, list(held), ended, region, gs))

    def _rec_info(self) -> dict:
        """What a recording says about the rod and the settings it was made with."""
        rod = self.profile.get("rod", {})
        return {"rod": str(rod.get("name", "") or ""), "enchants": rods.enchant_names(rod),
                "bar_share": round(rods.combine_profile(rod).bar, 3) if rod.get("name") else None,
                "version": __version__, "capture_rate": self._p("detection", "fps", 60),
                "controller": self._p("reel", "controller", "smart")}

    def _style(self) -> str:
        """Rods whose reel looks nothing like the usual one get their own reader."""
        name = str(self._p("rod", "name", "") or "").lower()
        if "castbound" in name:
            return "castbound"
        if rhythm_rod(name):
            return "requiem"                             # the usual reel, but its progress bar is dim green
        return "solid" if "serenade" in name else ""     # Astraeus Serenade: a solid, framed track

    def _dual(self) -> bool:
        """Bellona's Waraxe plays two reels at once (left and right mouse button)."""
        name = str(self._p("rod", "name", "") or "").lower()
        return "bellona" in name or "waraxe" in name

    def _find_reel(self, img, fish_color: str, tol: int, scale: float, region: list[int]):
        """A reel on screen (for Bellona's Waraxe, either of its two reels), or None."""
        if self._music_open(img, scale):
            h, w = img.shape[:2]
            y = int(musicgame.RING_Y * scale)
            return MusicGame(vision.Track(y - 20, y + 20, int(w / 2 - 340 * scale), int(w / 2 + 340 * scale)), None, None, None)
        if self._reel_over(img, (0, 0), region, scale):
            return None                 # the last reel closing, or something in the scene: not one to play
        img = _no_pointer(img, scale, whole=True)
        if self._dual():
            left, right = vision.find_dual_reels(img, fish_color, tol, scale)
            return left or right
        r, _by_look = self._read_reel(img, scale, (0, 0), None, lambda: vision.find_reel(
            img, fish_color, tol, scale, self._known(region), style=self._style()), region=region)
        return r

    def _music_open(self, img, scale: float) -> bool:
        """Tranquility's four lanes are on screen. Looked for with every rod: the picked one is often left
        on another, and nothing else has four rings in those colors in those places."""
        if not self._p("skills", "play", True) or img.shape[0] < 1000 * scale:
            return False                        # (a watched area drawn by hand doesn't show all of it)
        return musicgame.is_open(musicgame.cut(img, scale))

    def _sure_reel(self, grabber: Grabber, reel, fish_color: str, tol: int):
        """A reel read in one frame is only taken as the reel once the next frame shows it too, in
        the same place: a one-frame look-alike (a plank, a flash, writing) must not start reeling
        when the macro should be casting or waiting. Returns the newer reading, or None."""
        if reel is None:
            return None
        self._sleep(SURE_REEL_GAP_S)
        img, region, scale = self._frame(grabber)
        again = self._find_reel(img, fish_color, tol, scale, region)
        # The track slides up a little as it appears, so allow some movement up and down.
        if again is not None and abs(again.track.left - reel.track.left) <= 12 * scale \
                and abs(again.track.top - reel.track.top) <= 40 * scale:
            return again
        if again is None and vision.find_catch_message(img, scale) and not self._message_owed():
            # It was a reel: it ended in a blink and the fish is already caught.
            return reel
        log.debug("A reel showed for one frame only (track x %d-%d y %d-%d): not taken as a reel",
                  reel.track.left, reel.track.right, reel.track.top, reel.track.bottom)
        return None

    def _find_shake(self, img, color: str, tol: int, scale: float) -> list[vision.Box]:
        """Shake buttons: the general finder first, then this rod's learned button look."""
        buttons = vision.find_shake_buttons(img, color, tol, scale)
        if not buttons and self.cast_learner is not None:
            buttons = self.cast_learner.find_shake(img, scale)
        return buttons

    def _colors(self) -> tuple[int, str, tuple[str, ...]]:
        """Color tolerance, shake button color, and the fish line colors to try in turn."""
        d = self.profile.get("detection", {})
        return (d.get("color_tolerance", 25), d.get("shake_button_color", "#3E445A"), self._fish_colors())

    def _fish_colors(self) -> tuple[str, ...]:
        """The profile's fish line color first, then the ones this rod's calibration measured, then
        the usual one. Gabriel's Exalted One profile had a purple fish color (#7147A7) while the rod's
        fish line is grey-blue: every reel where the fish left the bar (the bar turns red then, which
        the learned look had never seen) lost the reel, let go, and the fish escaped."""
        colors = [str(self.profile.get("detection", {}).get("fish_line_color") or DEFAULT_FISH_COLOR)]
        look = self.learner.look if self.learner is not None else None
        if look is not None:
            colors += list(look.fish.colors[:2])
        if self.tuner is not None:
            measured = self.tuner.state.colors.get("detection.fish_line_color")
            if measured:
                colors.append(str(measured))
        colors.append(DEFAULT_FISH_COLOR)
        return tuple(c for c in dict.fromkeys(colors) if vision.is_hex(c))

    def _cycle(self, grabber: Grabber, first: bool) -> None:
        try:
            self._cycle_once(grabber, first)
        except _InstantCatch:
            log.info("Instant catch: the fish was caught without a reel")
            self._ended_at = time.monotonic()
            self._finish(True, "", 0.0, 0.0)
        except _Nuke as e:
            self.input.release_all()
            self.rec.stop()
            self._balance_nuke(grabber, e.dial)

    def _watch(self, img, scale: float) -> None:
        """While waiting or shaking: a fresh catch message means an instant catch."""
        if self._message_owed():
            # The last fish's catch message hasn't shown yet (the game shows it late since its catch
            # reveal came in): when it does, it is not a new catch.
            self.tracker.hold()
            return
        if self.tracker.instant_catch(img, scale):
            if self._last_message_again(img, scale):
                # The last fish's message, still up (it can stay 10 s and more) and seen again after
                # something hid it for a moment: not a new catch. Gabriel's Exalted One run took it
                # for an instant catch 11 times, then cast with the fish still on the line.
                log.debug("The last catch's message is still on screen: not a new catch")
                self.tracker.forget_last()
                return
            raise _InstantCatch

    def _still_biting(self, grabber: Grabber, img, shake_color: str, tol: int, scale: float) -> bool:
        """A shake button on screen in two frames in a row, in the same place: the bite is still on."""
        buttons = self._find_shake(img, shake_color, tol, scale)
        if not buttons:
            return False
        self._sleep(SURE_REEL_GAP_S)
        img2, _region, scale = self._frame(grabber)
        again = self._find_shake(img2, shake_color, tol, scale)
        c = buttons[0].center
        return any(abs(b.center[0] - c[0]) <= 25 * scale and abs(b.center[1] - c[1]) <= 25 * scale for b in again)

    def _last_message_again(self, img, scale: float) -> bool:
        """True when the catch message on screen reads as the last catch's (same fish, same weight)."""
        key = self._last_catch_key
        if not key or self._where is None or not self._p("learning", "read_fish_names", True):
            return False
        if self._msg_reader is None:
            self._msg_reader = catchinfo.Reader()
        if not self._msg_reader.available:
            return False
        region, _scale = self._where
        x, y, w, h = catchinfo.message_region(region, scale)
        x, y = max(0, x - region[0]), max(0, y - region[1])
        part = img[y:y + h, x:x + w]
        if part.size == 0:
            return False
        try:
            for how, pic in (("plain", catchinfo.text_line(part, scale)), ("outline", part)):
                info = catchinfo.parse(self._msg_reader.read(pic, how=how))
                if info is not None:
                    return catchinfo.clean(info).key == key
        except Exception:  # noqa: BLE001 - reading must never stop fishing
            log.debug("Could not read the catch message to compare it with the last one", exc_info=True)
        return False

    def _cycle_once(self, grabber: Grabber, first: bool) -> None:
        tol, shake_color, fish_color = self._colors()
        if self._refilling:                     # a pause or a lost focus came in the middle of a refill
            self._rod_back(grabber)

        # If a reel is already on screen (for example after a resume), pick it up there.
        img, region, scale = self._frame(grabber)
        reel = self._sure_reel(grabber, self._find_reel(img, fish_color, tol, scale, region), fish_color, tol)
        if reel:
            log.info("A reel is already on screen: reeling it before casting")
            self._reel(grabber, 0.0, reel, region, scale)
            return
        if self._nuke_after:                    # only without a reel: that hides the compass
            self._recover_from_nuke(grabber)

        # ---- cast
        self._go(MacroState.CASTING)
        if self._camera_due:
            self._reset_camera()
        if not first:
            # Part of the wait already went by watching for the catch message.
            wait = self._jitter(self._p("casting", "delay_before_ms", 800)) / 1000
            powered = self._read_power(grabber)
            self._sleep(max(0.0, wait - (time.monotonic() - self._ended_at)))
            # Never cast into a reel that is still going.
            img, region, scale = self._frame(grabber)
            reel = self._sure_reel(grabber, self._find_reel(img, fish_color, tol, scale, region), fish_color, tol)
            if reel:
                log.info("A reel is still on screen: reeling it before casting")
                log.warning("The macro did not cast for this reel: the line went out by itself, so it was no Perfect "
                            "cast (%.1f s after the last reel ended, %.1f s after the button last changed)",
                            time.monotonic() - self._ended_at, time.monotonic() - self.input.changed_at)
                self._reel(grabber, 0.0, reel, region, scale)
                return
            biting = self._still_biting(grabber, img, shake_color, tol, scale)
        else:
            biting = False
            powered = None
        if not biting:
            self._refill_if_low(grabber, powered or self._read_power(grabber))
        self._check()
        self.tracker.set_phase("casting")
        if biting:
            # The fish is still on the line (a catch message from the last fish was taken for an
            # instant catch): casting now held the mouse for 4 s while the reel came up.
            log.info("A shake button is still on screen: shaking instead of casting")
        else:
            self._cast(grabber)
        self.tracker.set_phase("waiting")
        self.activity.emit()
        reel, self._cast_reel = self._cast_reel, None
        if reel is not None:
            log.info("A reel came up while casting: let go and reeling it")
            region, scale = watch_region(self._get)
            self._reel(grabber, 0.0, reel, region, scale)
            return

        if self._p("shake", "mode", "click") == "navigation":
            self._go(MacroState.WAITING)
            shake_s, reel, region, scale = self._shake_by_keyboard(grabber)
            if reel is not None:
                self._reel(grabber, shake_s, reel, region, scale)
            return

        # ---- wait for a bite: the first shake button, or the reel itself for rods that skip shaking
        self._go(MacroState.WAITING)
        log.debug("Waiting for a bite")
        max_wait = self._p("casting", "max_wait_s", 60)
        scan = self._p("shake", "scan_interval_ms", 50) / 1000
        start = time.monotonic()
        candidate: tuple[int, int] | None = None
        while True:
            if time.monotonic() - start >= max_wait:
                log.info("No bite after %d s, casting again", max_wait)
                if self._p("detection", "debug_screenshots", False):
                    self._save_debug("no bite seen")
                self.activity.emit()
                self._rod_missing("no bite")
                return
            self._check()
            img, region, scale = self._frame(grabber)
            reel = self._sure_reel(grabber, self._find_reel(img, fish_color, tol, scale, region), fish_color, tol)
            if not reel:
                self._watch(img, scale)
            if reel:
                log.info("Bite, straight to reeling (no shake needed)")
                self.activity.emit()
                self._reel(grabber, 0.0, reel, region, scale)
                return
            buttons = self._find_shake(img, shake_color, tol, scale)
            if buttons:
                # Seen twice in a row in the same place: a real button, not a ring-shaped effect
                # (coins, sparkles) that shows for one frame and sends the macro shaking too early.
                c = buttons[0].center
                if candidate and abs(c[0] - candidate[0]) <= 25 * scale and abs(c[1] - candidate[1]) <= 25 * scale:
                    break
                candidate = c
                continue
            candidate = None
            self._sleep(scan)

        # ---- shake
        log.info("Bite detected, shaking")
        self.activity.emit()
        shake_s, reel, region, scale = self._shake(grabber)
        if reel is None:
            self._finish(False, "shake timeout", 0.0, shake_s)
            return

        # ---- reel
        self._reel(grabber, shake_s, reel, region, scale)

    # ------------------------------------------------------------ Sovereign power
    def _inventory(self, grabber: Grabber) -> invui.Inventory:
        if self._inv is None:
            if self._msg_reader is None:
                self._msg_reader = catchinfo.Reader()

            def window():
                hwnd = win32.foreground_roblox()
                return win32.client_rect(hwnd) if hwnd else None
            self._inv = invui.Inventory(grabber.grab, lambda img: self._msg_reader.words(img), window, self.input.tap_key,
                                        self.input.click_at, self._sleep)
        return self._inv

    def _read_power(self, grabber: Grabber) -> power.Reading | None:
        """The power level of the rod in hand, sent on to the app. None for rods without a power bar."""
        if self.calibration and self.calibration.get("watch"):
            return None
        if self._power is None:
            inv = self._inventory(grabber)

            def text(img):
                return " ".join(w[0] for w in inv.read(img)) if self._msg_reader.available else None
            self._power = power.Watcher(grabber.grab, text, inv.window)
        try:
            r = self._power.read()
        except (_Stopped, _Interrupted):
            raise
        except Exception:  # noqa: BLE001 - reading the bar must never stop fishing
            log.debug("Could not read the power bar", exc_info=True)
            return None
        if r is not None:
            self.power_read.emit({"power": r.power, "catches": self._power_catches})
            self._power_catches = 0
        return r

    def _refill_if_low(self, grabber: Grabber, r: power.Reading | None) -> None:
        """Between two catches: refills the rod with Enchant or Exalted Relics when its power is under your
        level. Only right after the word Power was read on its bar: on a rod without a Sovereign
        enchant the same buttons would replace the enchant."""
        if r is None or self.calibration or not self._p("power", "refill", False):
            return
        kind = self._p("power", "relic", "enchant")
        kind = kind if kind in power.RELIC_GAINS else "enchant"
        gain = power.RELIC_GAINS[kind]
        # (Never so early that part of a relic would be wasted.)
        if self._refill_off or r.power >= min(float(self._p("power", "refill_below", 80)), 100 - gain + 0.05):
            return
        if time.monotonic() < self._refill_again:
            return                              # the last try didn't work out: a little later
        for _ in range(2):
            if r.named:
                break
            self._sleep(0.3)                    # something may have crossed the writing just then
            r = self._read_power(grabber) or r
        if not r.named:
            self._power_unread += 1
            if self._power_unread == POWER_UNREAD:
                why = "the word Power on the rod's bar can't be read, so nothing is refilled"
                log.warning("Power looks like %g%%, but %s", r.power, why)
                self.power_read.emit({"power": r.power, "catches": None, "problem": why})
            return
        self._power_unread = 0
        todo = power.relics_for(r.power, gain)
        limit = int(self._p("power", "max_relics", 20) or 0)
        if limit:
            todo = min(todo, limit - self._relics_used)
            if todo <= 0:
                self._stop_refills(r.power, f"your limit of {limit} relics per session is used up")
                return
        most = min(limit - self._relics_used, todo + 2) if limit else todo + 2     # a little more if the bar says so
        log.info("Power is at %g%%: refilling with %d %s Relic%s", r.power, todo, kind.capitalize(), "" if todo == 1 else "s")
        self._go(MacroState.REFILLING)
        self.activity.emit()
        used, level, problem, tries, lost, recharging = 0, r.power, "", 0, False, False
        while True:
            out = self._refill_round(grabber, todo - used, kind)
            self.activity.emit()
            back = self._rod_back(grabber)
            took = out.used
            if back is None:
                level, lost = min(100.0, level + out.gained), True
            else:
                # The bar has the last word on a relic the game didn't answer about.
                if out.unsure and back.power - (level + out.gained) >= gain / 2:
                    took += 1
                    out.last_at = time.monotonic()
                    out.first_at = out.first_at or out.last_at
                elif out.unsure:
                    self._relics_used -= 1
                level = back.power
            used += took
            if took:
                if tries and self._enchant_at:      # it was refused until now: that is how long the cooldown is
                    self._enchant_gap = min(COOLDOWN_MOST_S, out.first_at - self._enchant_at)
                    log.info("The game needs about %.0f s between two relics", self._enchant_gap)
                self._enchant_at, tries = out.last_at, 0
            if out.gap:                             # the refill saw how long the Altar takes
                self._enchant_gap = min(refill.RECHARGE_MOST_S, out.gap)
            problem = out.problem
            if out.recharging and not lost:
                recharging = True
                break
            if lost or problem or level >= power.FULL or used >= most:
                break
            todo = min(most, used + power.relics_for(level, gain))          # what the bar still needs
            if not out.rejected:
                continue
            if tries >= len(COOLDOWN_WAITS):
                problem = "the game didn't take the relic, even after waiting for its cooldown"
                break
            log.info("The game didn't take the next relic yet (cooldown): trying again in %d s", COOLDOWN_WAITS[tries])
            self._sleep(COOLDOWN_WAITS[tries])
            tries += 1
        if used:
            log.info("Used %d %s Relic%s: power went from %g%% to %g%%", used, kind.capitalize(), "" if used == 1 else "s",
                     r.power, level)
        self.power_read.emit({"power": level, "catches": None, "relics": used})
        self._power_catches = 0
        if lost:
            self._stop_refills(level, "the rod's power bar didn't come back after the refill")
        elif recharging:                            # not a failure: nothing to count
            self._refill_again = time.monotonic() + REFILL_AGAIN_S
            log.info("The Altar is still recharging. Fishing goes on, and the refill is tried again in %d minutes.",
                     REFILL_AGAIN_S // 60)
        elif problem:
            self._refill_fails = 1 if used else self._refill_fails + 1
            if self._refill_fails >= REFILL_FAILS:
                self._stop_refills(level, problem)
            else:
                self._refill_again = time.monotonic() + REFILL_AGAIN_S
                log.warning("The refill stopped early: %s. Fishing goes on, and it tries again in %d minutes.",
                            problem, REFILL_AGAIN_S // 60)
        else:
            self._refill_fails = 0
        self._go(MacroState.CASTING)

    def _refill_round(self, grabber: Grabber, count: int, kind: str) -> refill.Outcome:
        """Holds a relic and uses up to `count` of them, until the game doesn't take one."""
        rule = relics.Rule.from_settings(self._p("power", "relics", "usual"), self._p("power", "avoid", []))
        if self._enchant_at:
            self._sleep(self._enchant_at + self._enchant_gap - time.monotonic())
        self._refilling = True
        job = refill.Refiller(self._inventory(grabber), count, kind, self._enchant_gap, rule,
                              stuck=lambda: self._refill_picture(grabber))
        try:
            return job.run()
        finally:
            self._relics_used += job.out.used + job.out.unsure     # also when a pause or Stop came part way

    def _refill_picture(self, grabber: Grabber) -> None:
        """A picture of the step a refill stopped at, with Save debug screenshots on."""
        win = self._inventory(grabber).window()
        if win:
            self._save_debug("refill stopped", grabber.grab(list(win)))

    def _stop_refills(self, level: float, why: str) -> None:
        self._refill_off = why
        log.warning("Power refills are off until the next start: %s", why)
        self.power_read.emit({"power": level, "catches": None, "problem": why})

    def _rod_key(self) -> str:
        """The hotbar key of the rod: the one set, or 1."""
        slot = int(self._p("casting", "rod_slot", 0) or 0)
        return str(slot if 1 <= slot <= 9 else 1)

    def _rod_back(self, grabber: Grabber) -> power.Reading | None:
        """Closes the inventory and takes the rod out again. Its hotbar key also puts it away, so it is
        only pressed while the power bar (which shows with the rod in hand) isn't there."""
        inv = self._inventory(grabber)
        refill.dismiss(inv)                     # a box still up hides the inventory's buttons
        inv.close()
        key = self._rod_key()
        self._power.last = None                 # the level jumped, so read the word Power again
        out = self._bar_shows()
        for _ in range(2):
            if out:
                break
            self._check()
            self.input.tap_key(key)
            self._sleep(REEQUIP_SETTLE_S)
            out = self._bar_shows()
        r = None
        if out:
            r = self._power.read() or self._power.read() or power.Reading(round(100 * out, 1), False)
        if r is None:
            log.warning("The rod's power bar wasn't seen after the refill. Is the rod in hotbar slot %s?", key)
        self._refilling = False
        return r

    def _bar_shows(self) -> float | None:
        """How full the power bar is once it shows, or None if it doesn't within a second."""
        for _ in range(4):
            length = self._power.length()
            if length is not None:
                return length
            self._sleep(0.25)
        return None

    # ------------------------------------------------------------ nukes
    def _window(self) -> tuple[int, int, int, int] | None:
        hwnd = win32.foreground_roblox()
        return win32.client_rect(hwnd) if hwnd else None

    def _watch_for_nuke(self) -> None:
        """Looks for a nuke's dial now and then, whatever the macro is doing except reeling. Raises _Nuke."""
        now = time.monotonic()
        if self._grabber is None or self._nuke_blind or now < self._nuke_next or self._state is MacroState.REELING:
            return
        self._nuke_next = now + NUKE_LOOK_S
        rect = self._window()
        if not rect:
            return
        region, x, top = nuke.area(rect)
        dial = nuke.look_for(self._grabber.grab(region), x, rect[3], top)
        if dial is None:
            return
        # Look again: a clear dial has to be there twice, one that is partly covered also has to show its
        # needle moving. A picture on a wall or a snowy roof doesn't.
        first = last = None
        while time.monotonic() - now < NUKE_SURE_S:
            time.sleep(0.03)
            img = self._grabber.grab(region)
            again = nuke.look_for(img, x, rect[3], top)
            if again is None or not nuke.same_dial(dial, again):
                continue
            angle = nuke.read_needle(img, again)
            first = angle if first is None else first
            last = angle
            if min(dial.score, again.score) >= NUKE_CLEAR or abs(last - first) >= 4:
                raise _Nuke(max(dial, again, key=lambda d: d.score))
        self._nuke_next = time.monotonic() + NUKE_DOUBT_S

    def _balance_nuke(self, grabber: Grabber, dial: nuke.Dial) -> None:
        """Keeps a nuke's needle upright with Q and E until the dial closes."""
        self._go(MacroState.NUKE)
        self._nuke_blind = True
        start = seen = time.monotonic()
        self._nuke_after = start                 # also when this is cut short: the camera is turned already
        play = bool(self._p("skills", "nuke", True))
        log.info("A nuke came up with the fish: %s", "balancing it with Q and E" if play
                 else "leaving it alone (Balance nukes is off)")
        self.activity.emit()
        self._save_debug("nuke", grabber.grab(watch_region(self._get)[0]))
        ctl, presses, refit = nuke.Balancer(), {"q": 0, "e": 0}, start
        try:
            while True:
                self._check()
                now = time.monotonic()
                rect = self._window()
                if not rect or now - start > nuke.ENDS_S or now - seen > nuke.GONE_S:
                    break
                region, x, top = nuke.area(rect)
                img = grabber.grab(region)
                if now >= refit and now - start < 2.0:       # it is often clearest at the start
                    refit = now + 0.2
                    better = nuke.find_dial(img, x, rect[3], top)
                    if better is not None and better.score > dial.score:
                        dial = better
                if nuke.still_there(img, dial):
                    seen = now
                    key = ctl.look(nuke.read_needle(img, dial), now)
                    if key and play and self.input.tap_key(key):
                        presses[key] += 1
                time.sleep(0.005)
        finally:
            self._nuke_blind = False
        lost = ctl.angle is not None and abs(ctl.angle) >= nuke.LOST_DEG
        log.info("The nuke's dial closed after %.1f s (Q %d times, E %d times, needle at most %.0f degrees off): %s",
                 seen - start, presses["q"], presses["e"], ctl.widest,
                 "it went off" if lost else "it should be in your inventory")
        self._save_debug("nuke over", grabber.grab(watch_region(self._get)[0]))
        self._nuke_after = time.monotonic() + (NUKE_BOOM_S if lost else NUKE_DONE_S)

    def _recover_from_nuke(self, grabber: Grabber) -> None:
        """Takes the rod out again and turns the camera back to the water. A nuke puts the rod away, turns the
        camera to your face and levels it, and leaves it like that."""
        self._go(MacroState.CASTING)
        self._sleep(self._nuke_after - time.monotonic())
        rect = self._window()
        if not rect:
            self._check()
            return
        self._reset_camera(True)
        self._check()

        def look():
            self._check()
            return camera.compass_look(grabber.grab(camera.compass_area(rect)))
        turned = camera.turn_back(self.input, self._compass if self._compass is not None else self._compass_new,
                                  look, self._sleep)
        self._check()
        if turned:
            log.info("Turned the camera back to where it looked before the nuke")
        elif turned is None:
            log.warning("Turned the camera half way round after the nuke, without a compass reading to check it by")
        else:
            log.warning("Could not turn the camera back to where it looked before the nuke, so it was left as it "
                        "was. Check the game.")
        key = self._rod_key()
        if nuke.slot_lit(grabber.grab(nuke.slot_area(rect, int(key)))):
            log.debug("The rod is still in your hand")
        else:
            self.input.tap_key(key)
            log.info("Pressed hotbar key %s to take the rod out again after the nuke", key)
            self._sleep(REEQUIP_SETTLE_S)
        self._rod_ok()
        self._nuke_after = 0.0

    def _note_compass(self, grabber: Grabber) -> None:
        """Remembers which way the camera looks from your fishing spot, from two casts in a row that agree."""
        rect = self._window()
        now = camera.compass_look(grabber.grab(camera.compass_area(rect))) if rect else None
        if now is None:
            return
        if self._compass_new is not None:
            alike, shift = camera.compass_shift(self._compass_new, now)
            if alike >= camera.SAME and abs(shift) <= 3:
                self._compass = now
        self._compass_new = now

    def _reset_camera(self, always: bool = False) -> None:
        """Zooms and tilts the camera to the same spot each start, so the power bar is the size it was learned at."""
        self._camera_due = False
        if not (always or self._p("casting", "camera_reset", True)) or (self.calibration and self.calibration.get("watch")):
            return
        hwnd = win32.foreground_roblox()
        rect = win32.client_rect(hwnd) if hwnd else None
        if not rect:
            return
        x, y, w, h = rect
        self._check()
        done = camera.reset(self.input, camera.CameraPlan.from_settings(self._p), (x + w // 2, y + h // 2),
                            sleep=self._sleep, over_roblox=win32.roblox_at)
        if not done:
            self._check()           # stopped, paused or focus lost part way: try again when back

    def _cast(self, grabber: Grabber) -> None:
        self._cast_reel = None
        self.rec.cast_made()
        self._note_compass(grabber)
        mode = self._p("casting", "mode", "perfect")
        hold = self._jitter(self._p("casting", "hold_ms", 900))
        if mode == "quick":
            if not self.input.mouse_down():
                raise _Interrupted
            try:
                self._sleep(self._jitter(60) / 1000)
            finally:
                self.input.mouse_up()
            log.info("Quick cast")
            return
        if not self.input.mouse_down():
            raise _Interrupted
        start = time.monotonic()
        if mode == "perfect":
            self.rec.begin_cast(self._rec_info)
        green = False
        seen = False
        rising = False      # this cast's own fill was seen below the zone
        stale = False       # a full green bar was already on screen when the cast began
        trigger = ""
        held_bar: vision.PowerBar | None = None     # this cast's own bar, as last seen
        timer: castlook.FillTimer | None = None     # knows when the fill will be at the top
        # The bar's own fill, and the one read row by row (through the text over your head).
        timers = (castlook.FillTimer(), castlook.FillTimer())
        # From letting go to the picture showing it, as measured on this rod's reels.
        lead = self.tuner.bar_model().delay if self.tuner else BarModel().delay
        frame_s = 1 / 30
        color = self._p("casting", "perfect_color", "#81FF75")
        if self.cast_learner is not None and self.cast_learner.zone:
            color = self.cast_learner.zone      # this rod's Perfect zone, measured while calibrating
        tol = self._colors()[0]
        try:
            if mode == "perfect":
                # The fill climbs to the top and falls back again, at a speed that changes from cast to
                # cast but is steady within one. Its speed is measured on the way up, and the button is
                # let go so that it counts right when the fill is at the top (castlook.FillTimer).
                # Letting go on seeing the fill touch the green zone, as before, came too late for most
                # casts; it is kept for when the speed can't be read. The top of the fill is often
                # dimmed by the shadow behind the text over your head, which made it look as if it
                # rested just under the zone: it is watched row by row (castlook.PowerReader).
                # Once the bar is found, only its own small area is captured, which keeps it quick.
                spot: list[int] | None = None
                misses = 0
                next_reel_check = 0.0
                learned = self.cast_learner
                scale_now = watch_region(self._get)[1]
                # Watches the fill row by row, so the top of it still counts when the shadow
                # behind the text over your head dims it (see castlook.PowerReader).
                reader = learned.power_reader(scale_now) if learned else castlook.PowerReader(None, scale_now)
                if learned:
                    learned.start_cast()
                while time.monotonic() - start < PERFECT_MAX_WAIT_S:
                    self._check()
                    seen_at = time.monotonic()
                    bar, img = self._power_bar_reading(grabber, spot, color, tol)
                    offset = self._spot_offset(spot)
                    if bar is not None and not bar.perfect and bar.fill < RISING_FILL:
                        rising = True
                    if rising and bar is not None:
                        held_bar = bar
                    touches = rising and reader is not None and not (bar is not None and bar.perfect) \
                        and reader.read(img, bar, offset)
                    if bar is not None and rising and not bar.perfect:
                        timers[0].add(seen_at, bar.fill)
                        if reader is not None and reader.anchor is not None and reader.fill_top is not None:
                            timers[1].add(seen_at, 1 - reader.fill_top / (reader.anchor[2] - reader.anchor[1]))
                    known = [t for t in timers if t.peak is not None]
                    if known:
                        timer = min(known, key=lambda t: t.off)
                        now = time.monotonic()
                        # Its next time at the top that can still be made.
                        due = timer.next_top(now + lead - 0.004) - lead
                        if due - now <= 1.5 * frame_s:      # before another picture could be read and acted on
                            time.sleep(max(0.0, due - now))
                            green = True
                            trigger = "timing"
                            break
                    frame_s = 0.7 * frame_s + 0.3 * min(0.1, time.monotonic() - seen_at)
                    # Wait for a climb that can be timed before settling for one that is seen at the top.
                    settle = time.monotonic() - start >= CAST_TIMED_S and not known
                    if touches and settle:
                        # The fill touches the zone, seen row by row (through the text over
                        # your head, or when the zone blends into the scene).
                        green = True
                        trigger = "fill"
                        break
                    if bar is None:
                        misses += 1
                        if spot is not None and misses >= 3:
                            spot = None          # lost it: look over the whole screen again
                        if spot is None and not seen and time.monotonic() - start >= CAST_REEL_CHECK_S \
                                and time.monotonic() >= next_reel_check:
                            # No power bar: the rod may not be casting at all because a fish is still
                            # on the line. Holding the mouse with a reel up pushes its bar into the wall.
                            next_reel_check = time.monotonic() + CAST_REEL_EVERY_S
                            region_now = watch_region(self._get)[0]
                            ftol, _sc, fish_color = self._colors()
                            found = self._find_reel(img, fish_color, ftol, scale_now, region_now)
                            found = self._sure_reel(grabber, found, fish_color, ftol)
                            if found is not None:
                                self._cast_reel = found
                                break
                        time.sleep(0.002)
                        continue
                    misses = 0
                    seen = self._nuke_blind = True      # no nuke while casting, and every frame counts now
                    if spot is None:
                        spot = self._power_bar_spot(bar)
                    if bar.perfect and rising:
                        if settle:
                            green = True
                            trigger = "green"
                            break
                        continue
                    if bar.perfect:
                        # Full and green before this cast's fill was ever seen low: the bar left on
                        # screen from before (Gabriel's Hades' Soul Scythe calibration let go after
                        # 30 ms on it, so nothing was cast). Wait for the fill to start over; if it
                        # never does, let go after the usual hold time instead of holding 4 s.
                        if not stale:
                            stale = True
                            log.debug("A full green power bar was already on screen: waiting for this cast's fill")
                        if time.monotonic() - start >= hold / 1000:
                            break
                        time.sleep(0.002)
                        continue
                    if learned:
                        learned.record_power(img, bar, offset)
                        learned.record_zone(img, bar, offset, scale_now)
            else:
                self._sleep(hold / 1000)
        finally:
            self.input.mouse_up()
            self.rec.let_go(trigger)
            self._nuke_blind = False
        held = (time.monotonic() - start) * 1000
        if self._cast_reel is not None:
            self.rec.stop()
            if self.cast_learner is not None and mode == "perfect":
                self.cast_learner.end_cast(watch_region(self._get)[1])
            log.info("Let go of the cast after %d ms: a reel is on screen (the fish was still on the line)", held)
            return
        if mode == "perfect" and self.cast_learner is not None:
            if self.cast_learner.end_cast(watch_region(self._get)[1]):
                self.calibration_progress.emit(self.cast_learner.info())
        if mode == "perfect" and not green and stale and not rising:
            log.warning("The power bar was already full and green when the cast began and never started over, "
                        "so the cast was let go after %d ms (the Cast hold time).", held)
        elif mode == "perfect" and not green:
            log.warning("%s in %d ms, so the cast was let go anyway. Use Freeze screen (F10) while "
                        "casting to check the power bar is seen.",
                        "Power bar never reached the top" if seen else "Power bar was not found", held)
        else:
            log.info("%s (held %d ms%s)", "Perfect cast" if green else "Cast", held,
                     f", the fill moved {timer.rate:.2f} bars a second" if trigger == "timing" else "")
        if mode == "perfect":
            if seen:
                self._rod_ok()
            else:
                self._rod_missing("no power bar")
        perfect = None
        if mode == "perfect" and held_bar is not None and self.tuner:
            perfect = self._cast_result(grabber, color, tol, held_bar)
        self.rec.end_cast(perfect, seen)
        if mode == "perfect" and held_bar is not None and self.tuner:
            log.debug("Cast result: %s (let go on %s)", {True: "Perfect", False: "not Perfect"}.get(
                perfect, "not seen"), trigger or "timeout")
            note = self.tuner.learn_cast(perfect, trigger)
            if note:
                log.info("Learning: %s", note)

    # ------------------------------------------------------------ rod in hand
    def _rod_ok(self) -> None:
        self._rod_misses = self._equip_presses = 0
        self._equip_said = False

    def _rod_missing(self, why: str) -> None:
        """A cast showed no power bar, or nothing bit for the whole wait: maybe the rod isn't in your
        hand (a respawn, a menu, a teleport put it away). After ROD_MISSES in a row, press its hotbar
        key once. The key toggles the rod, so it is pressed at most ROD_PRESSES times until the rod
        works again, then left to the failsafes."""
        self._rod_misses += 1
        if self._rod_misses < ROD_MISSES:
            return
        self._rod_misses = 0
        slot = int(self._p("casting", "rod_slot", 0) or 0)
        if not 1 <= slot <= 9:
            if not self._equip_said:
                self._equip_said = True
                log.warning("%d casts in a row with %s: is your rod in your hand? Set Rod hotbar slot under "
                            "Fishing setup > Cast, shake & reel and the macro takes it out again by itself.", ROD_MISSES, why)
            return
        if self._equip_presses >= ROD_PRESSES:
            if not self._equip_said:
                self._equip_said = True
                log.warning("Pressed hotbar key %d %d times but the rod still doesn't cast. Check the game.",
                            slot, ROD_PRESSES)
            return
        self._check()
        if self.input.tap_key(str(slot)):
            self._equip_presses += 1
            log.info("%d casts in a row with %s: pressing hotbar key %d to take the rod out", ROD_MISSES, why, slot)
            self._sleep(REEQUIP_SETTLE_S)

    def _power_bar_spot(self, bar: vision.PowerBar) -> list[int]:
        """A small screen area around a power bar found in the full region (screen coordinates)."""
        region, scale = watch_region(self._get)
        pad = int(40 * scale)
        x0 = region[0] + max(0, bar.x - pad)
        y0 = region[1] + max(0, bar.top - pad)
        return [x0, y0, 2 * pad, bar.bottom - bar.top + 2 * pad]

    def _spot_offset(self, spot: list[int] | None) -> tuple[int, int]:
        """Where a power bar capture starts, in the watched region's coordinates."""
        if spot is None:
            return 0, 0
        region, _scale = watch_region(self._get)
        return spot[0] - region[0], spot[1] - region[1]

    def _power_bar_reading(self, grabber: Grabber, spot: list[int] | None, color: str, tol: int):
        """(power bar or None, the image looked at). With a spot, only that area is captured and
        searched; the reading comes back in the watched region's coordinates."""
        if spot is None:
            img, _region, scale = self._frame(grabber)
            bar = vision.find_power_bar(img, color, tol, scale)
            self.rec.cast_frame(img, (0, 0), bar)
            return bar, img
        region, scale = watch_region(self._get)
        img = grabber.grab(spot)
        self._last_frame = img
        bar = vision.find_power_bar(img, color, tol, scale, whole=True)
        if bar is not None:
            dx, dy = spot[0] - region[0], spot[1] - region[1]
            bar = replace(bar, x=bar.x + dx, top=bar.top + dy, bottom=bar.bottom + dy)
        self.rec.cast_frame(img, (spot[0] - region[0], spot[1] - region[1]), bar)
        return bar, img

    def _cast_result(self, grabber: Grabber, color: str, tol: int, held: vision.PowerBar) -> bool | None:
        """Watches the power bar just after letting go: it grows and its fill flashes green on a Perfect cast,
        pink on any other. None when neither was seen, so it can't be told. held: the bar before letting go."""
        end = time.monotonic() + PERFECT_CHECK_S
        while time.monotonic() < end:
            self._check()
            img, _region, scale = self._frame(grabber)
            bar = vision.find_power_bar(img, color, tol, scale)
            self.rec.cast_frame(img, (0, 0), bar, after=True)
            if bar is not None and bar.green and bar.fill >= 0.99:
                return True
            flash = vision.cast_flash(img, held.x, held.top, held.bottom, scale)
            if flash is not None:
                return flash
            time.sleep(0.01)
        return None

    def _shake_by_keyboard(self, grabber: Grabber):
        """Navigation shake: presses Enter until the reel shows up. Enter presses the shake button in
        the game (it no longer needs Roblox's UI navigation turned on with backslash, so none is sent). It never has to see the button, so the
        background does not matter. Returns (seconds shaking, first reel reading or None, region, scale)."""
        tol, shake_color, fish_color = self._colors()
        max_wait = self._p("casting", "max_wait_s", 60)
        timeout = self._p("shake", "timeout_s", 15)
        scan = self._p("shake", "scan_interval_ms", 50) / 1000
        every = max(NAV_PRESS_MIN_S, self._p("shake", "click_delay_ms", 30) / 1000)
        start = time.monotonic()
        first_seen: float | None = None
        presses = 0
        last_press = 0.0
        region, scale = None, 1.0
        self._sleep(NAV_SETTLE_S)                # let the cast animation finish first
        while True:
            now = time.monotonic()
            if now - start >= max_wait or (first_seen and now - first_seen >= timeout):
                break
            self._check()
            img, region, scale = self._frame(grabber)
            reel = self._find_reel(img, fish_color, tol, scale, region)
            if reel:
                log.info("Shake done (%d presses)", presses)
                self.activity.emit()
                return (now - first_seen if first_seen else 0.0), reel, region, scale
            self._watch(img, scale)
            if first_seen is None and self._find_shake(img, shake_color, tol, scale):
                first_seen = now           # only for the stats and the status: Enter goes out anyway
                self._go(MacroState.SHAKING)
                log.info("Bite detected, shaking")
            if now - last_press >= every:
                if self.input.tap_key("enter"):
                    presses += 1
                last_press = now
            self._sleep(scan)
        if first_seen:
            self._finish(False, "shake timeout", 0.0, time.monotonic() - first_seen)
        else:
            log.info("No bite after %d s, casting again", max_wait)
            if self._p("detection", "debug_screenshots", False):
                self._save_debug("no bite seen")
            self.activity.emit()
            self._rod_missing("no bite")
        return 0.0, None, region, scale

    def _shake(self, grabber: Grabber):
        """Clicks shake buttons until the reel shows up. Returns (seconds, first reel reading or None, region, scale)."""
        self._go(MacroState.SHAKING)
        tol, shake_color, fish_color = self._colors()
        timeout = self._p("shake", "timeout_s", 15)
        scan = self._p("shake", "scan_interval_ms", 50) / 1000
        delay = self._p("shake", "click_delay_ms", 30) / 1000
        nav = self._p("shake", "mode", "click") == "navigation"
        start = time.monotonic()
        clicks = 0
        last_click: tuple[int, int] | None = None
        backup = False
        region, scale = None, 1.0
        last_seen = start
        last_backup = 0.0
        while time.monotonic() - start < timeout:
            self._check()
            img, region, scale = self._frame(grabber)
            reel = self._find_reel(img, fish_color, tol, scale, region)
            if reel:
                log.info("Shake done (%d %s)", clicks, "presses" if nav else "clicks")
                return time.monotonic() - start, reel, region, scale
            self._watch(img, scale)
            buttons = vision.find_shake_buttons(img, shake_color, tol, scale)
            if buttons:
                self._sample_shake(img, buttons[0], scale)    # learn only from the general finder
            else:
                buttons = self._find_shake(img, shake_color, tol, scale)
            now = time.monotonic()
            if buttons:
                last_seen = now
            elif not nav and now - last_seen >= (SHAKE_LOST_S if clicks else SHAKE_NEVER_SEEN_S) \
                    and now - last_backup >= 0.25:
                # The button is there but not seen (odd background, effects on top): Enter
                # presses it too.
                if not backup:
                    log.info("Shake button not seen for %.1f s, also pressing Enter", now - last_seen)
                    backup = True
                if self.input.tap_key("enter"):
                    clicks += 1
                last_backup = now
            if buttons:
                cx, cy = buttons[0].center
                point = (region[0] + cx, region[1] + cy)
                # A button still in the same place right after a click is the old one fading out.
                if last_click and abs(point[0] - last_click[0]) < 12 * scale and abs(point[1] - last_click[1]) < 12 * scale:
                    last_click = None
                    self._sleep(scan)
                    continue
                self._sleep(delay)
                sent = self.input.tap_key("enter") if nav else self.input.click_at(*point)
                last_click = point
                if sent:
                    clicks += 1
                    self.activity.emit()
            self._sleep(scan)
        log.debug("Shake gave up after %d clicks", clicks)
        return time.monotonic() - start, None, region, scale

    def _reel(self, grabber: Grabber, shake_s: float, first: vision.ReelReading,
              region: list[int], scale: float, resumed: int = 0) -> None:
        """Plays the reel minigame. Only the strip around the track is captured, which keeps it fast."""
        if isinstance(first, MusicGame):
            self._music(grabber, shake_s, region, scale, resumed)
            return
        if self._dual():
            self._reel_dual(grabber, shake_s, first, region, scale)
            return
        self._go(MacroState.REELING)
        tol, _shake_color, fish_color = self._colors()
        log.debug("Reel found: track x %d-%d y %d-%d, fish at %s, bar %s-%s, progress %s",
                  first.track.left, first.track.right, first.track.top, first.track.bottom, first.fish_x,
                  first.bar_left, first.bar_right, None if first.progress is None else f"{first.progress:.2f}")
        timeout = self._p("reel", "timeout_s", 45)
        run = self._terminus_run
        if run is not None:
            timeout = max(timeout, terminus.TIMEOUT_S)
        hotbar_since = None                         # Terminus: the hotbar is on screen since then
        next_count = 0.0                            # ... and when to look at the boss counter again
        beaten = False                              # ... and it already shows the next boss
        fps = max(15, min(144, self._p("detection", "fps", 60)))
        params = self.tuner.reel_params(None) if self.tuner else {
            "sensitivity": self._p("reel", "sensitivity", 0.5), "prediction": self._p("reel", "prediction", 0.2),
            "dead_zone_px": self._p("reel", "dead_zone_px", 8)}
        kind = self._p("reel", "controller", "smart")
        rhythm = rhythm_rod(self._p("rod", "name", ""))
        playing = bool(self._p("skills", "play", True))     # the extra games some rods play on the reel
        bell = playing and bell_rod(self._p("rod", "name", ""))
        skill = skills.for_rod(str(self._p("rod", "name", "") or ""),
                               self.tuner.profile_name if self.tuner is not None else "") if playing else None
        charge = isinstance(skill, skills.Charge) and not (rhythm or bell)
        smart = kind == "smart" or rhythm or bell or charge   # these have their own controller, whatever is chosen
        if smart:
            bar = self.tuner.bar_model() if self.tuner else BarModel()
            if charge:
                ctl = ChargeController(bar, skill.WORTH, skill.PIECE_S, getattr(skill, "MOST", 1))
            else:
                ctl = (RhythmController if rhythm else BellController if bell else SmartController)(bar)
            _set_smart(ctl, params, first.track.width)
        else:
            ctl = ReelController(kind, params["sensitivity"], params["prediction"], params["dead_zone_px"], scale)
        pwm = Pwm()
        finish = FinishLine()
        trail = ProgressTrail()
        style = self._style()
        # Single frames where Castbound's slash makes the fish or bar jump further than they can
        # move: skip them. For every rod, the tracker then checks each reading against where the
        # fish and bar were heading, fixes a bar read only in part, and carries both through
        # frames where nothing could be read, so a bad frame no longer turns into a wrong press.
        glitches = GlitchFilter() if style == "castbound" else None
        follow = ReelTracker()
        boss = self._boss_watcher()
        dodge = boss is not None and bool(self._p("bosses", "dodge", True))
        boss_shots: list = []                       # pictures of attacks, saved only if it was a boss fight
        if style:
            log.info("Reading the %s reel", style.capitalize())
        flip_at = flip_point(self._p("rod", "name", ""))
        fill = 0.0                                  # last progress actually read
        if flip_at is not None:
            log.info("This rod reverses the controls past %.0f%% progress; the macro will too", flip_at * 100)
        if rhythm:
            log.info("This rod is played in a rhythm: never pressing or letting go sooner than %.2f s after the "
                     "last time", RHYTHM_BEAT_S)
        hint = self.tuner.bar_colors() if self.tuner else []
        scans: list[tuple[list[str], float]] = []
        caught_msg = False
        watcher = ReelWatcher()
        kind_applied = False
        # The track slides up a little as it appears, so leave room above and below it.
        t = first.track
        # Some rods' reels (Astraeus Serenade) slide up from much lower, so leave plenty above.
        # The full width: the track found first (or a Reel bar area drawn by hand) can be narrower
        # than the real track, and the fish must stay in view when it swims past its ends.
        above, below = int(220 * scale), int(140 * scale)
        floats = max((d.floats for d in self._designs()), default=0)      # a reel that rises up the screen
        above = max(above, int((floats + 40) * scale) if floats else 0)
        roi = [region[0], region[1] + max(0, t.top - above), region[2],
               t.bottom - max(0, t.top - above) + below]
        known = vision.Track(t.top - (roi[1] - region[1]), t.bottom - (roi[1] - region[1]),
                             t.left - (roi[0] - region[0]), t.right - (roi[0] - region[0]), t.solid)
        background = None if resumed or style not in ("", "requiem") or known.solid else self._background(region, roi, scale)
        # The Black Fairy plays a knife well above the reel now and then (Soul Judgement): grab that
        # part too, and cut it off again for everything that reads the reel.
        knives = presser = None
        extra = 0
        if blackfairy.is_black_fairy(str(self._p("rod", "name", "") or ""),
                                     self.tuner.profile_name if self.tuner is not None else ""):
            extra = max(0, min(int(blackfairy.KNIFE_ABOVE * scale) - above, roi[1] - region[1]))
            knives, presser = blackfairy.SoulJudgement(), blackfairy.Presser(self.input.tap_key)
            log.info("Black Fairy: pressing Space when Soul Judgement's line is on the middle of the knife")
        taps = skills.Taps()
        if skill is not None:
            extra = max(0, min(int(skill.above * scale) - above, roi[1] - region[1]))
            log.info("Playing this rod's own game too: %s", skill.name)
        if bell:
            log.info("Jinglestar: pressing at an even pace to ring the bell")
        high = False                                # the part far above the reel is grabbed for a boss's harps
        start = last_seen = last_t = time.monotonic()
        frames = inside = by_look = looks = 0       # looks: every frame grabbed, read or not
        centered: list[float] = []
        gaps: list[float] = []                      # rhythm rods: seconds the last frames took, one to the next
        beats: list[tuple[float, bool, float]] = []     # ... each press and release: (time, fish in the bar, fill)
        waited = 0.0                                # ... without this wait for the right moment to press
        busy: list[float] = []                      # seconds each frame took to grab, read and act on
        origin = (roi[0] - region[0], roi[1] - region[1])
        learner = self.learner
        recording = learner is not None and learner.wanted and not self._dual() and run is None
        if recording and not resumed:
            learner.start_reel()
        last_fish = last_bar = None
        look_used = learner.look if learner is not None else None
        progress: list[tuple[float, float]] = []   # (time, fill), None read as full (it is solid when done)
        last_fill: float | None = None              # the last fill read before a run of low readings
        low_run = 0                                 # frames in a row read nearly empty after a high fill
        next_reel: vision.ReelReading | None = None
        dropped_since: float | None = None          # progress read nearly empty mid-reel since then
        misreads = 0                                # ... and how many such frames were set aside
        closing = False                             # caught, and the reel is sliding away
        bare = 0                                    # frames in a row with a reel and no hotbar
        # From here on the button is let go with set_held(False), which keeps to the rhythm; only a
        # stop, a pause, the timeout or the end of the reel lets go at once.
        self.input.min_gap = ctl.beat if rhythm else 0.0
        try:
            while True:
                self._check()
                now = time.monotonic()
                if now - start > timeout:
                    self.input.mouse_up()
                    if run is not None:
                        self._terminus_reeled(run, False, now - start)
                        return
                    self._finish(False, "reel timeout", now - start, shake_s)
                    return
                if run is not None:
                    run.closing = finish.full and not finish.false_alarm and not run.pulsing(now)
                    run.late = now - start >= terminus.COUNTER_LOOKS_S
                    # Later on it only shows once this boss is beaten and the next one comes.
                    if now >= next_count and (not run.late or run.closing or run.how):
                        next_count = now + terminus.AGAIN_S
                        self._terminus_counter(grabber, run, region, scale)
                        if run.restarted:
                            break
                        if run.late and run.sure and run.boss != run.reel_boss:
                            log.debug("The counter shows the next boss: this reel is over")
                            closing = beaten = True
                            break
                        now = time.monotonic()
                if run is not None and run.looks_up and not high:
                    # A harp hangs far above the reel before it falls.
                    high = True
                    extra = max(extra, min(int(-terminus.HARP_ROWS[0] * scale) - above, roi[1] - region[1]))
                tall = grabber.grab([roi[0], roi[1] - extra, roi[2], roi[3] + extra])
                img = tall[extra:]
                over = self._reel_over(img, origin, region, scale)
                if run is not None:
                    hotbar_since = (hotbar_since or now) if over else None
                    if over and now - hotbar_since < terminus.FLASH_S:
                        # In there the hotbar can flash up for a frame or two in the middle of a reel.
                        self.input.set_held(False)
                        time.sleep(1 / fps)
                        continue
                if over:
                    self.input.mouse_up()
                    log.debug("The hotbar is back %.1f s in: the fish is off the line, no more clicks (last readings %s)",
                              now - start, trail.recent())
                    closing = True
                    break
                if knives is not None or skill is not None:
                    there = replace(known, top=known.top + extra, bottom=known.bottom + extra)
                    if knives is not None:
                        self._judge(knives, presser, tall, there, scale, fps, fill)
                    # Not once the reel is out of sight or full: a press then would be a cast.
                    elif now - last_seen <= 0.1 and not finish.done:
                        skill = self._play(skill, taps, tall, there, scale, fps, (roi[0], roi[1] - extra))
                looks += 1
                self.rec.grabbed()
                self._last_frame = img
                img = _no_pointer(img, scale)
                bg = background if background is not None and background.shape == img.shape else None
                r, looked = self._read_reel(img, scale, origin, known, lambda: vision.find_reel(
                    img, fish_color, tol, scale, known, hint, style=style, background=bg), last_fish, last_bar,
                    region=region)
                if run is not None:
                    if high and run.looks_up:
                        run.look_up(tall, replace(known, top=known.top + extra, bottom=known.bottom + extra), scale, now)
                    r = run.read(img, known, scale, r, now, last_bar)
                    if run.how:
                        follow.resize_until = now + BOSS_RESIZE_S      # these bosses also change the bar's size
                    follow.sizes = run.widths()
                    if boss is not None and boss.spotter is not None:
                        boss.spotter.owners = run.warned_by()
                effect = boss is not None and boss.effect_on(now)
                if recording and not effect:
                    # Not while a boss attack is shrinking or throwing the bar: calibration would
                    # learn that as how this rod's reel looks.
                    learner.record(img, origin, r.track if r is not None else known, scale)
                    if r is None or not r.exact:
                        # Not while the rod's own design reads the reel: a better learned look changes
                        # nothing then, and learning takes the time the steering needs.
                        learner.learn_now(scale, region[3], *self._rod_ids())
                    if learner.look is not look_used:
                        look_used = learner.look
                        log.info("Calibration: now reading this reel with what it just learned: %s",
                                 look_used.summary())
                est = None
                guess = None
                raw = (None, None, None)                # this frame's fish, bar left, bar right (track shares)
                if boss is not None and not floats:
                    # The knife comes and goes by itself: not a boss attack's warning.
                    seen = img if knives is None else blackfairy.without_knife(img, known, scale)
                    if skill is not None and skill.box is not None:
                        seen = skills.hidden(img, known, scale, skill.box)
                    boss.look(seen, (known.top, known.bottom), (known.left, known.right), scale, now)
                if r is None:
                    # Nothing read: keep steering on where the fish and bar were heading for a
                    # moment (a flash or effect), then let go.
                    est = follow.update(now, None, None, None)
                    if est is None:
                        self.input.set_held(False)
                        if now - last_seen >= (REEL_GONE_S if run is None else run.gone_s):
                            break
                else:
                    if r.progress is not None and last_fill is not None and NEW_REEL_FROM <= last_fill < NEAR_FULL \
                            and r.progress <= NEW_REEL_TO and _bar_mid_reel(r):
                        # A new reel always starts with the control bar in the middle of the track.
                        # With the bar still off to one side, the reel on screen is the one being
                        # played and the near-empty reading is wrong (something drawn over the
                        # progress bar: Fischmas boss effects, Dec 19, ended 125 reels as "escaped").
                        # Keep the last fill. Only a drop that holds for a while is believed.
                        if dropped_since is None:
                            dropped_since = now
                        if now - dropped_since < DROP_BELIEVED_S:
                            misreads += 1
                            r = replace(r, progress=last_fill)
                        else:
                            log.info("Progress stayed at %.0f%% (from %.0f%%) with the reel still mid-play: "
                                     "taking it as real", r.progress * 100, last_fill * 100)
                            last_fill = r.progress
                            dropped_since = None
                    elif r.progress is not None and r.progress > NEW_REEL_TO:
                        dropped_since = None
                    if boss is not None:
                        # After the misread check above: a progress reading set aside as something
                        # drawn over the progress bar must not count as an attack either.
                        tw0 = max(1.0, r.track.width)
                        span = None if not r.bar_found else ((r.bar_left - r.track.left) / tw0,
                                                             (r.bar_right - r.track.left) / tw0)
                        before = len(boss.reel.events)
                        boss.note_progress(now, r.progress, span)
                        if len(boss.reel.events) > before and len(boss_shots) < BOSS_SHOTS:
                            boss_shots.append(img.copy())
                    if r.progress is not None and last_fill is not None and last_fill >= NEW_REEL_FROM \
                            and r.progress <= NEW_REEL_TO:
                        # The fill can't drop that far in a blink: the reel that was being played is
                        # over and this is a new one. Stop here and let the next step start from
                        # what is on screen, instead of playing it as part of the last one.
                        low_run += 1
                        self.input.set_held(False)
                        if low_run >= NEW_REEL_FRAMES:
                            if last_fill >= NEAR_FULL:
                                # Caught: the game empties the bar as the reel slides away. That is
                                # this reel closing, not a new one (there was no cast for one).
                                log.debug("Progress went from %.0f%% to empty: the fish is in and the reel "
                                          "is closing", last_fill * 100)
                                closing = True
                                break
                            fresh = vision.find_reel(img, fish_color, tol, scale, None, hint, style=style)
                            if fresh is not None and fresh.progress is not None \
                                    and fresh.progress > NEW_REEL_TO + 0.1 and self._in_place(fresh, origin, region, scale):
                                # Read afresh (not where the track was last read), the fill is still
                                # there: the low readings were the progress bar read in the wrong spot
                                # (the Exalted One's reel settles ~20 px off from where it was first
                                # read). Same reel: carry on with it where it really is.
                                log.debug("Progress read %.0f%% where the track was, but %.0f%% read afresh: same "
                                          "reel, carrying on", r.progress * 100, fresh.progress * 100)
                                known = fresh.track
                                low_run = 0
                                last_fill = fresh.progress
                                continue
                            # In a Terminus run the next reel never comes without a second of nothing.
                            if (run is not None or boss is not None and boss.recent_hit(now)) \
                                    and self._in_place(r, origin, region, scale):
                                # A boss attack took most of the progress in a blink (a rampage or
                                # whip): the same reel, still in its place. Keep playing it.
                                log.info("A boss attack took the progress from %.0f%% to %.0f%%: same reel, "
                                         "carrying on", last_fill * 100, r.progress * 100)
                                low_run = 0
                                last_fill = r.progress
                                continue
                            log.warning("The reel's progress went from %.0f%% back to %.0f%%: that reel is "
                                        "over and a new one is on screen", last_fill * 100, r.progress * 100)
                            next_reel = r
                            break
                        time.sleep(max(0.0, 1 / fps - (time.monotonic() - now)))
                        continue
                    low_run = 0
                    if r.progress is not None:
                        last_fill = r.progress
                        if run is not None:
                            run.note_progress(now, r.progress)
                    last_seen = now
                    known = r.track
                    if not self._hotbar_hides and r.bar_found:
                        bare = 0 if vision.hotbar_shown(img, origin, (region[2], region[3]), scale) else bare + 1
                        self._hotbar_hides = bare >= HOTBAR_BARE_FRAMES
                    if run is None or r.progress is not None:
                        progress.append((now, 1.0 if r.progress is None else r.progress))
                    if r.progress is not None:
                        fill = r.progress
                    trail.add(now - start, r.progress)
                    if knives is not None:
                        knives.note_progress(now, r.progress)
                    tw = max(1.0, r.track.width)
                    share = (lambda v: None if v is None else (v - r.track.left) / tw)
                    fish_s, left_s, right_s = share(r.fish_x), share(r.bar_left), share(r.bar_right)
                    was_done = finish.done
                    full = finish.update(r.progress, now)
                    if full and run is not None:
                        # Bosses are often not caught at 98%, and take progress back when the fish gets out then.
                        # Letting go is only for not casting again, which can't happen in the challenge.
                        finish.done = full = False
                    if full:
                        # All but caught: stop pressing and let the reel close by itself.
                        self.input.set_held(False)
                        if not was_done:
                            log.debug("Progress is full, letting go until the reel closes (%.1f s in, last readings "
                                      "%s, fish at %s, bar %s-%s)", now - start, trail.recent(), _pct(fish_s),
                                      _pct(left_s), _pct(right_s))
                        # Keep following the fish and the bar, to steer on at once if this is wrong.
                        follow.update(now, fish_s, left_s, right_s)
                    else:
                        if was_done:
                            log.debug("Steering again %.1f s in: %s (last readings %s, fish at %s, bar %s-%s)",
                                      now - start, finish.false_alarm or "the progress slipped back", trail.recent(),
                                      _pct(fish_s), _pct(left_s), _pct(right_s))
                            if smart:           # the button was let go without it: nothing to measure from that
                                ctl.reset()
                                ctl.model.forget_run()
                        if r.bar_found and glitches and not glitches.ok(fish_s, left_s, right_s):
                            fish_s = left_s = right_s = None   # Castbound's slash: an effect over the reel
                        raw = (fish_s, left_s, right_s) if r.bar_found else (fish_s, None, None)
                        if effect or (boss is not None and boss.squeezed):
                            follow.resize_until = now + BOSS_RESIZE_S
                        est = follow.update(now, fish_s, left_s, right_s)
                        if r.bar_found:
                            frames += 1
                            inside += r.fish_inside
                            by_look += looked
                            centered.append(reellook.centered_share(r.fish_x, r.bar_left, r.bar_right))
                            if frames == 5:
                                self._sample_fish(img, r)
                            if frames in SCAN_FRAMES and self.tuner and (not hint or self.tuner.calibrating) \
                                    and not effect:
                                scans.append(vision.bar_signature(img, r.track, (r.bar_left, r.bar_right), scale))
                        if frames % max(1, fps // 2) == 0:
                            self.activity.emit()
                if est is not None and not finish.done:
                    t_ = known
                    tw = max(1.0, t_.width)
                    fish_px = t_.left + est.fish * tw
                    left_px, right_px = t_.left + est.bar_left * tw, t_.left + est.bar_right * tw
                    last_fish, last_bar = fish_px, (left_px + right_px) / 2
                    guess = vision.ReelReading(t_, fish_px, int(round(left_px)), int(round(right_px)))
                    aim = est.fish
                    if boss is not None:
                        if smart:
                            boss.push, boss.fall = ctl.model.push, ctl.model.fall
                            ctl.learn = not effect and (run is None or (
                                run.slowed(now) is None and not run.locked(now) and not run.thrown(now)))
                        boss.update(now, raw[0], raw[1], raw[2], self.input.mouse_held,
                                    r.progress if r is not None else None)
                        if dodge:
                            # A warning the macro has learned is marking where an attack will land:
                            # aim the bar just clear of it instead of at the fish, until it is gone.
                            aim = boss.steer_target(now, est.fish, est.bar_left, est.bar_right)
                    if skill is not None:
                        if smart:
                            skill.acc = min(ctl.model.push, ctl.model.fall)
                        aim = skill.steer(now, est.fish, est.bar_left, est.bar_right, aim)
                    if run is not None:
                        aim = run.steer(est.fish, est.bar_left, est.bar_right, aim, now)
                        if smart:
                            ctl.slowed, ctl.calm = run.slowed(now), None if run.leaving else terminus.CALM
                    aim_px = t_.left + aim * tw
                    reversed_ = flip_at is not None and fill >= flip_at     # hold moves the bar left now
                    self.rec.note(aim=aim, reversed=reversed_, beat=ctl.beat if rhythm else None)
                    if charge:
                        since = now - self.input.changed_at
                        ctl.note(skill.read(est.bar_left, est.bar_right) if skill is not None else None,
                                 self.input.mouse_held, since)
                        held = ctl.beat_step(now, aim, est.bar_left, est.bar_right, self.input.mouse_held, since,
                                             acts_at=time.monotonic())
                        if ctl.last is not None and skill is not None:
                            skill.released(ctl.last)
                            log.debug("%s: letting go at %.2f after %.2f s", skill.name.capitalize(), ctl.last, since)
                    elif bell:
                        held = ctl.beat_step(now, aim, est.bar_left, est.bar_right, self.input.mouse_held,
                                             now - self.input.changed_at)
                    elif rhythm:
                        change_at = ctl.next_change(now, aim, est.bar_left, est.bar_right, self.input.mouse_held,
                                                    self.input.changed_at, acts_at=time.monotonic(),
                                                    bar_seen=est.bar_seen)
                        # Due before the next frame can be acted on: wait for the exact moment.
                        held = self.input.mouse_held
                        wait = max(0.0, change_at - time.monotonic())
                        if wait <= (sum(gaps) / len(gaps) if gaps else 1 / fps):
                            time.sleep(wait)
                            waited = wait
                            held = not held
                    elif smart:
                        # Told what the button really did, and that this press comes later than the frame.
                        held = ctl.update(now, aim, est.bar_left, est.bar_right,
                                          held=self.input.mouse_held != reversed_, changed_at=self.input.changed_at,
                                          acts_at=time.monotonic(), bar_seen=est.bar_seen)
                    else:
                        held = pwm.step(ctl.update(aim_px - last_bar, right_px - left_px, now - last_t, last_bar))
                    # held means "push the bar right"; on a reversed rod that is a release.
                    want = held != reversed_
                    if want and r is None and (not self.input.mouse_held or now - last_seen > BLIND_HOLD_S):
                        # The reel is not on screen in this frame. Never press when it can't be seen:
                        # if it has closed, a click there is a cast, and the macro would be casting
                        # and reeling on its own instead of going through the steps.
                        want = False
                    was_held = self.input.mouse_held
                    if run is not None and r is not None and r.bar_found and left_s is not None and run.regrip(
                            now, left_s, right_s, was_held != reversed_, self.input.changed_at,
                            ctl.model.delay if smart else 0.09):
                        want = not was_held     # for one frame; the next one puts it back
                    self.input.set_held(want)
                    if rhythm and self.input.mouse_held != was_held:
                        beats.append((self.input.changed_at - start, left_px <= fish_px <= right_px, fill))
                    if not est.coasting and not effect:
                        watcher.update(now, fish_px, left_px, right_px, held, t_.left, t_.right)
                        if watcher.kind and not kind_applied:
                            kind_applied = True
                            self._use_kind(ctl, watcher.kind, scale)
                self.rec.note(done=finish.done)
                self._view(img, [r], [self.input.mouse_held], guesses=[guess])
                last_t = now
                busy.append(time.monotonic() - now)
                if rhythm:
                    gaps = (gaps + [max(1 / fps, busy[-1] - waited)])[-9:]
                    waited = 0.0
                time.sleep(max(0.0, 1 / fps - (time.monotonic() - now)))
        finally:
            self.input.min_gap = 0.0
            self.input.mouse_up()
            if presser is not None:
                presser.close()
            taps.close()
            self._view(None, [], [], ended=True)
        if skill is not None and skill.summary():
            log.info("This rod's game: %s", skill.summary())
        if bell and ctl.gaps:
            log.info("Bell: %d presses, %.0f%% of them in time", len(ctl.gaps) + 1,
                     100 * sum(0.13 <= g <= 0.42 for g in ctl.gaps) / len(ctl.gaps))
        if len(beats) > 1:
            log.info("Rhythm: %s", rhythm_summary(beats))
        if knives is not None and knives.shown:
            log.info("Soul Judgement: %s", knives.summary())
        reel_s = last_seen - start
        ok, peak = reel_outcome(progress, last_seen)
        boss_reel = boss.finish(time.monotonic()) if boss is not None else None
        fought = boss_reel is not None and boss_reel.is_boss
        if boss_reel is not None:
            log.debug("Reel: %s", boss_reel.speed_text())
            if boss_reel.interactions:
                log.info("Rod interactions this reel: %s",
                         ", ".join(f"{n} {k}" for k, n in boss_reel.interactions.items()))
        if fought:
            log.info("Boss fight (%s): %s", boss_reel.speed_text(), boss_reel.summary())
            for shot in boss_shots:
                self._save_debug("boss attack", shot)
        elif boss_reel is not None and boss_reel.events and boss_reel.verdict == "normal":
            log.info("Effects on the reel (%s) on a fish filling at an ordinary speed (%s): the rod's own "
                     "effects, not a boss", boss_reel.summary(), boss_reel.speed_text())
        if run is not None:
            # Another boss comes by itself: nothing to wait for or to count. What was seen before its attacks
            # is kept under its name, so its next fight can be warned.
            if fought and run.reel_sure and boss is not None:
                try:
                    bosses.book().record(terminus.boss_name(run.reel_boss), boss_reel, ok or beaten, boss.spotter)
                except Exception:  # noqa: BLE001 - boss learning must never stop a run
                    log.exception("Could not note down this boss's attacks")
            self._terminus_reeled(run, ok or beaten, reel_s, last_seen)
            return
        if busy:
            log.debug("Steering: %.0f frames a second, %.0f ms from seeing the reel to pressing (slowest %.0f ms), "
                      "button changed %d times on the fish", looks / max(0.1, now - start), 1000 * sorted(busy)[len(busy) // 2],
                      1000 * max(busy), watcher.toggles)
        log.debug("Progress readings (seconds:percent, ? = not readable): %s", trail.summary())
        if centered:
            how = sum(centered) / len(centered)
            if learner is not None:
                learner.last_centered = how
            log.debug("Fish centered in the bar %.0f%% on average; %d of %d frames read with the rod's learned look",
                      how * 100, by_look, frames)
        if recording:
            learner.end_reel(scale, region[3], *self._rod_ids())
        # "You just caught a ..." only shows for a catch: it settles it, also when the reel ended in a blink.
        if next_reel is not None:
            caught_msg, back = False, None      # a new reel is on screen: not this one coming back
        else:
            caught_msg, back = (False, None) if ok else self._watch_catch_message(grabber, region, scale)
        if back is not None and resumed < REEL_RESUMES:
            # The reel is still on screen: it was only lost for a moment (a flash, the bar's glow).
            # Carry on with it instead of calling the fish lost and casting in the middle of it.
            log.info("Lost sight of the reel for a moment, picking it back up")
            self._reel(grabber, shake_s, back, region, scale, resumed + 1)
            return
        if caught_msg:
            log.info("Caught (the catch message showed, the reel ended at %.0f%%)", peak * 100)
        ok = ok or caught_msg
        if closing:
            self._wait_reel_gone(grabber, region, scale)
        self.tracker.reel_ended(caught=ok)
        self._ended_at = time.monotonic()
        if self.tuner and fought:
            # A boss threw the bar around and took progress on its own: none of that is how this
            # rod plays, so the rod's learned values stay as they were.
            log.info("Learning: this reel was a boss fight, so the rod's settings learned nothing from it")
        elif self.tuner and frames < LEARN_MIN_FRAMES:
            log.debug("Only %d frames of this reel were read: nothing learned from it", frames)
        elif self.tuner:
            if smart:
                note = self.tuner.learn_physics(ctl.model)
                if note:
                    log.info("Learning: %s", note)
            scan = _agreeing_scan(scans)
            if scan:
                self.tuner.save_bar_scan(*scan)
                log.info("Scanned this rod's reel bar: colors %s, %.0f%% of the track", ", ".join(scan[0]), scan[1] * 100)
        log.debug("Progress peaked at %.0f%% near the end; fish inside the bar %d of %d frames",
                  peak * 100, inside, frames)
        if glitches and glitches.skipped_total:
            log.debug("Skipped %d frames where an effect hid the reel", glitches.skipped_total)
        if misreads:
            log.debug("Set aside %d progress readings that dropped to nearly empty while the bar was still "
                      "mid-reel (something drawn over the progress bar)", misreads)
        if follow.rejected_total or follow.fixed_total or follow.coasted_total:
            log.debug("Tracking: ignored %d readings that jumped, rebuilt the bar %d times, steered %d frames "
                      "on the last known positions", follow.rejected_total, follow.fixed_total, follow.coasted_total)
        report = watcher.report() if watcher.frames else None
        if report:
            log.debug("Reel: %s fish (speed %.2f, turns %.1f/s), on the fish %.0f%%, overshoots %d, too slow %d",
                      report.kind, report.fish_speed, report.fish_turns, report.inside_frac * 100,
                      report.overshoots, report.slow)
            if self.tuner and frames >= LEARN_MIN_FRAMES:
                for note in self.tuner.learn_reel(report, ok):
                    log.info("Learning: %s", note)
        self._finish(ok, "" if ok else "fish escaped", reel_s, shake_s, report,
                     centered=sum(centered) / len(centered) if centered else None,
                     boss=(boss_reel, boss.spotter) if boss is not None else None)

    def _judge(self, knives: blackfairy.SoulJudgement, presser: blackfairy.Presser, img, track: vision.Track,
               scale: float, fps: int, fill: float) -> None:
        """One frame of the Black Fairy's knife: presses Space when its line is about to be on the middle."""
        at = time.monotonic()
        wait = knives.update(at, blackfairy.find_knife(img, track, scale), 1 / fps)
        if wait is None:
            return
        presser.press_in(wait - (time.monotonic() - at))
        knives.note_press(at, fill)
        part = blackfairy.cut(img, track, scale)
        if part is not None:
            self._save_debug("soul judgement", part)

    def _special_key(self) -> str:
        """The key the game's Special Action is on."""
        key = str(self._p("skills", "special_key", "space") or "").lower()
        return key if key in skills.SPECIAL_KEYS else "space"

    def _play(self, skill: skills.Skill, taps: skills.Taps, img, track: vision.Track, scale: float, fps: int,
              origin: tuple[int, int]) -> skills.Skill | None:
        """One frame of this rod's own game: presses what it asks for. Returns the game, or None once it
        broke down: a game must never stop the reeling."""
        at = time.monotonic()
        try:
            press = skill.look(skills.View(img, track, scale), at, 1 / fps)
        except Exception:  # noqa: BLE001
            log.exception("This rod's game (%s) is left alone for this reel", skill.name)
            return None
        if press is None:
            return skill
        log.debug("%s: %s", skill.name.capitalize(), press.why)
        if press.key == "click":
            # The left button also steers, so it is let go first and clicks right here, not on the side.
            self.input.mouse_up()
            self.input.click_at(int(round(origin[0] + press.at[0])), int(round(origin[1] + press.at[1])))
            return skill
        key = "right click" if press.key == "right" else self._special_key()
        send = self.input.tap_right if key == "right click" else (lambda: self.input.tap_key(key))
        taps.at(press.wait - (time.monotonic() - at), send)
        return skill

    def _music(self, grabber: Grabber, shake_s: float, region: list[int], scale: float, resumed: int = 0) -> None:
        """Tranquility: no reel bar but four lanes of falling notes, each with its own key."""
        self._go(MacroState.REELING)
        keys = musicgame.clean_keys(str(self._p("skills", "music_keys", musicgame.DEFAULT_KEYS) or ""))
        log.info("Tranquility's music game: playing it with the keys %s", " ".join(keys.upper()))
        timeout = self._p("reel", "timeout_s", 45)
        fps = max(60, min(144, self._p("detection", "fps", 60)))        # every note is timed: never fewer
        player, taps = musicgame.Player(), skills.Taps()
        # Only the lanes are captured, which keeps it fast.
        x0, x1, y0, y1 = musicgame.PART
        left = region[0] + region[2] / 2 + (x0 - 960) * scale
        area = [int(round(left)), region[1] + int(round(y0 * scale)), int(round((x1 - x0) * scale)),
                min(int(round((y1 - y0) * scale)), region[3] - int(round(y0 * scale)))]
        size = (x1 - x0, y1 - y0)
        progress: list[tuple[float, float]] = []
        start = last_seen = time.monotonic()
        frames = 0
        self.input.mouse_up()
        try:
            while True:
                self._check()
                now = time.monotonic()
                if now - start > max(timeout, MUSIC_LONGEST_S):
                    self._finish(False, "reel timeout", now - start, shake_s)
                    return
                img = grabber.grab(area)
                now = time.monotonic()
                self._last_frame = img
                part = musicgame.fit(img, size)
                if musicgame.is_open(part):
                    last_seen = now
                elif now - last_seen >= REEL_GONE_S:
                    break
                fill = musicgame.read_progress(part)
                if fill is not None and now - last_seen < 0.05:
                    progress.append((now, fill))
                for hit in player.update(now, part, 1 / fps) if now - last_seen < 0.3 else ():
                    taps.at(hit.wait - (time.monotonic() - now), lambda k=keys[hit.lane]: self.input.tap_key(k))
                frames += 1
                if frames % (fps // 2) == 0:
                    self.activity.emit()
                time.sleep(max(0.0, 1 / fps - (time.monotonic() - now)))
        finally:
            taps.close()
        log.info("Music game over: %d notes played, notes fell at %.0f px a second", player.hits, player.speed or 0)
        ok, peak = reel_outcome(progress, last_seen)
        if not ok:
            ok, back = self._watch_catch_message(grabber, region, scale)
            if back is not None and resumed < REEL_RESUMES:
                log.info("Lost sight of the music game for a moment, picking it back up")
                self._reel(grabber, shake_s, back, region, scale, resumed + 1)
                return
        log.debug("The music game's progress peaked at %.0f%% near the end", peak * 100)
        self.tracker.reel_ended(caught=ok)
        self._ended_at = time.monotonic()
        self._finish(ok, "" if ok else "fish escaped", last_seen - start, shake_s, None)

    def _boss_watcher(self) -> bosses.BossWatcher | None:
        """Watches this reel for a boss fish's attacks (Fishing setup > Boss fights), or None when
        that is switched off."""
        if not self._p("bosses", "learn", True):
            return None
        try:
            book = bosses.book()
            rod = self._p("rod", "name", "") or "?"
            try:
                speed = rods.combine_profile(self.profile.get("rod", {})).progress_speed / 100.0
            except Exception:  # noqa: BLE001 - an unknown rod is +0%
                speed = 0.0
            # What this rod draws around its own reel: seen on its ordinary reels, and its wiki bar picture.
            own = book.rod_looks(rod) + bosses.wiki_rod_looks(rod) + interactions.looks(rod)
            return bosses.BossWatcher(bosses.WarningSpotter(book.warnings(), own),
                                      rod_speed=speed, fill_k=book.rod_rate(rod),
                                      interactions=interactions.for_rod(rod))
        except Exception:  # noqa: BLE001 - boss learning must never stop fishing
            log.exception("Could not start watching for boss attacks")
            return None

    def _record_boss(self, fish: str | None, caught: bool) -> None:
        """Puts the last reel's boss fight (if it was one) in the book under its fish."""
        with self._settle_lock:
            pending, self._pending_boss = self._pending_boss, None
        if pending is None:
            return
        reel, spotter = pending
        if fish and not catchinfo.known(fish):
            fish = None                 # a misread name would add a "boss" that doesn't exist
        try:
            book = bosses.book()
            listed = bool(fish) and bosses.boss_for_fish(fish) is not None
            if reel.verdict == "normal":
                fight = False         # filled at an ordinary fish's speed: never a boss
            elif fish:
                # The name is sure: a boss on the wiki's list (any reel too short to measure, too),
                # and any other fish is not one, however slow (a Manatee is slow, not a boss).
                fight = listed
                if not listed and reel.slow:
                    log.info("%s filled slowly (%s) but is no boss: not a boss fight", fish, reel.speed_text())
            else:
                fight = reel.is_boss  # no name: a boss's speed and its attacks
            if fight:
                name = book.record(fish, reel, caught, spotter)
                log.info("Learned from the boss fight with %s: %s", name, reel.summary())
            else:
                if spotter is not None and spotter.known:
                    book.note_known(spotter)
                book.note_rod(self._p("rod", "name", "") or "?", reel)
        except Exception:  # noqa: BLE001 - boss learning must never stop fishing
            log.exception("Could not save what was learned from the boss fight")

    def _reel_dual(self, grabber: Grabber, shake_s: float, first: vision.ReelReading,
                   region: list[int], scale: float) -> None:
        """Bellona's Waraxe: two reels side by side, the left one played with the left mouse button and
        the right one with the right. The fish counts as caught once both are reeled in."""
        self._go(MacroState.REELING)
        tol, _shake_color, fish_color = self._colors()
        timeout = self._p("reel", "timeout_s", 45)
        fps = max(15, min(144, self._p("detection", "fps", 60)))
        params = self.tuner.reel_params(None) if self.tuner else {
            "sensitivity": self._p("reel", "sensitivity", 0.5), "prediction": self._p("reel", "prediction", 0.2),
            "dead_zone_px": self._p("reel", "dead_zone_px", 8)}
        learned = self.tuner.bar_model() if self.tuner else BarModel()
        ctls = []
        for _ in range(2):
            ctl = SmartController(BarModel(learned.push, learned.fall, learned.delay))
            _set_smart(ctl, params, first.track.width)
            ctls.append(ctl)
        presses = (self.input.set_held, self.input.set_right)
        finish = (FinishLine(), FinishLine())
        progress: tuple[list, list] = ([], [])
        seen = [None, None]                         # when each reel was last on screen
        closed = [False, False]                     # that reel was reeled in and has closed
        hint = self.tuner.bar_colors() if self.tuner else []
        log.info("Bellona's Waraxe: playing both reels (left and right mouse)")
        # Capture only the rows around the reels, the full width.
        t = first.track
        top = region[1] + max(0, t.top - int(220 * scale))
        roi = [region[0], top, region[2], min(region[1] + region[3], region[1] + t.bottom + int(140 * scale)) - top]
        known = self._dual_known(grabber, first, region, scale, fish_color, tol, roi[1] - region[1])
        start = last_seen = time.monotonic()
        frames = 0
        try:
            while True:
                self._check()
                now = time.monotonic()
                if now - start > timeout:
                    self.input.release_all()
                    self._finish(False, "reel timeout", now - start, shake_s)
                    return
                img = grabber.grab(roi)
                self._last_frame = img
                if self._reel_over(img, (roi[0] - region[0], roi[1] - region[1]), region, scale):
                    self.input.release_all()
                    log.debug("The hotbar is back %.1f s in: both reels are over, no more clicks", now - start)
                    break
                readings = list(vision.find_dual_reels(img, fish_color, tol, scale, tuple(known), hint,
                                                      rows=(roi[1] - region[1], region[3])))
                for i in range(2):
                    if closed[i]:
                        # That reel is over (each closes on its own): whatever is read in its
                        # spot now is the scene, such as the "+20% Lure" note behind it.
                        readings[i] = None
                    elif readings[i] is None and finish[i].full and seen[i] is not None \
                            and now - seen[i] >= REEL_GONE_S:
                        closed[i] = True                # reeled in, then gone: that one is caught
                if readings[0] is None and readings[1] is None:
                    self.input.release_all()
                    if now - last_seen >= REEL_GONE_S or all(closed):
                        break
                else:
                    last_seen = now
                    frames += 1
                for i, r in enumerate(readings):
                    if r is None:
                        presses[i](False)
                        continue
                    seen[i] = now
                    known[i] = r.track
                    progress[i].append((now, 1.0 if r.progress is None else r.progress))
                    if finish[i].update(r.progress, now) or not r.bar_found:
                        presses[i](False)
                        continue
                    tw = max(1.0, r.track.width)
                    presses[i](ctls[i].update(now, (r.fish_x - r.track.left) / tw, (r.bar_left - r.track.left) / tw,
                                              (r.bar_right - r.track.left) / tw,
                                              held=(self.input.mouse_held, self.input.right_held)[i],
                                              acts_at=time.monotonic()))
                self._view(img, list(readings), [self.input.mouse_held, self.input.right_held])
                if frames and frames % max(1, fps // 2) == 0:
                    self.activity.emit()
                time.sleep(max(0.0, 1 / fps - (time.monotonic() - now)))
        finally:
            self.input.release_all()
            self._view(None, [], [], ended=True)
        reel_s = last_seen - start
        sides = [reel_outcome(progress[i], seen[i]) if seen[i] else (False, 0.0) for i in range(2)]
        ok = sides[0][0] and sides[1][0]
        log.debug("Waraxe reels ended: left %.0f%%, right %.0f%%", sides[0][1] * 100, sides[1][1] * 100)
        if not ok and self._watch_catch_message(grabber, region, scale)[0]:
            log.info("Caught (the catch message showed)")
            ok = True
        self.tracker.reel_ended(caught=ok)
        self._ended_at = time.monotonic()
        self._finish(ok, "" if ok else "fish escaped", reel_s, shake_s, None)

    def _dual_known(self, grabber: Grabber, first: vision.ReelReading, region: list[int], scale: float,
                    fish_color: str, tol: int, dy: int) -> list:
        """Where both Waraxe tracks are, in the reel strip's coordinates (`dy` rows below the
        window's top), to start the reel with. The strip is too short for a reel to be found in
        it from scratch (a track that high up in a picture is not taken for a reel), so without
        this a reel that wasn't found first was never found at all: it was left unplayed while
        the other was reeled in. A reel not on screen yet gets the other one's spot mirrored
        (the two sit mirrored about the middle of the window)."""
        img, _region, _scale = self._frame(grabber)
        found = list(vision.find_dual_reels(img, fish_color, tol, scale))
        tracks = [r.track if r is not None else None for r in found]
        if tracks[0] is None and tracks[1] is None:
            # The reel that started this one: on its own side.
            mid = (first.track.left + first.track.right) / 2
            tracks[0 if mid < region[2] / 2 else 1] = first.track
        for i in range(2):
            if tracks[i] is None and tracks[1 - i] is not None:
                tracks[i] = vision.mirror_track(tracks[1 - i], region[2])
        log.debug("Waraxe reels start at: left %s, right %s (found %s, %s)",
                  tracks[0] and (tracks[0].left, tracks[0].top), tracks[1] and (tracks[1].left, tracks[1].top),
                  found[0] is not None, found[1] is not None)
        return [None if t is None else vision.Track(t.top - dy, t.bottom - dy, t.left, t.right, t.solid)
                for t in tracks]

    def _wait_reel_gone(self, grabber: Grabber, region: list[int], scale: float) -> None:
        """After a catch, waits (pressing nothing) until the closing reel has slid out of view, so
        the next step doesn't take it for a reel still on screen and "play" it: that counted the
        catch twice, could cast with the clicks, and taught the rod from a reel sliding away."""
        tol, _shake_color, fish_color = self._colors()
        end = time.monotonic() + CLOSE_WAIT_S
        gone_since = None
        while time.monotonic() < end:
            self._check()
            img = grabber.grab(region)
            if self._find_reel(img, fish_color, tol, scale, region) is None:
                gone_since = gone_since or time.monotonic()
                if time.monotonic() - gone_since >= 0.15:
                    return
            else:
                gone_since = None
            self._sleep(0.03)
        log.debug("The finished reel was still on screen after %.1f s", CLOSE_WAIT_S)

    def _watch_catch_message(self, grabber: Grabber, region: list[int],
                             scale: float) -> tuple[bool, vision.ReelReading | None]:
        """Looks for the catch message for a moment after a reel ends. Returns (caught, reel): reel
        is set if the reel turns out to be still on screen."""
        tol, _shake_color, fish_color = self._colors()
        end = time.monotonic() + CATCH_LOOK_S
        while time.monotonic() < end:
            self._check()
            img = grabber.grab(region)
            if vision.find_catch_message(img, scale) and not self._message_owed():
                return True, None
            reel = self._find_reel(img, fish_color, tol, scale, region)
            if reel is not None:
                return False, reel
            self._sleep(0.05)
        return False, None

    def _use_kind(self, ctl, kind: str, scale: float) -> None:
        """Switches to the reel values learned for this kind of fish."""
        if not self.tuner:
            return
        p = self.tuner.reel_params(kind)
        if isinstance(ctl, SmartController):
            _set_smart(ctl, p, None)
            log.debug("This looks like a %s fish: gain %.2f, look ahead %.2f s", kind, ctl.gain, ctl.lookahead)
            return
        ctl.sensitivity, ctl.prediction, ctl.dead_zone = p["sensitivity"], p["prediction"], p["dead_zone_px"] * scale
        log.debug("This looks like a %s fish: sensitivity %.2f, prediction %.2f, dead zone %.0f px",
                  kind, p["sensitivity"], p["prediction"], p["dead_zone_px"])

    def _namer(self) -> catchinfo.CatchNamer | None:
        """Starts reading the catch's name in the background, or None when names aren't read here."""
        if not self._p("learning", "read_fish_names", True) or self._where is None:
            return None
        if self._reader is None:
            self._reader = catchinfo.Reader()
        if not self._reader.available:
            return None
        region, scale = self._where
        # Each namer gets its own OCR engine and screen grabber: it runs on its own thread.
        return catchinfo.CatchNamer(catchinfo.Reader(), region, scale, self._last_catch_key, READ_NAME_S,
                                    make_grabber=Grabber).start()

    def _message_owed(self) -> bool:
        """The last catch's message hasn't been seen yet (its namer is still looking for it)."""
        p = self._pending
        return p is not None and not p[1].done and not p[1].found_message

    def _settle(self, force: bool = False) -> None:
        """Sends the catch waiting for its name once the name is read (or the namer gave up). force:
        send it now with whatever was read so far."""
        with self._settle_lock:
            p = self._pending
            if p is None or (not force and not p[1].done):
                return
            self._pending = None
            rec, namer = p
            report, self._pending_report = self._pending_report, None
        named = namer.finish(wait_s=1.0 if force else 0.0)
        self._record_boss(named.name or None, True)
        if named.name:
            rec.fish, rec.kg = named.name, named.kg
            if named.key:
                self._last_catch_key = named.key
            weight = f" ({named.kg:g} kg)" if named.kg else ""
            how = "" if named.source == "message" else ", from the catch reveal, no weight"
            log.info("Caught: %s%s%s", named.name, weight, how)
            if self.tuner and worth.identify(named.name) is not None:
                # Only real fish: a misread message ("Big Früen Chr7Qfiiä'SEé Trout") would add a new
                # entry to the rod's learned file each time, and an overnight run made it huge.
                try:
                    self.tuner.record_fish(rec.fish, rec.kg, True, report)
                except Exception:  # noqa: BLE001 - a name must never stop fishing
                    log.exception("Could not save the fish to the rod's stats")
        else:
            log.debug("Could not read the catch message%s",
                      (": OCR saw " + " / ".join(repr(t[:90]) for t in named.raw[:6])) if named.raw else "")
        self.catch_finished.emit(rec)

    # ------------------------------------------------------------ calibration samples
    def _sample_shake(self, img, box: vision.Box, scale: float = 1.0) -> None:
        if not (self.tuner and self.tuner.calibrating):
            return
        if self.cast_learner is not None and self.cast_learner.record_shake(img, box, scale):
            self.calibration_progress.emit(self.cast_learner.info())
        color = vision.disk_color(img, box)
        if color is not None:
            self.tuner.sample("detection.shake_button_color", color)

    def _sample_fish(self, img, r: vision.ReelReading) -> None:
        if not (self.tuner and self.tuner.calibrating) or r.fish_x is None:
            return
        color = vision.fish_line_color(img, r.track, r.fish_x)
        if color is not None:
            self.tuner.sample("detection.fish_line_color", color)

    def _finish(self, ok: bool, reason: str, reel_s: float, shake_s: float,
                report: ReelReport | None = None, centered: float | None = None,
                boss: tuple[bosses.BossReel, bosses.WarningSpotter | None] | None = None) -> None:
        if self._terminus_run is not None:
            self._terminus_reeled(self._terminus_run, ok, reel_s)
            return
        recorded = self.rec.end_reel(ok, reason)
        self._settle(force=True)              # the catch before this one goes first
        self._rod_ok()                        # a bite came, so the rod is in hand
        if ok and self._power_catches is not None:
            self._power_catches += 1
        if ok:
            log.info("Reel complete, fish caught (%.1f s)", reel_s)
        else:
            log.warning("Catch failed: %s", reason)
            if not recorded:                  # a reel's recording shows more than one picture can
                self._save_debug(reason)
        rec = CatchRecord(
            time.time(), ok, reel_s=reel_s, shake_s=shake_s, reason=reason,
            kind=report.kind if report else "", mistakes=report.mistakes if report else {}, centered=centered)
        namer = self._namer() if ok else None
        with self._settle_lock:
            self._pending_boss = boss
        if namer is None:
            # No name coming (got away, or names aren't read): the boss goes in the book as it is.
            self._record_boss(None, ok)
            self.catch_finished.emit(rec)
        else:
            # Fishing goes on while the name is read; the catch is sent when it is (see _settle).
            with self._settle_lock:
                self._pending, self._pending_report = (rec, namer), report
        self._go(MacroState.CAUGHT if ok else MacroState.FAILED)

    def _save_debug(self, reason: str, img=None) -> None:
        """Saves a picture for finding problems, when Save debug screenshots is on. The PNG is made and
        written on a helper thread, so a shot taken as a reel starts never delays the first presses."""
        if not self._p("detection", "debug_screenshots", False):
            return
        img = self._last_frame if img is None else img
        if img is None:
            return
        name = f"{datetime.now():%Y%m%d-%H%M%S}-{reason.replace(' ', '-')}.png"
        _shot_writer().put(name, img)


class _ShotWriter:
    """Writes debug screenshots one at a time on a helper thread. If the disk falls behind, new shots
    are skipped (a few waiting at most) rather than piling up in memory."""

    MAX_WAITING = 4

    def __init__(self):
        import queue
        self._q: queue.Queue = queue.Queue(self.MAX_WAITING)
        self._thread = threading.Thread(target=self._run, name="debug-shots", daemon=True)
        self._thread.start()

    def put(self, name: str, img) -> bool:
        import queue
        try:
            self._q.put_nowait((name, img.copy()))
            return True
        except queue.Full:
            log.debug("Skipped a debug screenshot (%s): still saving the last ones", name)
            return False

    def join(self) -> None:
        """Waits until every waiting shot is written (for tests)."""
        self._q.join()

    def _run(self) -> None:
        import cv2
        while True:
            name, img = self._q.get()
            try:
                folder = paths.debug_dir()
                folder.mkdir(parents=True, exist_ok=True)
                ok, data = cv2.imencode(".png", img)
                if ok:
                    (folder / name).write_bytes(data.tobytes())
                    log.info("Saved a debug screenshot: %s", name)
            except (OSError, cv2.error) as exc:
                log.warning("Could not save a debug screenshot: %s", exc)
            finally:
                self._q.task_done()


_writer: _ShotWriter | None = None
_writer_lock = threading.Lock()


def _shot_writer() -> _ShotWriter:
    global _writer
    with _writer_lock:
        if _writer is None:
            _writer = _ShotWriter()
        return _writer
