"""The real engine's loop, run against a scripted fake screen and a fake mouse.

The scripts are timed, and GitHub's test machine is sometimes so slow that the macro reads too few frames
of a reel to do what a test expects. There (or with TEST_CLOCK_STRETCH set) every second of these tests
takes longer in real time, for the script and the engine alike, so a slow machine keeps up.
"""
import functools
import math
import os
import time

import cv2
import fakegame as fg
import hardscenes as hs
import pytest
from fisch_macro.core import live_engine, win32
from fisch_macro.core.state import MacroState
from fisch_macro.core.trackview import VIEW_FPS


STRETCH = float(os.environ.get("TEST_CLOCK_STRETCH") or (2 if os.environ.get("CI") else 1))


@pytest.fixture(autouse=True)
def slow_clock(monkeypatch):
    """time.monotonic and time.sleep run STRETCH times slower than real time."""
    if STRETCH != 1:
        now, sleep = time.monotonic, time.sleep
        t0 = now()
        monkeypatch.setattr(time, "monotonic", lambda: t0 + (now() - t0) / STRETCH)
        monkeypatch.setattr(time, "sleep", lambda s: sleep(s * STRETCH))


@functools.lru_cache(maxsize=32)
def frame(kind):
    img = fg.castbound_scene() if kind.startswith("cb_") else fg.scene()
    if kind == "cb_chase":                      # Castbound: the sword far right of the bar
        fg.castbound_reel(img, 600, 1250, progress=0.5)
    elif kind == "cb_full":
        fg.castbound_reel(img, 800, 1000, progress=1.0)
    elif kind == "shake":
        fg.shake_button(img, 300, 200)
    elif kind == "reel":
        fg.reel(img, 851, 960, progress=0.6)
    elif kind == "reel_done":
        fg.reel(img, 851, 960, progress=1.0)
    elif kind == "reel_chase":                  # fish far right of the bar: the macro must push right
        fg.reel(img, 600, 1240, progress=0.6)
    elif kind == "reel_chase_95":
        fg.reel(img, 600, 1240, progress=0.95)
    elif kind == "reel_chase_full":
        fg.reel(img, 600, 1240, progress=1.0)
    elif kind == "wx_a":                         # Waraxe: left fish right of its bar, right fish left of its bar
        fg.waraxe_reels(img, (50, 700), (350, 100), (0.5, 0.5))
    elif kind == "wx_b":                         # ... and the other way round
        fg.waraxe_reels(img, (350, 100), (50, 700), (0.6, 0.6))
    elif kind == "wx_full":
        fg.waraxe_reels(img, (200, 390), (200, 390), (1.0, 1.0))
    elif kind.startswith("wx:"):                 # wx:<track top>:<sides LR>:<left fill>:<right fill>
        _, top, sides, lp, rp = kind.split(":")
        fg.waraxe_reels(img, (50, 700), (50, 700), (float(lp), float(rp)), top=int(top),
                        sides=("L" in sides, "R" in sides))
    elif kind == "lure_note":                    # the "+20% Lure" note: a dark box with a light frame
        cv2.rectangle(img, (288, 927), (512, 951), (40, 30, 20), -1)
        cv2.rectangle(img, (288, 927), (512, 951), (220, 200, 90), 2)
        cv2.putText(img, "+20% Lure", (296, 945), cv2.FONT_HERSHEY_SIMPLEX, 0.5, (240, 240, 240), 1)
    elif kind == "reel_chase_97":
        fg.reel(img, 600, 1240, progress=0.97)
    elif kind.startswith("reel_closing"):        # caught: the bar empties as the reel slides down
        fg.reel(img, 600, 1240, progress=0.0, top=909 + int(kind[len("reel_closing"):] or 0))
    elif kind.startswith("caught:"):            # decided: the reel stands still at this fill, and the hotbar is back
        fg.reel(img, 600, 1240, progress=float(kind[7:]))
        fg.hotbar(img)
    elif kind == "hotbar":
        fg.hotbar(img)
    elif kind == "reel_hit":                    # a boss rampage: most of the progress gone in a blink
        fg.reel(img, 851, 1240, progress=0.1)    # (bar near the middle, so not set aside as a misread)
    elif kind.startswith("rf:"):                # rf:<bar left>:<fish x>:<progress>
        _, bl, fx, pr = kind.split(":")
        fg.reel(img, int(bl), int(fx), progress=float(pr))
    elif kind == "reel_new":                    # a fresh reel right after one ended nearly full
        fg.reel(img, 600, 1240, progress=0.05)
    elif kind == "reel_misread":                # something over the progress bar: it reads empty mid-reel
        fg.reel(img, 600, 1240, progress=0.0)
    elif kind == "reel_lost":
        fg.reel(img, 851, 1250, progress=0.1)
    elif kind == "caught_msg":
        fg.catch_message(img)
    elif kind == "reel_quick":
        fg.reel(img, 851, 960, progress=0.05)
        fg.catch_message(img)
    elif kind == "bar_green":                  # a full green bar left on screen from before
        fg.power_bar(img, 1.0, full_green=True)
    elif kind.startswith("flash"):             # just after letting go: the bar grown, its fill green or pink
        from test_cast_look import _flash
        _flash(img, 0.97, (133, 247, 138) if kind == "flash_perfect" else (178, 176, 248))
    elif kind.startswith("hades"):              # Hades' Soul Scythe: its green passive meter left of you
        fg.power_bar(img, 1.0, x=795, top=478, length=244, full_green=True)
        if kind[5:]:
            fg.power_bar(img, float(kind[5:]))
    elif kind.startswith("bar"):
        fg.power_bar(img, float(kind[3:]))
    elif kind.startswith("rbar"):               # the game's own look; "rbarS": text over your head on it
        from test_cast_look import real_bar
        real_bar(img, float(kind.lstrip("rbarS")))
        if kind.startswith("rbarS"):
            hs.overhead_text_smear(img, y=520, x0=1000, x1=1300)
    elif kind == "shake_cut":                   # a bright effect cuts the button's ring
        hs.see_through_shake(img, 300, 200)
        cv2.circle(img, (345, 245), 25, (250, 250, 255), -1)
    elif kind == "shake_plain":
        hs.see_through_shake(img, 300, 200)
    return img


