"""The real engine's loop, run against a scripted fake screen and a fake mouse."""
import time

import cv2
import numpy as np

from fisch_macro.core import live_engine, win32
from fisch_macro.core.state import MacroState

FISH = (0x5B, 0x4B, 0x43)


def frame(kind, fish_x=500):
    img = np.zeros((860, 1000, 3), np.uint8)
    img[:] = (120, 80, 30)
    if kind == "shake":
        cv2.circle(img, (300, 200), 50, (255, 255, 255), -1)
    elif kind == "reel":
        cv2.rectangle(img, (400, 745), (634, 775), (240, 240, 240), -1)
        cv2.rectangle(img, (fish_x - 10, 748), (fish_x + 10, 772), FISH, -1)
    return img


class FakeGrabber:
    script: list = []

    def __init__(self):
        self.t0 = time.monotonic()

    def grab(self, region):
        t = time.monotonic() - self.t0
        for until, kind in self.script:
            if t < until:
                return frame(kind)
        return frame("none")

    def close(self):
        pass


class FakeInput:
    def __init__(self, guard):
        self.guard = guard
        self.events = []
        self.mouse_held = False

    def mouse_down(self):
        if self.guard():
            self.mouse_held = True
            self.events.append("down")
        return self.mouse_held

    def mouse_up(self):
        if self.mouse_held:
            self.events.append("up")
        self.mouse_held = False

    def set_held(self, hold):
        self.mouse_down() if hold else self.mouse_up()

    def click_at(self, x, y, press_ms=25):
        if not self.guard():
            return False
        self.events.append(("click", x, y))
        return True

    def tap_key(self, name, press_ms=30):
        if not self.guard():
            return False
        self.events.append(("key", name))
        return True

    def release_all(self):
        self.mouse_up()


PROFILE = {
    "casting": {"hold_ms": 50, "jitter_ms": 0, "delay_before_ms": 0, "max_wait_s": 5},
    "shake": {"mode": "click", "scan_interval_ms": 20, "click_delay_ms": 0, "timeout_s": 3},
    "reel": {"controller": "proportional", "sensitivity": 0.5, "prediction": 0.2, "dead_zone_px": 8, "timeout_s": 5},
    "detection": {"resolution": "1920x1080", "custom_width": 1920, "custom_height": 1080, "display_scale": "100",
                  "region": [460, 140, 1000, 860], "follow_window": False, "shake_color": "#FFFFFF",
                  "bar_color": "#F0F0F0", "fish_color": "#434B5B", "tolerance": 20, "fps": 60,
                  "debug_screenshots": False},
}


def run_engine(monkeypatch, script, focused=True, seconds=3.0):
    from PySide6.QtWidgets import QApplication
    app = QApplication.instance() or QApplication([])
    monkeypatch.setattr(win32, "foreground_roblox", lambda: 1 if focused else None)
    FakeGrabber.script = script
    monkeypatch.setattr(live_engine, "Grabber", FakeGrabber)
    eng = live_engine.LiveEngine()
    eng.input = FakeInput(eng._may_send)
    catches, states = [], []
    eng.catch_finished.connect(catches.append)
    eng.state_changed.connect(states.append)
    eng.configure(PROFILE)
    eng.start()
    end = time.monotonic() + seconds
    while time.monotonic() < end and not catches:
        app.processEvents()
        time.sleep(0.02)
    eng.stop()
    app.processEvents()
    return eng, catches, states


def test_full_catch(monkeypatch):
    eng, catches, states = run_engine(monkeypatch, [(0.3, "none"), (0.6, "shake"), (1.4, "reel")])
    assert catches and catches[0].ok
    assert states[:4] == [MacroState.CASTING, MacroState.WAITING, MacroState.SHAKING, MacroState.REELING]
    clicks = [e for e in eng.input.events if e[0] == "click"]
    assert clicks and clicks[0][1:] == (460 + 300, 140 + 200)   # screen position = region origin + button
    assert eng.input.events[0] == "down"                         # the cast
    assert not eng.input.mouse_held                              # always let go at the end


def test_no_input_without_roblox_focus(monkeypatch):
    eng, catches, _ = run_engine(monkeypatch, [(5, "shake")], focused=False, seconds=0.8)
    assert eng.input.events == []
    assert catches == []


def test_shake_timeout_counts_as_failed(monkeypatch):
    prof = dict(PROFILE, shake=dict(PROFILE["shake"], timeout_s=1))
    monkeypatch.setitem(globals(), "PROFILE", prof)
    _eng, catches, _ = run_engine(monkeypatch, [(0.2, "none"), (10, "shake")], seconds=3)
    assert catches and not catches[0].ok and catches[0].reason == "shake timeout"
