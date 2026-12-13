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
import random
import threading
import time
from datetime import datetime

from fisch_macro import paths
from fisch_macro.core import vision, win32
from fisch_macro.core.capture import Grabber, watch_region
from fisch_macro.core.engine import FishingEngine
from fisch_macro.core.reel import Pwm, ReelController
from fisch_macro.core.state import MacroState
from fisch_macro.core.stats import CatchRecord

log = logging.getLogger("fisch_macro")

# How long the reel minigame must be gone before the catch counts as over.
REEL_GONE_S = 0.6
# How long to wait before trying again after a pause or focus loss.
FOCUS_POLL_S = 0.25


class _Stopped(Exception):
    """The session was stopped."""


class _Interrupted(Exception):
    """Paused, on a break or Roblox lost focus: start the cycle over afterwards."""


class LiveEngine(FishingEngine):
    demo = False

    def __init__(self, parent=None):
        super().__init__(parent)
        self.profile: dict = {}
        self._thread: threading.Thread | None = None
        self._stop = threading.Event()
        self._paused = threading.Event()
        self._running = threading.Event()
        self.input = win32.Input(self._may_send)
        self._last_frame = None
        self._focus_reported = False

    # ------------------------------------------------------------ controls
    def start(self) -> None:
        if not win32.IS_WINDOWS:
            log.warning("Real fishing only works on Windows. Switch to Demo in Settings to try the app.")
        self._stop.clear()
        self._paused.clear()
        self._running.set()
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

    def pause(self) -> None:
        self._paused.set()
        self.input.release_all()

    def resume(self) -> None:
        self._paused.clear()
        self._focus_reported = False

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
        if self._stop.is_set():
            raise _Stopped
        if self._paused.is_set():
            raise _Interrupted
        if win32.foreground_roblox() is None:
            self.input.release_all()
            if not self._focus_reported:
                self._focus_reported = True
                log.warning("Roblox is not the focused window, so no input is sent.")
                self.focus_lost.emit()
            raise _Interrupted
        self._focus_reported = False

    def _sleep(self, seconds: float) -> None:
        end = time.monotonic() + max(0.0, seconds)
        while True:
            self._check()
            left = end - time.monotonic()
            if left <= 0:
                return
            time.sleep(min(left, 0.02))

    def _go(self, state: MacroState) -> None:
        self.state_changed.emit(state)

    # ------------------------------------------------------------ main loop
    def _run(self) -> None:
        grabber = None
        try:
            grabber = Grabber()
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
                    time.sleep(FOCUS_POLL_S)
        except _Stopped:
            pass
        except Exception:  # never leave the mouse held because of a bug
            log.exception("The fishing loop hit an error and stopped")
        finally:
            self.input.release_all()
            if grabber:
                grabber.close()

    def _frame(self, grabber: Grabber):
        region, scale = watch_region(self._get)
        img = grabber.grab(region)
        self._last_frame = img
        return img, region, scale

    def _cycle(self, grabber: Grabber, first: bool) -> None:
        tol = self._p("detection", "tolerance", 20)
        shake_color = self._p("detection", "shake_color", "#FFFFFF")
        bar_color = self._p("detection", "bar_color", "#F0F0F0")
        fish_color = self._p("detection", "fish_color", "#434B5B")

        # If a reel or shake is already on screen (for example after a resume), pick it up there.
        img, region, scale = self._frame(grabber)
        if vision.find_reel(img, bar_color, fish_color, tol, scale):
            self._reel(grabber, 0.0)
            return

        # ---- cast
        self._go(MacroState.CASTING)
        if not first:
            self._sleep(self._jitter(self._p("casting", "delay_before_ms", 1500)) / 1000)
        self._check()
        hold = self._jitter(self._p("casting", "hold_ms", 900))
        if not self.input.mouse_down():
            raise _Interrupted
        try:
            self._sleep(hold / 1000)
        finally:
            self.input.mouse_up()
        log.info("Cast (held %d ms)", hold)
        self.activity.emit()

        # ---- wait for a bite: the first shake button (or the reel bar) means a fish bit
        self._go(MacroState.WAITING)
        max_wait = self._p("casting", "max_wait_s", 60)
        scan = self._p("shake", "scan_interval_ms", 50) / 1000
        start = time.monotonic()
        bitten = False
        while time.monotonic() - start < max_wait:
            self._check()
            img, region, scale = self._frame(grabber)
            if vision.find_shake_buttons(img, shake_color, tol, scale) or \
                    vision.find_reel(img, bar_color, fish_color, tol, scale):
                bitten = True
                break
            self._sleep(scan)
        if not bitten:
            log.info("No bite after %d s, casting again", max_wait)
            self.activity.emit()
            return

        # ---- shake
        log.info("Bite detected, shaking")
        self.activity.emit()
        shake_s, ok = self._shake(grabber)
        if not ok:
            self._finish(False, "shake timeout", 0.0, shake_s)
            return

        # ---- reel
        self._reel(grabber, shake_s)

    def _shake(self, grabber: Grabber) -> tuple[float, bool]:
        self._go(MacroState.SHAKING)
        tol = self._p("detection", "tolerance", 20)
        shake_color = self._p("detection", "shake_color", "#FFFFFF")
        bar_color = self._p("detection", "bar_color", "#F0F0F0")
        fish_color = self._p("detection", "fish_color", "#434B5B")
        timeout = self._p("shake", "timeout_s", 15)
        scan = self._p("shake", "scan_interval_ms", 50) / 1000
        delay = self._p("shake", "click_delay_ms", 30) / 1000
        nav = self._p("shake", "mode", "click") == "navigation"
        start = time.monotonic()
        clicks = 0
        last_click: tuple[int, int] | None = None
        nav_on = False
        try:
            if nav:
                self.input.tap_key("backslash")   # turn on Roblox UI navigation
                nav_on = True
            while time.monotonic() - start < timeout:
                self._check()
                img, region, scale = self._frame(grabber)
                if vision.find_reel(img, bar_color, fish_color, tol, scale):
                    log.info("Shake done (%d %s)", clicks, "presses" if nav else "clicks")
                    return time.monotonic() - start, True
                buttons = vision.find_shake_buttons(img, shake_color, tol, scale)
                if buttons:
                    self._sleep(delay)
                    if nav:
                        sent = self.input.tap_key("enter")
                    else:
                        cx, cy = buttons[0].center
                        point = (region[0] + cx, region[1] + cy)
                        # The same button a moment later is usually the old one fading out; skip it once.
                        if last_click and abs(point[0] - last_click[0]) < 8 and abs(point[1] - last_click[1]) < 8:
                            last_click = None
                            self._sleep(scan)
                            continue
                        sent = self.input.click_at(*point)
                        last_click = point
                    if sent:
                        clicks += 1
                        self.activity.emit()
                self._sleep(scan)
        finally:
            if nav_on:
                self.input.tap_key("backslash")   # turn UI navigation back off
        log.debug("Shake gave up after %d clicks", clicks)
        return time.monotonic() - start, False

    def _reel(self, grabber: Grabber, shake_s: float) -> None:
        self._go(MacroState.REELING)
        tol = self._p("detection", "tolerance", 20)
        bar_color = self._p("detection", "bar_color", "#F0F0F0")
        fish_color = self._p("detection", "fish_color", "#434B5B")
        timeout = self._p("reel", "timeout_s", 45)
        fps = max(15, min(144, self._p("detection", "fps", 60)))
        _region, scale = watch_region(self._get)
        ctl = ReelController(self._p("reel", "controller", "proportional"), self._p("reel", "sensitivity", 0.5),
                             self._p("reel", "prediction", 0.2), self._p("reel", "dead_zone_px", 8), scale)
        pwm = Pwm()
        start = last_seen = last_t = time.monotonic()
        frames = inside = 0
        try:
            while True:
                self._check()
                now = time.monotonic()
                if now - start > timeout:
                    self.input.mouse_up()
                    self._finish(False, "reel timeout", now - start, shake_s)
                    return
                img, _region, _scale = self._frame(grabber)
                r = vision.find_reel(img, bar_color, fish_color, tol, scale)
                if r is None:
                    self.input.mouse_up()
                    if now - last_seen >= REEL_GONE_S:
                        break
                else:
                    last_seen = now
                    if r.bar_found:
                        frames += 1
                        inside += r.fish_inside
                        amount = ctl.update(r.error(), r.bar_width, now - last_t, r.bar_center)
                        self.input.set_held(pwm.step(amount))
                    if frames % max(1, fps // 2) == 0:
                        self.activity.emit()
                last_t = now
                time.sleep(max(0.0, 1 / fps - (time.monotonic() - now)))
        finally:
            self.input.mouse_up()
        reel_s = last_seen - start
        # The game fills progress while the fish is in your bar and drains it otherwise, so a reel
        # that kept the fish inside most of the time almost always ends in a catch.
        share = inside / frames if frames else 0.0
        ok = frames > 0 and share >= 0.5
        log.debug("Fish was inside the bar %.0f%% of the time", share * 100)
        self._finish(ok, "" if ok else "fish escaped", reel_s, shake_s)

    def _finish(self, ok: bool, reason: str, reel_s: float, shake_s: float) -> None:
        if ok:
            log.info("Reel complete, fish caught (%.1f s)", reel_s)
        else:
            log.warning("Catch failed: %s", reason)
            if self._p("detection", "debug_screenshots", False):
                self._save_debug(reason)
        self.catch_finished.emit(CatchRecord(time.time(), ok, reel_s=reel_s, shake_s=shake_s, reason=reason))
        self._go(MacroState.CAUGHT if ok else MacroState.FAILED)

    def _save_debug(self, reason: str) -> None:
        img = self._last_frame
        if img is None:
            return
        try:
            import cv2
            folder = paths.debug_dir()
            folder.mkdir(parents=True, exist_ok=True)
            name = f"{datetime.now():%Y%m%d-%H%M%S}-{reason.replace(' ', '-')}.png"
            ok, data = cv2.imencode(".png", img)
            if ok:
                (folder / name).write_bytes(data.tobytes())
                log.info("Saved a debug screenshot: %s", name)
        except OSError as exc:
            log.warning("Could not save a debug screenshot: %s", exc)