def _moving_fill(kind, t):
    """"climb:<bar>:<rate>:<start>": the power bar's fill as the game moves it, up and down at a steady speed."""
    if not kind.startswith("climb:"):
        return kind
    _, bar, rate, start = kind.split(":")
    return f"{bar}{_fill_at(float(rate), t - float(start)):.3f}"


def _fill_at(rate, t):
    x = max(0.0, t) * rate % 2
    return min(x, 2 - x)


def _let_go_fill(eng, rate, start):
    """Where the fill is when the game gets the release: it takes about 0.06 s (BarModel.delay)."""
    return _fill_at(rate, eng.input.times[1] - FakeGrabber.started + 0.06 - start)


class FakeGrabber:
    script: list = []
    started = 0.0                # when the last grabber was made: script times count from here

    def __init__(self):
        self.t0 = FakeGrabber.started = time.monotonic()

    def grab(self, region):
        t = time.monotonic() - self.t0
        img = frame("none")
        for until, kind in self.script:
            if t < until:
                img = frame(_moving_fill(kind, t))
                break
        x, y, w, h = region
        return img[y:y + h, x:x + w].copy()      # the drawn frame is kept for the next grab

    def close(self):
        pass


class FakeInput:
    def __init__(self, guard):
        self.guard = guard
        self.events = []
        self.times = []          # when each down/up happened
        self.down_times = []     # when each press started
        self.mouse_held = False
        self.right_held = False
        self.right_downs = []    # when each right press started
        self.changed_at = 0.0

    def set_right(self, hold):
        if hold and not self.right_held and self.guard():
            self.right_held = True
            self.right_downs.append(time.monotonic())
            self.events.append("rdown")
        elif not hold and self.right_held:
            self.right_held = False
            self.events.append("rup")

    def mouse_down(self):
        if self.guard():
            if not self.mouse_held:
                self.times.append(time.monotonic())
                self.down_times.append(time.monotonic())
            self.mouse_held = True
            self.events.append("down")
        return self.mouse_held

    def mouse_up(self):
        if self.mouse_held:
            self.events.append("up")
            self.times.append(time.monotonic())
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
        self.set_right(False)


PROFILE = {
    "casting": {"mode": "timed", "hold_ms": 50, "jitter_ms": 0, "delay_before_ms": 0, "max_wait_s": 5},
    "shake": {"mode": "click", "scan_interval_ms": 20, "click_delay_ms": 0, "timeout_s": 3},
    "reel": {"controller": "proportional", "sensitivity": 0.5, "prediction": 0.2, "dead_zone_px": 8, "timeout_s": 5},
    "detection": {"resolution": "1920x1080", "custom_width": 1920, "custom_height": 1080, "display_scale": "100",
                  "region": [0, 0, 0, 0], "follow_window": False, "shake_button_color": "#3E445A",
                  "fish_line_color": "#454958", "color_tolerance": 25, "fps": 60, "debug_screenshots": False},
    "learning": {"mode": "learn", "read_fish_names": False},
}


def run_engine(monkeypatch, script, focused=True, seconds=3.0, catches_wanted=1):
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
    while time.monotonic() < end and len(catches) < catches_wanted:
        app.processEvents()
        time.sleep(0.02)
    eng.stop()
    app.processEvents()
    return eng, catches, states


def test_full_catch(monkeypatch):
    eng, catches, states = run_engine(monkeypatch, [(0.3, "none"), (0.9, "shake"), (1.5, "reel"),
                                                    (1.9, "reel_done")])
    assert catches and catches[0].ok
    assert states[:4] == [MacroState.CASTING, MacroState.WAITING, MacroState.SHAKING, MacroState.REELING]
    clicks = [e for e in eng.input.events if e[0] == "click"]
    assert clicks and clicks[0][1:] == (300, 200)
    assert eng.input.events[0] == "down"                         # the cast
    assert not eng.input.mouse_held                              # always let go at the end


def test_rod_that_skips_shaking_and_a_fish_that_escapes(monkeypatch):
    eng, catches, states = run_engine(monkeypatch, [(0.3, "none"), (1.0, "reel"), (1.5, "reel_lost")], seconds=4.5)
    assert catches and not catches[0].ok and catches[0].reason == "fish escaped"
    assert MacroState.SHAKING not in states
    assert not [e for e in eng.input.events if e[0] == "click"]


def test_no_input_without_roblox_focus(monkeypatch):
    eng, catches, _ = run_engine(monkeypatch, [(5, "shake")], focused=False, seconds=0.8)
    assert eng.input.events == []
    assert catches == []


def test_shake_timeout_counts_as_failed(monkeypatch):
    prof = dict(PROFILE, shake=dict(PROFILE["shake"], timeout_s=1))
    monkeypatch.setitem(globals(), "PROFILE", prof)
    _eng, catches, _ = run_engine(monkeypatch, [(0.2, "none"), (10, "shake")], seconds=3)
    assert catches and not catches[0].ok and catches[0].reason == "shake timeout"


def _perfect_cast(monkeypatch, script, seconds=4, **casting):
    monkeypatch.setitem(globals(), "PROFILE", dict(PROFILE, casting=dict(PROFILE["casting"], mode="perfect", **casting)))
    eng, catches, _ = run_engine(monkeypatch, script, seconds=seconds)
    assert [e for e in eng.input.events if e in ("down", "up")][:2] == ["down", "up"]
    assert catches and catches[0].ok
    return eng


@pytest.mark.parametrize("rate", [1.2, 1.7, 2.2])
def test_perfect_cast_counts_when_the_fill_is_at_the_top(monkeypatch, rate):
    """Dec 20 to 24: 12% of 10,000 casts were Perfect, because the button was let go on seeing the fill in
    the zone, and the fill had left it by the time that counted."""
    eng = _perfect_cast(monkeypatch, [(0.1, "none"), (2.0, f"climb:bar:{rate}:0.1"), (2.4, "reel"), (2.8, "reel_done")])
    assert _let_go_fill(eng, rate, 0.1) >= 0.93


