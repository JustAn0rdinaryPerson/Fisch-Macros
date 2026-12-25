"""Balancing a nuke that comes up with a fish (core/nuke.py) and putting the camera back (core/camera.py).

The dial is drawn from scratch here, with the sizes and see-through colors measured from recordings, and the
needle falls and answers to Q and E the way it does in them.
"""
import math
import time
from pathlib import Path

import cv2
import fakegame as fg
import numpy as np
import pytest

from fisch_macro.core import camera, live_engine, nuke, win32
from fisch_macro.core.state import MacroState

RECT = (0, 0, 1920, 1080)
REGION, X, TOP = nuke.area(RECT)
FLOORS = {"snow": (235, 225, 215), "blue": (220, 90, 20), "green": (80, 210, 70), "dark": (40, 30, 30),
          "wood": (90, 120, 150)}


def dial(img, angle, y=955, r=170, fish=False):
    """The nuke's dial with its needle at `angle` degrees. fish: with a caught fish and its message on top."""
    over = img.copy()
    c = (960, y)

    def ring(a0, a1, r0, r1, color):
        t = np.deg2rad(np.linspace(a0, a1, 40))
        outer = np.stack([c[0] + r * r1 * np.sin(t), c[1] - 0.87 * r * r1 * np.cos(t)], 1)
        inner = np.stack([c[0] + r * r0 * np.sin(t), c[1] - 0.87 * r * r0 * np.cos(t)], 1)[::-1]
        cv2.fillPoly(over, [np.rint(np.vstack([outer, inner])).astype(np.int32)], color)
    ring(-90, 90, 0, 1, (50, 50, 50))
    for side in (-1, 1):
        ring(side * 1, side * 30, 0.47, 0.89, (30, 215, 20))
        ring(side * 32, side * 59, 0.47, 0.89, (20, 170, 215))
        ring(side * 61, side * 88, 0.47, 0.89, (25, 30, 210))
    img[:] = cv2.addWeighted(over, 0.7, img, 0.3, 0)
    t = math.radians(angle)
    along, across = np.array([math.sin(t), -math.cos(t)]), np.array([math.cos(t), math.sin(t)])
    pts = [np.array(c) + r * (a * along + b * across) for a, b in ((1.0, 0), (0.22, 0.05), (0.1, 0), (0.22, -0.05))]
    cv2.fillPoly(img, [np.rint(np.array(pts)).astype(np.int32)], (250, 250, 250))
    if fish:
        cv2.ellipse(img, (c[0] - 25, y - 75), (62, 38), 25, 0, 360, (190, 90, 110), -1)
        cv2.putText(img, "You just caught a Big Santa Walrus", (650, y - 38), cv2.FONT_HERSHEY_SIMPLEX, 0.9, (90, 70, 60), 5)
        cv2.putText(img, "You just caught a Big Santa Walrus", (650, y - 38), cv2.FONT_HERSHEY_SIMPLEX, 0.9, (240, 240, 240), 2)
    return img


