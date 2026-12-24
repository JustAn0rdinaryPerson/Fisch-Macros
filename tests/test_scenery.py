"""Things on screen that are not the reel: the mouse pointer over it and a hunt event behind it."""
import cv2
import numpy as np
import pytest

from fisch_macro.core import reeldesign as rd
from fisch_macro.core import reellook, vision
from fisch_macro.core.live_engine import LiveEngine
from test_reel_designs import ALL, one, paint, screen

HAND = ((4, 0), (7, 0), (8, 8), (15, 9), (16, 11), (16, 17), (13, 21), (5, 21), (5, 18), (0, 12), (0, 10), (4, 11))
ARROW = ((0, 0), (0, 20), (5, 16), (9, 24), (12, 23), (9, 15), (15, 14))


def pointer(img, x, y, shape=HAND):
    """Roblox's pointer: white with a black outline, 17 x 22 px at 1080p."""
    out = img.copy()
    p = np.array(shape, np.int32) + (x, y)
    cv2.polylines(out, [p], True, (0, 0, 0), 3)
    cv2.fillPoly(out, [p], (255, 255, 255))
    return out


@pytest.mark.parametrize("shape", [HAND, ARROW])
@pytest.mark.parametrize("bar", [(255, 255, 255), (150, 60, 120)])
def test_the_pointer_is_wiped_off_a_bar(shape, bar):
    img = np.full((80, 200, 3), (60, 70, 60), np.uint8)
    img[20:60, 60:140] = bar
    for x in (52, 90, 130):
        clean = vision.without_pointer(pointer(img, x, 27, shape))
        assert np.abs(clean.astype(int) - img).max(axis=2).mean() < 1
        assert np.abs(clean[40].astype(int) - img[40]).max() < 40


def test_a_picture_without_a_pointer_stays_the_same():
    img = paint(one("Onirifalx"))
    assert vision.without_pointer(img) is img


@pytest.mark.parametrize("d", ALL, ids=lambda d: d.name)
def test_the_pointer_over_a_reel_is_not_read(d):
    s = paint(d, scene=(8, 8, 8))
    for x in (244, 412, 520, 610):
        r = d.read_strip(vision.without_pointer(pointer(s, x, 113)))
        assert r is not None
        assert abs(r[0] - 420) <= 4 and abs(r[1] - 250) <= 6 and abs(r[2] - 620) <= 6


def test_calibration_never_sees_the_pointer():
    s = screen(paint(one("Onirifalx")))
    assert np.array_equal(reellook.Frame(pointer(s, 1000, 912)).img, vision.without_pointer(pointer(s, 1000, 912)))
    f = reellook.label(pointer(s, 960 - rd.STRIP_W // 2 + 610, 912), (0, 0), 1.0, designs=(one("Onirifalx"),))
    assert abs(f.bar[1] - (960 - rd.STRIP_W // 2 + 620)) <= 6


def test_the_engine_never_sees_the_pointer():
    engine = LiveEngine()
    engine.configure({"rod": {"name": "Darkheart"}, "detection": {}})
    left = 960 - rd.STRIP_W // 2
    img = pointer(screen(paint(one("Darkheart"))), left + 610, 912)
    r = engine._find_reel(img, "#454958", 25, 1.0, [0, 0, 1920, 1080])
    assert abs(r.fish_x - (left + 420)) <= 4 and abs(r.bar_right - (left + 620)) <= 6


# ------------------------------------------------------------------ hunt events behind the reel
def hunt(shift=0):
    """The Megalodon hunt's ring: wide red stripes on dark water, a fish shape and its name."""
    s = np.full((rd.STRIP_H, rd.STRIP_W, 3), (52, 34, 38), np.uint8)
    for x in range(-rd.STRIP_H, rd.STRIP_W, 74):
        x += shift
        cv2.fillPoly(s, [np.array([(x, 0), (x + 36, 0), (x + 176, rd.STRIP_H), (x + 140, rd.STRIP_H)])], (12, 6, 150))
    cv2.fillPoly(s, [np.array([(500, 90), (560, 70), (590, 130), (520, 140)])], (150, 90, 90))
    cv2.putText(s, "Stingray", (470, 118), cv2.FONT_HERSHEY_SIMPLEX, 0.9, (190, 130, 140), 2, cv2.LINE_AA)
    return s


@pytest.mark.parametrize("shift", [0, 25, 50])
def test_a_hunts_stripes_and_names_are_no_reel(shift):
    s = hunt(shift)
    assert [d.name for d in ALL if d.read_strip(s)] == []
    look = vision.find_reel(screen(s), "#454958", 25)
    assert look is None or not look.bar_found


@pytest.mark.parametrize("d", ALL, ids=lambda d: d.name)
def test_a_hunt_behind_the_reel_is_not_read_as_part_of_it(d):
    """Dark bars end where a dark stripe goes on: the width the rod's control gives settles it.
    On the first look at a reel an end may be a stripe's edge beside the bar's, a few px off."""
    for shift in (0, 25, 50):
        for fish, left, right in ((420, 250, 620), (700, 330, 570)):
            r = d.read_strip(paint(d, fish, left, right, scene=hunt(shift)), hint=1.01 * (right - left))
            assert r is None or (abs(r[0] - fish) <= 4 and abs(r[1] - left) <= 15 and abs(r[2] - right) <= 15), r


def test_the_engine_tells_the_reader_the_width_the_rods_control_gives(monkeypatch):
    engine = LiveEngine()
    engine.configure({"rod": {"name": "Darkheart"}, "detection": {}})
    said = []
    monkeypatch.setattr(rd, "read", lambda *a, **k: said.append(k.get("hint")))
    img = screen(paint(one("Darkheart")))
    engine._find_reel(img, "#454958", 25, 1.0, [0, 0, 1920, 1080])
    assert said and 0.05 * rd.TRACK_W < said[0] < rd.TRACK_W