@pytest.mark.parametrize("flash, said", [("flash_perfect", "Cast result: Perfect"), ("flash_miss", "Cast result: not Perfect"),
                                         ("none", "Cast result: not seen")])
def test_the_game_says_whether_a_cast_was_perfect(monkeypatch, tmp_path, caplog, flash, said):
    _tuner_engine(monkeypatch, tmp_path)
    caplog.set_level("DEBUG", logger="fisch_macro")
    # Let go at about 0.63 s; the bar flashes a moment later.
    _perfect_cast(monkeypatch, [(0.1, "none"), (0.72, "climb:rbar:1.7:0.1"), (1.3, flash), (2.0, "none"), (2.4, "reel"),
                                (2.8, "reel_done")], seconds=5)
    results = [r.getMessage() for r in caplog.records if r.getMessage().startswith("Cast result")]
    assert results and results[0].startswith(said), results


def test_perfect_cast_is_let_go_at_the_top_when_the_fill_cannot_be_timed(monkeypatch):
    # It jumps and rests, so no speed fits. After a while, let go on seeing it touch the zone, as before.
    script = [(0.1, "none"), (0.2, "bar0.3"), (0.3, "bar0.6"), (0.7, "bar0.85"), (0.9, "bar0.5"),
              (1.0, "bar0.8"), (1.3, "bar0.99"), (2.9, "bar0.4"), (3.3, "bar0.99"), (3.7, "none"), (4.1, "reel"),
              (4.5, "reel_done")]
    eng = _perfect_cast(monkeypatch, script, seconds=6)
    t_up = eng.input.times[1] - FakeGrabber.started
    assert 2.9 <= t_up <= 3.3, t_up


def test_perfect_cast_ignores_the_hades_soul_scythe_meter(monkeypatch):
    """Gabriel's calibration with Hades' Soul Scythe: its green passive meter, left of the
    character, read as a full Perfect bar, so the cast was let go after 30 ms and nothing was cast."""
    eng = _perfect_cast(monkeypatch, [(0.2, "hades"), (1.6, "climb:hades:1.5:0.2"), (2.0, "reel"), (2.4, "reel_done")])
    assert _let_go_fill(eng, 1.5, 0.2) >= 0.93


def test_perfect_cast_waits_out_a_green_bar_left_on_screen(monkeypatch):
    # A full green bar already showing when the cast starts is not this cast's: wait for the fill.
    eng = _perfect_cast(monkeypatch, [(0.3, "bar_green"), (1.8, "climb:bar:1.5:0.3"), (2.2, "reel"), (2.6, "reel_done")],
                        hold_ms=3000)
    assert eng.input.times[1] - FakeGrabber.started > 0.5
    assert _let_go_fill(eng, 1.5, 0.3) >= 0.93


def test_perfect_cast_lets_go_after_the_hold_time_when_a_green_bar_never_clears(monkeypatch):
    prof = dict(PROFILE, casting=dict(PROFILE["casting"], mode="perfect", hold_ms=600))
    monkeypatch.setitem(globals(), "PROFILE", prof)
    eng, _catches, _ = run_engine(monkeypatch, [(1.5, "bar_green"), (1.9, "reel"), (2.3, "reel_done")], seconds=3)
    held = eng.input.times[1] - eng.input.times[0]
    assert 0.55 <= held <= 0.9, held


def test_quick_cast_is_a_short_click(monkeypatch):
    prof = dict(PROFILE, casting=dict(PROFILE["casting"], mode="quick"))
    monkeypatch.setitem(globals(), "PROFILE", prof)
    eng, catches, _ = run_engine(monkeypatch, [(0.3, "none"), (1.0, "reel"), (1.4, "reel_done")])
    assert catches and catches[0].ok
    assert eng.input.times[1] - eng.input.times[0] < 0.3


def test_navigation_shake_needs_no_circle(monkeypatch):
    prof = dict(PROFILE, shake=dict(PROFILE["shake"], mode="navigation"))
    monkeypatch.setitem(globals(), "PROFILE", prof)
    # The circle is never drawn: Enter presses alone get to the reel.
    eng, catches, _ = run_engine(monkeypatch, [(1.2, "none"), (1.6, "reel"), (2.0, "reel_done")])
    assert catches and catches[0].ok
    keys = [e[1] for e in eng.input.events if e[0] == "key"]
    assert keys.count("enter") >= 3 and "backslash" not in keys     # Enter alone presses the button
    assert not [e for e in eng.input.events if e[0] == "click"]


def test_click_shake_falls_back_to_keyboard_when_the_circle_is_lost(monkeypatch):
    # The circle shows long enough to be seen as a bite and clicked even on a slow runner (if
    # shaking starts after it is gone, the fallback waits SHAKE_NEVER_SEEN_S, longer than this
    # test), then stays hidden well past SHAKE_LOST_S before the reel comes.
    monkeypatch.setitem(globals(), "PROFILE", dict(PROFILE, shake=dict(PROFILE["shake"], timeout_s=6)))
    eng, catches, _ = run_engine(monkeypatch, [(0.3, "none"), (1.5, "shake"), (3.8, "none"), (4.2, "reel"),
                                               (4.6, "reel_done")], seconds=7)
    assert catches and catches[0].ok
    keys = [e[1] for e in eng.input.events if e[0] == "key"]
    assert "enter" in keys and "backslash" not in keys


def test_reel_is_watched_and_learned_from(monkeypatch, tmp_path):
    from fisch_macro.core.tuning import LearningStore, RodTuner
    store = LearningStore(tmp_path / "learned.json")
    seen = {}
    real = RodTuner.learn_reel

    def spy(self, rep, caught):
        seen["rep"], seen["caught"] = rep, caught
        return real(self, rep, caught)

    monkeypatch.setattr(RodTuner, "learn_reel", spy)
    tuner = RodTuner(store, "Main", dict(PROFILE, rod={"name": "Flimsy Rod"}))
    orig = live_engine.LiveEngine.configure

    def configure(self, profile):
        orig(self, profile)
        self.tuner = tuner

    monkeypatch.setattr(live_engine.LiveEngine, "configure", configure)
    # Learning needs LEARN_MIN_FRAMES frames of the reel: a slow CI runner read only 20 in 1.3 s, so it stays longer.
    _eng, catches, _ = run_engine(monkeypatch, [(0.3, "none"), (4.0, "reel"), (4.4, "reel_done")], seconds=9)
    assert catches and catches[0].ok
    assert seen["caught"] and seen["rep"].frames > 10
    assert catches[0].kind == "calm" and catches[0].mistakes == {"overshoot": 0, "too slow": 0}
    assert seen["rep"].bar_frac > 0.2