def compass(img, heading):
    """The compass strip: one letter group every 45 degrees, 75 px apart."""
    for i, name in enumerate(("N", "NW", "W", "SW", "S", "SE", "E", "NE")):
        off = (i * 45 - heading + 180) % 360 - 180
        if abs(off) < 80:
            x = int(960 + off * 75 / 45)
            w = cv2.getTextSize(name, cv2.FONT_HERSHEY_SIMPLEX, 0.45, 2)[0][0]
            cv2.putText(img, name, (x - w // 2, 16), cv2.FONT_HERSHEY_SIMPLEX, 0.45, (245, 245, 245), 2, cv2.LINE_AA)
    cv2.fillPoly(img, [np.array([[960, 13], [966, 20], [954, 20]])], (245, 245, 245))
    return img


def crop(img, region=REGION):
    x, y, w, h = region
    return img[y:y + h, x:x + w]


# ------------------------------------------------------------ reading the dial
@pytest.mark.parametrize("floor", FLOORS)
@pytest.mark.parametrize("angle", [-70, -35, -8, 0, 12, 50, 80])
def test_finds_the_dial_and_reads_the_needle(floor, angle):
    img = np.full((1080, 1920, 3), FLOORS[floor], np.uint8)
    d = nuke.look_for(crop(dial(img, angle)), X, 1080, TOP)
    assert d is not None
    assert abs(d.y + REGION[1] - 955) <= 12 and abs(d.r - 170) <= 14
    assert nuke.read_needle(crop(img), d) == pytest.approx(angle, abs=4)
    assert nuke.still_there(crop(img), d)


@pytest.mark.parametrize("y,r", [(955, 168), (919, 191), (900, 150)])
def test_finds_it_at_other_sizes_and_with_a_fish_over_it(y, r):
    img = dial(fg.scene(), 48, y, r, fish=True)
    d = nuke.look_for(crop(img), X, 1080, TOP)
    assert d is not None and abs(d.r - r) <= 0.12 * r
    assert nuke.read_needle(crop(img), d) == pytest.approx(48, abs=5)


def test_a_reel_a_shake_button_or_a_scene_is_no_dial():
    for img in (fg.scene(), fg.dark_scene(), fg.reel(fg.scene(), 851, 960), fg.shake_button(fg.scene(), 960, 860),
                fg.catch_message(fg.scene()), fg.castbound_reel(fg.castbound_scene(), 700, 900)):
        assert nuke.look_for(crop(img), X, 1080, TOP) is None


@pytest.mark.parametrize("name", ["snow_and_rock", "catch_message"])
def test_a_catch_over_snow_and_rock_is_no_dial(name):
    """Two catches of Dec 25 that were taken for nukes. The macro then turned the camera to the land."""
    img = cv2.imread(str(Path(__file__).parent / "fixtures" / "false_nukes" / f"{name}.png"))
    assert nuke.find_dial(img, X, 1080, TOP) is not None         # its colors are in the right order...
    assert nuke.look_for(img, X, 1080, TOP) is None              # ... but there is no red in them


# ------------------------------------------------------------ balancing
class Needle:
    """The needle as measured: falls away from the middle at a steady speed, a press moves it 15 degrees.
    What is on screen, and what a press does, comes `lag` seconds late."""

    def __init__(self, speed, lag=0.05, cooldown=0.0, swapped=False):
        self.a, self.speed, self.lag, self.cooldown, self.swapped = 1.0, speed, lag, cooldown, swapped
        self.due, self.past, self.last = [], [], -9.0

    def step(self, t, dt):
        for at, way in [d for d in self.due if d[0] <= t]:
            self.due.remove((at, way))
            if at - self.last >= self.cooldown:
                self.a, self.last = self.a + 15 * way, at
        self.a += math.copysign(self.speed * dt, self.a)
        self.past.append((t, self.a))

    def press(self, key, t):
        way = -1 if key == "q" else 1
        self.due.append((t + self.lag, -way if self.swapped else way))

    def seen(self, t):
        return next((a for at, a in reversed(self.past) if at <= t - self.lag), self.past[0][1])


@pytest.mark.parametrize("speed,cooldown", [(42, 0), (42, 0.2), (70, 0), (70, 0.12)])
@pytest.mark.parametrize("lag", [0.02, 0.05, 0.08])
@pytest.mark.parametrize("hidden", [False, True])
def test_keeps_the_needle_up_for_the_whole_countdown(speed, lag, cooldown, hidden):
    needle, ctl, widest = Needle(speed, lag, cooldown), nuke.Balancer(), 0
    for i in range(600):
        t = i / 60
        needle.step(t, 1 / 60)
        a = needle.seen(t)
        if hidden and -25 < a < 14:             # behind the fish, where the fish's own edge is read instead
            a = 59.0 if i % 3 else None
        key = ctl.look(a, t)
        if key:
            needle.press(key, t)
        widest = max(widest, abs(needle.a))
    assert widest < (75 if hidden else 60)      # it goes off at about 90


def test_swaps_the_keys_when_they_work_the_other_way_round():
    needle, ctl = Needle(42, 0.03, swapped=True), nuke.Balancer()
    for i in range(600):
        needle.step(i / 60, 1 / 60)
        key = ctl.look(needle.seen(i / 60), i / 60)
        if key:
            needle.press(key, i / 60)
        assert abs(needle.a) < 85
    assert ctl.flip == -1


# ------------------------------------------------------------ turning the camera back
class Turner:
    """A camera that turns with a right drag, `per_px` degrees per pixel."""

    def __init__(self, heading, per_px, floor=(200, 120, 60)):
        self.heading, self.per_px, self.floor = heading, per_px, floor

    def right_drag(self, dx, dy):
        self.heading = (self.heading + dx * self.per_px) % 360
        return True

    def look(self):
        img = compass(np.full((1080, 1920, 3), self.floor, np.uint8), self.heading)
        return camera.compass_look(crop(img, camera.compass_area(RECT)))


@pytest.mark.parametrize("before", [4, 48, 100, 200, 333])
@pytest.mark.parametrize("per_px", [0.385, -0.385, 0.2, 0.7])
def test_turns_back_to_the_same_heading(before, per_px):
    was = Turner(before, per_px).look()
    cam = Turner(before + 180, per_px, floor=(120, 60, 40))          # another scene behind the compass
    assert camera.turn_back(cam, was, cam.look, sleep=lambda s: None)
    assert abs((cam.heading - before + 180) % 360 - 180) <= 3


def test_leaves_the_camera_alone_when_it_already_looks_the_right_way():
    cam = Turner(30, 0.385)
    assert camera.turn_back(cam, cam.look(), cam.look, sleep=lambda s: None)
    assert cam.heading == 30


def test_turns_half_way_round_without_a_compass():
    cam = Turner(10, 0.385)
    assert camera.turn_back(cam, None, cam.look, sleep=lambda s: None) is None
    assert abs(cam.heading - 190) < 2


def test_never_turns_while_the_compass_is_hidden():
    """A reel hides the compass, so nothing says that the camera moved at all."""
    cam = Turner(30, 0.385)
    assert camera.turn_back(cam, cam.look(), lambda: None, sleep=lambda s: None) is False
    assert cam.heading == 30


def test_one_spoiled_reading_of_the_compass_is_no_reason_to_turn():
    cam, n = Turner(30, 0.385), iter(range(1000))
    other = Turner(210, 0.385).look()
    assert camera.turn_back(cam, cam.look(), lambda: cam.look() if next(n) else other, sleep=lambda s: None)
    assert cam.heading == 30


@pytest.mark.parametrize("hidden_after", [None, 8, 20])
def test_puts_the_camera_back_where_it_was_when_the_search_fails(hidden_after):
    """The compass never looks right again, or a reel comes up in the middle of the search and hides it."""
    cam, n = Turner(30, 0.385), iter(range(1000))
    blurred = np.random.default_rng(1).uniform(0, 60, cam.look().shape).astype(np.float32)

    def look():
        return None if hidden_after is not None and next(n) >= hidden_after else blurred
    assert camera.turn_back(cam, cam.look(), look, sleep=lambda s: None) is False
    assert abs((cam.heading - 30 + 180) % 360 - 180) < 1


# ------------------------------------------------------------ in the engine
class World:
    """One catch, then a nuke: the camera turns, the dial comes up, the rod is put away."""

    def __init__(self, speed=42, countdown=4.0):
        self.t0 = time.monotonic()
        self.needle, self.countdown = Needle(speed, 0.0), countdown
        self.heading, self.rod, self.keys, self.last = 20.0, True, [], None
        self.nuke_at, self.over, self.boom = None, None, False
        self.casts = []                          # (heading, rod out) at each cast

    def advance(self):
        now = time.monotonic()
        if self.nuke_at is not None and self.over is None and now >= self.nuke_at:
            if self.last is None:
                self.last, self.heading, self.rod = now, self.heading + 180, False
            self.needle.step(now, now - self.last)
            self.last = now
            if abs(self.needle.a) >= 90 or now - self.nuke_at >= self.countdown:
                self.over, self.boom = now, abs(self.needle.a) >= 90
        return now

    def image(self):
        now = self.advance()
        img = compass(fg.scene(), self.heading)
        cv2.rectangle(img, (650, 1010), (717, 1077), (30, 30, 30), -1)
        if self.rod:
            cv2.rectangle(img, (650, 1010), (717, 1077), (255, 255, 255), 1)
        if self.last is not None and self.over is None:
            dial(img, self.needle.a, fish=now - self.nuke_at > 0.5)
        return img


def play(monkeypatch, settings, seconds=22.0):
    from PySide6.QtWidgets import QApplication
    from test_live_engine import PROFILE, FakeInput
    app = QApplication.instance() or QApplication([])
    world = World()

    class Screen:
        def grab(self, region):
            return crop(world.image(), region).copy()

        def close(self):
            pass

    class Hands(FakeInput):
        def mouse_down(self):
            if self.guard():
                world.advance()
                world.casts.append((world.heading % 360, world.rod))
                if len(world.casts) == 3:
                    world.nuke_at = time.monotonic() + 0.4
            return super().mouse_down()

        def tap_key(self, name, press_ms=30):
            world.keys.append(name)
            if name in "qe":
                world.needle.press(name, time.monotonic())
            if name == "1":
                world.rod = not world.rod
            return super().tap_key(name, press_ms)

        def point_at(self, x, y):
            return self.guard()

        def scroll(self, n):
            return self.guard()

        def right_drag(self, dx, dy):
            world.heading += dx * 0.385
            return self.guard()

    monkeypatch.setattr(win32, "foreground_roblox", lambda: 1)
    monkeypatch.setattr(win32, "client_rect", lambda hwnd: RECT)
    monkeypatch.setattr(win32, "roblox_at", lambda x, y: True)
    monkeypatch.setattr(live_engine, "Grabber", Screen)
    monkeypatch.setattr(live_engine, "NUKE_BOOM_S", 0.5)
    eng = live_engine.LiveEngine()
    eng.input = Hands(eng._may_send)
    states = []
    eng.state_changed.connect(states.append)
    eng.configure(dict(PROFILE, casting=dict(PROFILE["casting"], max_wait_s=1), skills=settings))
    eng.start()
    end = time.monotonic() + seconds
    while time.monotonic() < end and len(world.casts) < 5:
        app.processEvents()
        time.sleep(0.02)
    eng.stop()
    app.processEvents()
    return world, states


def test_engine_balances_the_nuke_then_fishes_on_from_the_same_spot(monkeypatch):
    world, states = play(monkeypatch, {"nuke": True})
    assert MacroState.NUKE in states
    assert world.over is not None and not world.boom
    assert "q" in world.keys or "e" in world.keys
    assert len(world.casts) >= 4
    heading, rod = world.casts[-1]
    assert rod and abs((heading - 20 + 180) % 360 - 180) <= 4


def test_engine_only_puts_things_back_when_balancing_is_off(monkeypatch):
    world, _states = play(monkeypatch, {"nuke": False})
    assert world.boom and not {"q", "e"} & set(world.keys)
    heading, rod = world.casts[-1]
    assert rod and abs((heading - 20 + 180) % 360 - 180) <= 4