def test_instant_catch_while_waiting_counts_as_caught(monkeypatch):
    # No reel at all: the catch message just shows up while waiting for a bite.
    _eng, catches, _ = run_engine(monkeypatch, [(0.8, "none"), (2.0, "caught_msg")], seconds=3)
    assert catches and catches[0].ok


def test_reel_that_ends_in_a_blink_with_the_catch_message_is_caught(monkeypatch):
    # The reel shows for a moment with almost no progress, then "You just caught a ..." appears.
    _eng, catches, _ = run_engine(monkeypatch, [(0.3, "none"), (0.5, "reel_quick"), (3.0, "caught_msg")],
                                  seconds=4)
    assert catches and catches[0].ok


def test_smart_controller_is_the_default_and_plays_the_reel(monkeypatch):
    prof = dict(PROFILE, reel=dict(PROFILE["reel"], controller="smart"))
    monkeypatch.setitem(globals(), "PROFILE", prof)
    _eng, catches, _ = run_engine(monkeypatch, [(0.3, "none"), (1.2, "reel"), (1.6, "reel_done")])
    assert catches and catches[0].ok



def _downs_between(monkeypatch, rod, script, t0, t1):
    """Presses that started between t0 and t1 seconds into the script."""
    monkeypatch.setitem(globals(), "PROFILE", dict(PROFILE, rod={"name": rod}))
    eng, catches, _ = run_engine(monkeypatch, script, seconds=max(4, script[-1][0] + 1.2))
    assert catches
    return len([t for t in eng.input.down_times if t0 <= t - FakeGrabber.started < t1])


def test_dreambreaker_reverses_the_controls_past_40_percent(monkeypatch):
    script = [(0.3, "none"), (1.3, "reel_chase")]           # fish far right of the bar at 60%
    assert _downs_between(monkeypatch, "Flimsy Rod", script, 0.35, 1.3) >= 1     # hold to go right
    assert _downs_between(monkeypatch, "Dreambreaker", script, 0.35, 1.3) == 0   # reversed: let go


class RealInput(win32.Input):
    """The real mouse code (which sends nothing off Windows), noting when the button changes."""

    def __init__(self, guard):
        super().__init__(guard)
        self.changes = []

    def _send(self, *inputs):
        self.changes.append(time.monotonic())

    def release_all(self):
        self.mouse_up()


class PlayedReel(FakeGrabber):
    """A reel whose bar really moves with the mouse, and that is lost from view for a moment."""
    inp = None

    def grab(self, region):
        t = time.monotonic() - self.t0
        if t < 0.3 or 2.0 < t < 2.45 or t > 5.2:
            img = frame("none")
        else:
            last, self.last = getattr(self, "last", t), t
            x, v = getattr(self, "bar", (0.5, 0.0))
            v += (1.3 if self.inp.mouse_held else -1.3) * (t - last)
            x += v * (t - last)
            if not 0.2 <= x <= 0.8:
                x, v = min(0.8, max(0.2, x)), 0.0
            self.bar = x, v
            fish = 0.5 + 0.2 * math.sin(2 * t)
            img = fg.reel(fg.scene(), int(571 + 778 * (x - 0.2)), int(571 + 778 * fish), bar_w=311,
                          progress=1.0 if t > 4.6 else 0.2 + 0.15 * t)
        x, y, w, h = region
        return img[y:y + h, x:x + w].copy()


def test_requiem_keeps_a_rhythm_and_never_changes_the_button_too_soon(monkeypatch):
    # Losing the reel for a moment and the progress filling up must not cut a press or a release short.
    monkeypatch.setitem(globals(), "PROFILE", dict(PROFILE, rod={"name": "Requiem"}, reel=dict(PROFILE["reel"], timeout_s=20)))
    monkeypatch.setitem(globals(), "FakeGrabber", PlayedReel)

    def make_input(guard):
        PlayedReel.inp = RealInput(guard)
        return PlayedReel.inp

    monkeypatch.setitem(globals(), "FakeInput", make_input)
    eng, catches, _ = run_engine(monkeypatch, [], seconds=9)
    assert catches and catches[0].ok
    reel = [c for c in (c - FakeGrabber.started for c in eng.input.changes) if 0.4 <= c < 5.2]
    gaps = [b - a for a, b in zip(reel, reel[1:])]
    assert len(reel) >= 6, reel                                 # it does keep pressing
    assert min(gaps) >= 0.27, gaps
    # From the first press on, no slow start: one of the first changes comes a beat after the last. (How long the
    # rest of them take follows the bar and the fish, and differs a lot from run to run.)
    assert min(gaps[:3]) < 0.35, gaps
    assert not eng.input.mouse_held and eng.input.min_gap == 0  # back to normal for the next cast


def test_full_progress_stops_pressing(monkeypatch):
    # The first press comes ~0.35 s after the reel shows even on a fast machine (the reel is checked over a
    # few frames first), so give the 95% stretch a full second: a slow CI runner missed a 0.5 s window.
    script = [(0.3, "none"), (1.3, "reel_chase_95"), (2.1, "reel_chase_full")]
    assert _downs_between(monkeypatch, "Flimsy Rod", script, 0.35, 1.3) >= 1     # still chasing
    assert _downs_between(monkeypatch, "Flimsy Rod", script, 1.4, 2.1) == 0      # full: hands off


@pytest.mark.parametrize("fill", ["0.97", "0.88", "0.26"])
def test_no_click_on_a_caught_reel_that_is_still_on_screen(monkeypatch, fill):
    # Olympian Godbreaker (Dec 24): the caught reel stood still for up to a second with its progress misread,
    # and the clicks on it cast the rod in 3 of 10 reels. The hotbar comes back when the fish is caught.
    script = [(0.3, "none"), (1.8, "reel_chase"), (3.2, f"caught:{fill}"), (4.0, "hotbar")]
    monkeypatch.setitem(globals(), "PROFILE", dict(PROFILE, casting=dict(PROFILE["casting"], delay_before_ms=2500)))
    eng, catches, _ = run_engine(monkeypatch, script, seconds=4)
    late = [t - FakeGrabber.started for t in eng.input.down_times if 1.9 <= t - FakeGrabber.started < 3.2]
    assert not late, late
    let_go = [t - FakeGrabber.started for t in eng.input.times[1::2]]        # down, up, down, ...
    assert any(1.7 <= t < 2.3 for t in let_go), let_go
    assert len(catches) == 1, catches                  # and it is not played as a second reel


def test_a_reel_still_open_after_it_read_full_is_steered_again(monkeypatch):
    # Santa's Wishkeeper (Dec 23): the progress was misread as full and the bar was left to drift off
    # the fish. A caught reel closes within a moment; one still open after a second and a half goes on.
    script = [(0.3, "none"), (1.3, "reel_chase_95"), (4.3, "reel_chase_full")]
    assert _downs_between(monkeypatch, "Flimsy Rod", script, 1.5, 3.0) == 0      # full: hands off at first
    assert _downs_between(monkeypatch, "Flimsy Rod", script, 3.0, 4.3) >= 1      # still open: back to steering


def test_reel_lost_for_a_moment_is_picked_back_up_not_counted_as_escaped(monkeypatch):
    script = [(0.3, "none"), (1.0, "reel"), (1.75, "none"), (2.4, "reel"), (2.8, "reel_done")]
    eng, catches, _ = run_engine(monkeypatch, script, seconds=4.5)
    assert catches, "no catch recorded"
    assert catches[0].ok, catches[0]


def test_bellona_waraxe_plays_both_reels(monkeypatch):
    monkeypatch.setitem(globals(), "PROFILE", dict(PROFILE, rod={"name": "Bellona's Waraxe"}))
    # A slow CI runner starts playing about 0.7 s after the reels show, so each stage gets well over a second.
    eng, catches, _ = run_engine(monkeypatch, [(0.3, "none"), (1.8, "wx_a"), (3.3, "wx_b"), (3.7, "wx_full")],
                                 seconds=8)
    assert catches and catches[0].ok
    t0, inp = FakeGrabber.started, eng.input
    left = [t - t0 for t in inp.down_times]
    right = [t - t0 for t in inp.right_downs]
    assert any(0.35 <= t < 1.8 for t in left)          # left reel: hold the left button to go right
    assert not any(0.35 <= t < 1.8 for t in right)     # right reel: let go of the right button to go left
    assert any(1.8 <= t < 3.3 for t in right)          # then the right reel needs pushing right
    assert not inp.mouse_held and not inp.right_held   # both let go at the end


def test_waraxe_reels_slide_up_into_place_and_close_one_at_a_time(monkeypatch):
    # Live (Dec 18): the reels were first seen low down while sliding up, and only the left one.
    # Once in place neither was found again in the reel strip, so a reel was left unplayed
    # ("left 0%, right 100%") and the catch counted as escaped.
    monkeypatch.setitem(globals(), "PROFILE", dict(PROFILE, rod={"name": "Bellona's Waraxe"}))
    slide = [(0.3, "none"), (0.9, "wx:1015:L:0.05:0.05"), (1.0, "wx:985:LR:0.05:0.05"),
             (1.1, "wx:955:LR:0.1:0.1"), (1.2, "wx:930:LR:0.1:0.1"), (2.0, "wx:908:LR:0.5:0.5"),
             (2.4, "wx:908:LR:0.7:1.0"), (3.2, "wx:908:L:0.8:0"), (3.6, "wx:908:L:1.0:0")]
    eng, catches, _ = run_engine(monkeypatch, slide, seconds=7)
    assert catches and catches[0].ok, catches and catches[0]
    t0, inp = FakeGrabber.started, eng.input
    assert any(0.9 <= t - t0 < 2.0 for t in inp.right_downs)    # the right reel was played too
    assert not any(2.8 <= t - t0 for t in inp.right_downs)       # the closed right reel: no more presses
    assert not inp.mouse_held and not inp.right_held


def test_waraxe_never_plays_a_note_on_screen_as_a_reel(monkeypatch):
    # Live: the "+20% Lure" note was read as a Waraxe reel and "played" until the stop key.
    monkeypatch.setitem(globals(), "PROFILE", dict(PROFILE, rod={"name": "Bellona's Waraxe"}))
    eng, catches, states = run_engine(monkeypatch, [(0.3, "none"), (3.0, "lure_note")], seconds=2.5)
    assert MacroState.REELING not in states
    assert not eng.input.right_downs


def test_other_rods_never_use_the_right_button(monkeypatch):
    eng, catches, _ = run_engine(monkeypatch, [(0.3, "none"), (1.0, "reel_chase"), (1.4, "reel_done")], seconds=4)
    assert catches and not eng.input.right_downs


def test_reel_frames_go_to_the_tracking_window_only_while_it_is_open(monkeypatch):
    samples = []
    orig = live_engine.LiveEngine.configure

    def configure(self, profile):
        self.reel_sample.connect(samples.append)
        orig(self, profile)
    monkeypatch.setattr(live_engine.LiveEngine, "configure", configure)
    run_engine(monkeypatch, [(0.3, "none"), (1.0, "reel_chase"), (1.4, "reel_done")], seconds=4)
    assert samples == []                                  # closed: nothing sent

    def configure_on(self, profile):
        self.view_on = True
        configure(self, profile)
    monkeypatch.setattr(live_engine.LiveEngine, "configure", configure_on)
    run_engine(monkeypatch, [(0.3, "none"), (1.0, "reel_chase"), (1.4, "reel_done")], seconds=4)
    frames = [s for s in samples if not s.ended]
    most = VIEW_FPS * STRETCH * (frames[-1].t - frames[0].t) + 2       # (the limit goes by the real clock)
    assert 5 <= len(frames) <= most and samples[-1].ended  # throttled, then a "reel over"
    assert frames[0].image.shape[1] <= 960 and frames[0].readings[0] is not None


def test_castbound_reel_is_played(monkeypatch):
    monkeypatch.setitem(globals(), "PROFILE", dict(PROFILE, rod={"name": "Castbound"}))
    eng, catches, _ = run_engine(monkeypatch, [(0.3, "none"), (1.8, "cb_chase"), (2.1, "cb_full")], seconds=5)
    assert catches and catches[0].ok
    t0 = FakeGrabber.started
    assert any(0.35 <= t - t0 < 1.8 for t in eng.input.down_times)   # held to push the bar to the sword


def _tuner_engine(monkeypatch, tmp_path, calibrating=False, prepare=None):
    from fisch_macro.core.tuning import LearningStore, RodTuner
    tuner = RodTuner(LearningStore(tmp_path / "learned.json"), "Main", dict(PROFILE, rod={"name": "Flimsy Rod"}),
                     calibrating=calibrating)
    if prepare:
        prepare(tuner)
    orig = live_engine.LiveEngine.configure

    def configure(self, profile):
        orig(self, profile)
        self.tuner = tuner

    monkeypatch.setattr(live_engine.LiveEngine, "configure", configure)
    return tuner


def test_calibration_learns_the_power_bar_and_shake_button(monkeypatch, tmp_path):
    prof = dict(PROFILE, casting=dict(PROFILE["casting"], mode="perfect"))
    monkeypatch.setitem(globals(), "PROFILE", prof)
    tuner = _tuner_engine(monkeypatch, tmp_path, calibrating=True)
    script = [(0.1, "none"), (1.5, "climb:rbar:1.2:0.1"), (4.0, "shake_plain"), (5.2, "reel"), (5.6, "reel_done")]
    # The shake button stays up for 2.5 s: learning it takes 3 sightings, one per click. On a fast machine
    # the first comes ~0.4 s after the button shows and the next ~0.13 s apart; a slow Windows CI runner
    # got fewer than 3 in the 1 s it used to stay up.
    eng, catches, _ = run_engine(monkeypatch, script, seconds=8)
    assert catches and catches[0].ok
    assert eng.cast_learner.power is not None and tuner.state.power_look
    assert eng.cast_learner.shake is not None and tuner.state.shake_look
    # The Perfect zone's color was measured inside the bar (one cast: not trusted on its own yet).
    assert tuner.samples.get("casting.perfect_color") == [(80, 200, 90)] and not eng.cast_learner.zone


def _learned(tuner):
    from test_cast_look import real_bar
    from fisch_macro.core import castlook, vision
    samples = []
    for f in (0.2, 0.4, 0.6, 0.8):
        img, _ = real_bar(fg.scene(), f)
        samples.append((img, vision.find_power_bar(img)))
    shakes = []
    for x in (400, 700, 1000):
        img = hs.see_through_shake(fg.scene(), x, 300)
        shakes.append((img, vision.find_shake_buttons(img, "#3E445A", 25)[0]))
    tuner.save_cast_looks(power=castlook.learn_power(samples, 1.0).to_json(),
                          shake=castlook.learn_shake(shakes, 1.0).to_json())


def test_learned_power_bar_lets_go_through_the_text_over_your_head(monkeypatch, tmp_path):
    prof = dict(PROFILE, casting=dict(PROFILE["casting"], mode="perfect"))
    monkeypatch.setitem(globals(), "PROFILE", prof)
    _tuner_engine(monkeypatch, tmp_path, prepare=_learned)
    # The general finder never sees this fill touch the zone (the dark smear sits on the bar).
    script = [(0.1, "none"), (1.6, "climb:rbarS:1.5:0.1"), (2.0, "reel"), (2.4, "reel_done")]
    eng, catches, _ = run_engine(monkeypatch, script, seconds=4)
    assert catches and catches[0].ok
    assert _let_go_fill(eng, 1.5, 0.1) >= 0.93


def test_learned_shake_button_is_clicked_when_its_ring_is_cut(monkeypatch, tmp_path):
    _tuner_engine(monkeypatch, tmp_path, prepare=_learned)
    eng, catches, _ = run_engine(monkeypatch, [(0.3, "none"), (1.3, "shake_cut"), (1.7, "reel"),
                                               (2.1, "reel_done")], seconds=4)
    assert catches and catches[0].ok
    clicks = [e for e in eng.input.events if e[0] == "click"]
    assert clicks and abs(clicks[0][1] - 300) <= 10 and abs(clicks[0][2] - 200) <= 10
    assert not [e for e in eng.input.events if e[0] == "key"]


def test_perfect_cast_sees_the_fill_through_the_text_over_your_head_without_calibration(monkeypatch):
    """Gabriel's recordings: the shadow behind the text over your head dims the top of the fill to
    grey, so a fixed white test saw it stop short of the zone and held on until it gave up."""
    prof = dict(PROFILE, casting=dict(PROFILE["casting"], mode="perfect"))
    monkeypatch.setitem(globals(), "PROFILE", prof)
    script = [(0.1, "none"), (1.6, "climb:rbarS:1.5:0.1"), (2.0, "reel"), (2.4, "reel_done")]
    eng, catches, _ = run_engine(monkeypatch, script, seconds=4)
    assert catches and catches[0].ok
    assert _let_go_fill(eng, 1.5, 0.1) >= 0.93


class LateMessageReader:
    """Fake Windows OCR: the catch message only shows `after` seconds after the screen starts."""
    available = True
    after = 2.6
    text = "You just caught a Prismize Quartzfin Queenfish at 32.4kg! (1/8)"

    def read(self, img, sep=" ", how="outline"):
        if time.monotonic() - FakeGrabber.started >= self.after and how == "plain":
            return self.text
        return ""


def run_named(monkeypatch, after, seconds):
    from fisch_macro.core import catchinfo
    LateMessageReader.after = after
    monkeypatch.setattr(catchinfo, "Reader", LateMessageReader)
    monkeypatch.setitem(PROFILE["learning"], "read_fish_names", True)
    return run_engine(monkeypatch, [(0.3, "none"), (0.9, "shake"), (1.5, "reel"), (1.9, "reel_done")],
                      seconds=seconds)


def test_catch_message_shown_late_still_names_the_fish(monkeypatch):
    # Since the game's catch reveal, "You just caught a ..." can show seconds after the reel ends.
    # The macro keeps fishing and sends the catch once the name is read.
    eng, catches, states = run_named(monkeypatch, after=3.2, seconds=6)
    assert catches and catches[0].ok
    assert (catches[0].fish, catches[0].kg) == ("Prismize Quartzfin Queenfish", 32.4)
    assert states.count(MacroState.CASTING) >= 2          # it cast again while reading


def test_catch_is_still_counted_when_stopped_before_its_name_shows(monkeypatch):
    eng, catches, states = run_named(monkeypatch, after=60, seconds=2.6)
    assert len(catches) == 1 and catches[0].ok and catches[0].fish == ""


def test_no_press_starts_while_the_reel_is_not_on_screen(monkeypatch):
    # The fish is far right of the bar (push right), then the reel is gone. A press then would be a
    # cast, not a reel move: the macro must not press until it sees the reel again.
    script = [(0.3, "none"), (0.9, "reel_chase"), (1.4, "none"), (1.6, "reel_done")]
    assert _downs_between(monkeypatch, "Flimsy Rod", script, 0.95, 1.4) == 0
    eng, _catches, _ = run_engine(monkeypatch, script, seconds=4)
    t = [x - FakeGrabber.started for x in eng.input.times]
    held = list(zip(t[0::2], t[1::2] + [99.0]))           # (down, up) pairs
    assert any(a < 0.9 for a, _b in held), "it never pushed while the reel was there"
    # Let go soon after the reel is gone (the old way held on for 0.35 s on a guess).
    assert not any(a < 1.1 and b > 1.1 for a, b in held), held


def test_a_new_reel_right_after_a_full_one_ends_the_old_reel(monkeypatch):
    # Progress at 95% then a reel at 5%: the old reel is over (caught) and this is a new one, so
    # it must not be played on as the same reel until the reel timeout.
    script = [(0.3, "none"), (1.0, "reel_chase_95"), (4.0, "reel_new")]
    eng, catches, _ = run_engine(monkeypatch, script, seconds=3.5)
    assert catches, "the old reel never ended"
    assert catches[0].ok, catches[0]
    assert catches[0].reel_s < 1.2


def test_progress_read_empty_mid_reel_is_not_a_new_reel(monkeypatch):
    # Gabriel's Fischmas session (Dec 19): boss effects over the progress bar made it read empty
    # with the control bar still off to one side. That was taken for a new reel and the fish counted
    # as escaped, 125 times. A new reel starts with the bar in the middle: keep playing this one.
    script = [(0.3, "none"), (1.0, "reel_chase"), (1.5, "reel_misread"), (1.8, "reel_chase"),
              (2.3, "reel_done"), (3.0, "none")]
    eng, catches, _ = run_engine(monkeypatch, script, seconds=4.5)
    assert catches and catches[0].ok, catches
    assert len(catches) == 1, catches
    assert catches[0].reel_s > 1.1, "the reel was cut short at the misread"
    t = [x - FakeGrabber.started for x in eng.input.times]
    held = list(zip(t[0::2], t[1::2] + [99.0]))           # (down, up) pairs
    assert any(a < 1.65 < b for a, b in held), ("it stopped steering during the misread", held)


def test_a_caught_reel_sliding_away_is_not_played_again(monkeypatch):
    # Live (Dec 18, every rod): the fill read 97%, then empty as the caught reel slid away. That was
    # taken for a new reel, "played" for a moment (clicks, a second catch, learning from it).
    script = [(0.3, "none"), (1.0, "reel_chase_97"), (1.3, "reel_closing0"), (1.45, "reel_closing15"),
              (1.6, "reel_closing30"), (1.75, "reel_closing45")]
    eng, catches, _ = run_engine(monkeypatch, script, seconds=3.0, catches_wanted=2)
    assert catches and catches[0].ok, catches
    assert len(catches) == 1, catches
    t0 = FakeGrabber.started
    assert not any(1.05 < t - t0 < 1.8 for t in eng.input.down_times), ("it pressed on the closing reel",
                                                                     [round(t - t0, 2) for t in eng.input.down_times])


class SameMessageReader:
    """Fake Windows OCR: the same catch message all along (the game leaves it up 10 s and more)."""
    available = True
    text = "You just caught a Prismize Quartzfin Queenfish at 32.4kg! (1/3)"

    def read(self, img, sep=" ", how="outline"):
        return self.text if how == "plain" else ""


def test_last_catch_message_seen_again_is_not_an_instant_catch(monkeypatch):
    """Gabriel's Exalted One run (Dec 19): the last fish's message stayed up through the next bite,
    was hidden for a moment by the shake button, and was then taken for an instant catch 11 times.
    The macro then cast with the fish still on the line."""
    from fisch_macro.core import catchinfo
    monkeypatch.setattr(catchinfo, "Reader", SameMessageReader)
    monkeypatch.setitem(PROFILE["learning"], "read_fish_names", True)
    script = [(0.3, "none"), (0.9, "shake"), (1.5, "reel"), (1.9, "reel_done"), (2.6, "caught_msg"),
              (3.2, "none"), (4.0, "caught_msg"), (9.0, "none")]
    _eng, catches, _ = run_engine(monkeypatch, script, seconds=5.0, catches_wanted=2)
    assert len(catches) == 1 and catches[0].ok, catches


def test_a_reel_that_comes_up_while_casting_is_let_go_and_played(monkeypatch):
    """With no power bar (the fish was still on the line), the cast held the mouse for 4 s while the
    reel came up, pushing its bar into the wall. Let go and play the reel instead."""
    prof = dict(PROFILE, casting=dict(PROFILE["casting"], mode="perfect"))
    monkeypatch.setitem(globals(), "PROFILE", prof)
    eng, catches, _ = run_engine(monkeypatch, [(0.5, "none"), (1.6, "reel"), (2.0, "reel_done")], seconds=4)
    assert catches and catches[0].ok
    t_up = eng.input.times[1] - FakeGrabber.started
    # Not the 4 s give-up. It lets go about 1 s in; slow CI runners land just past 1.0 s (main's
    # runs read 1.015 and 1.078), so leave room for that while still catching the 4 s hold.
    assert t_up < 1.5, t_up


def test_no_cast_while_a_shake_button_is_still_up(monkeypatch):
    # The next cast is due but the bite is still on (shake button up): shake, don't cast.
    script = [(0.3, "none"), (0.9, "shake"), (1.5, "reel"), (1.9, "reel_done"), (3.0, "shake"),
              (3.6, "reel"), (4.0, "reel_done")]
    eng, catches, _ = run_engine(monkeypatch, script, seconds=5.5, catches_wanted=2)
    assert len(catches) == 2 and all(c.ok for c in catches), catches
    t0 = FakeGrabber.started
    assert not any(1.95 < t - t0 < 2.9 for t in eng.input.down_times), [round(t - t0, 2) for t in eng.input.down_times]


def test_a_boss_attack_taking_most_of_the_progress_is_not_a_new_reel(monkeypatch, tmp_path):
    # A rampage or whip takes a big chunk of progress in a blink, with the reel still in its place.
    # That is the same reel: it must be played on to the catch, and the fight goes in the boss book.
    from fisch_macro.core import bosses
    book = bosses.BossBook(tmp_path / "bosses.json")
    monkeypatch.setattr(bosses, "_book", book)
    # (Each kind shows until its time.) The hit comes 2 s into the reel, well past its first half second
    # (when no hits are read), even on a slow runner. The progress doesn't move with the fish in the
    # bar: a boss's locked progress speed.
    script = [(0.3, "none"), (2.4, "reel"), (3.0, "rf:851:960:0.1"), (3.6, "rf:851:960:0.1"), (4.2, "reel_done"),
              (4.8, "none")]
    eng, catches, _ = run_engine(monkeypatch, script, seconds=8.0)
    assert catches and catches[0].ok, catches
    assert catches[0].reel_s > 2.0, "the reel was cut short at the attack"
    assert book.names() == [bosses.UNKNOWN]
    assert book.entry(bosses.UNKNOWN)["events"]["hit"]["count"] == 1


def test_a_big_drop_on_a_fish_filling_at_an_ordinary_speed_is_no_boss(monkeypatch, tmp_path):
    # Rods draw their own effects over the bars, and a drop or a bar changing size on a fish that
    # fills at an ordinary speed is one of them (Dec 23: false boss fights with ordinary fish).
    from fisch_macro.core import bosses
    book = bosses.BossBook(tmp_path / "bosses.json")
    monkeypatch.setattr(bosses, "_book", book)
    script = [(0.3, "none")]
    t, p = 0.3, 0.2
    for drop in (False, True):
        while p < 0.7:                              # +25% a second with the fish in the bar (+70% speed)
            t, p = t + 0.1, p + 0.025
            script.append((round(t, 2), f"rf:851:960:{p:.3f}"))
        p = 0.1                                     # then most of it gone in a blink (a rod's effect)
    script += [(t + 0.6, "reel_done"), (t + 1.2, "none")]
    run_engine(monkeypatch, script, seconds=t + 1.5)
    assert book.names() == []


def test_an_ordinary_reel_is_no_boss_fight(monkeypatch, tmp_path):
    from fisch_macro.core import bosses
    book = bosses.BossBook(tmp_path / "bosses.json")
    monkeypatch.setattr(bosses, "_book", book)
    script = [(0.3, "none"), (1.0, "reel_chase"), (1.8, "reel"), (2.6, "reel_done"), (3.2, "none")]
    eng, catches, _ = run_engine(monkeypatch, script, seconds=5.0)
    assert catches and catches[0].ok, catches
    assert book.names() == []


def _slow_reel_with_a_hit():
    from fisch_macro.core import bosses
    return bosses.BossReel(events=[bosses.BossEvent("hit", 2.0, 0.5, 0.3)], fish_speed=-0.85, measured_s=4.0,
                           verdict="boss")


def test_a_slow_ordinary_fish_is_no_boss_fight_and_a_listed_boss_is(monkeypatch, tmp_path):
    # Some ordinary fish are as slow as a boss (a Manatee): with its name read, only fish on the
    # wiki's boss list go in the book.
    from fisch_macro.core import bosses
    book = bosses.BossBook(tmp_path / "bosses.json")
    monkeypatch.setattr(bosses, "_book", book)
    eng = live_engine.LiveEngine()
    eng.configure(PROFILE)
    eng._pending_boss = (_slow_reel_with_a_hit(), None)
    eng._record_boss("Manatee", True)
    assert book.names() == []
    eng._pending_boss = (_slow_reel_with_a_hit(), None)
    eng._record_boss("Krampus Kraken", True)
    assert book.names() == ["Krampus Kraken"]
    eng._pending_boss = (_slow_reel_with_a_hit(), None)
    eng._record_boss(None, False)                    # name not read: its speed and attack say boss
    assert sorted(book.names()) == ["Krampus Kraken", bosses.UNKNOWN]


def test_the_engine_records_its_casts_and_reels(monkeypatch, tmp_path):
    from fisch_macro.core import clips, recorder
    monkeypatch.setenv("FISCH_MACRO_HOME", str(tmp_path))
    prof = dict(PROFILE, casting=dict(PROFILE["casting"], mode="perfect"),
                detection=dict(PROFILE["detection"], debug_screenshots=True))
    monkeypatch.setitem(globals(), "PROFILE", prof)
    script = [(0.1, "none"), (2.0, "climb:bar:1.5:0.1"), (2.6, "reel"), (3.2, "reel_lost")]
    _eng, catches, _ = run_engine(monkeypatch, script, seconds=6)
    assert catches and catches[0].reason == "fish escaped"
    assert recorder.writer().join()
    r = clips.load()["rods"][""]
    assert r["cast"] >= 1 and r["reel"] == 1 and r["problems"]["fish escaped"] == 1
    assert [d for d in clips.folder().iterdir() if d.name.endswith("reel-fish-escaped")]
    assert not list((tmp_path / "debug_screenshots").glob("*fish-escaped.png"))      # the clip says more
