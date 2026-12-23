"""The weather icons, level and money in the bottom right corner must never read as part of fishing.

Behind that writing the game draws a dark fish silhouette in nearly the shake button's color. On Dec 21
the two together passed as a shake button: calibration learned the corner's look and the macro then
clicked it until the shake timed out, cast after cast."""
import cv2
import numpy as np
import pytest

import fakegame as fg
import hardscenes as hs
from fisch_macro.core import bosses, castlook
from fisch_macro.core import vision as v

COLOR = "#3E445A"
LINES = ("Level 1621", "304,250,161 C$", "61,709 Peppermints")


def corner(img, lines=2, dy=0):
    """The corner as the game draws it at 1080p: the silhouette, the icons, then the level and one
    line per currency, all right-aligned. More currencies push the level up."""
    h, w = img.shape[:2]
    cv2.ellipse(img, (w - 72, h - 118), (69, 67), 0, 0, 360, (90, 68, 62), -1)
    base = h - 14 + dy
    for i, text in enumerate(reversed(LINES[:lines + 1])):
        y = base - i * 42
        (tw, _), _ = cv2.getTextSize(text, cv2.FONT_HERSHEY_DUPLEX, 1.05, 2)
        cv2.putText(img, text, (w - 15 - tw, y), cv2.FONT_HERSHEY_DUPLEX, 1.05, (20, 40, 50), 5, cv2.LINE_AA)
        cv2.putText(img, text, (w - 15 - tw, y), cv2.FONT_HERSHEY_DUPLEX, 1.05, (225, 245, 255), 2, cv2.LINE_AA)
    y = base - (lines + 1) * 42 - 6
    for x in (w - 113, w - 72, w - 31):
        cv2.circle(img, (x, y), 9, (250, 250, 250), 2, cv2.LINE_AA)
        cv2.line(img, (x - 15, y + 13), (x + 15, y + 13), (250, 250, 250), 2, cv2.LINE_AA)
    return img


LAYOUTS = [(n, dy) for n in (1, 2) for dy in range(-24, 25, 4)]


def _old_filled_disk(img):
    """A round blob of the button's color with some white in it: all that used to be asked."""
    mask = cv2.morphologyEx(v.color_mask(img, COLOR, 25), cv2.MORPH_CLOSE,
                            cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (9, 9)))
    for c in cv2.findContours(mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)[0]:
        x, y, w, h = cv2.boundingRect(c)
        if 105 <= w <= 150 and 105 <= h <= 150 and cv2.contourArea(c) >= 0.85 * cv2.contourArea(cv2.convexHull(c)):
            return v.Box(x, y, w, h)
    return None


def test_the_drawn_corner_is_a_real_trap():
    assert sum(_old_filled_disk(corner(hs.SCENES["snow"](0), n, dy)) is not None for n, dy in LAYOUTS) >= 10


@pytest.mark.parametrize("name", list(hs.SCENES) + ["water"])
def test_level_and_money_are_not_a_shake_button(name):
    scene = hs.SCENES[name](0) if name in hs.SCENES else fg.scene()
    for lines, dy in LAYOUTS:
        img = corner(scene.copy(), lines, dy)
        assert not v.find_shake_buttons(img, COLOR, 25), (lines, dy)


def test_level_and_money_are_not_a_shake_button_in_a_smaller_window():
    for lines, dy in LAYOUTS:
        img = corner(hs.SCENES["snow"](0), lines, dy)
        small = cv2.resize(img, None, fx=0.75, fy=0.75, interpolation=cv2.INTER_AREA)
        assert not v.find_shake_buttons(small, COLOR, 25, 0.75), (lines, dy)


@pytest.mark.parametrize("where", [(1850, 1000), (1800, 960), (1700, 1010), (1840, 850), (1500, 1000)])
def test_a_real_button_near_the_corner_is_still_found(where):
    """Nothing is cut out of the picture: the button can show anywhere, the corner included."""
    img = hs.see_through_shake(fg.scene(), *where)
    found = v.find_shake_buttons(img, COLOR, 25)
    assert found and np.hypot(found[0].center[0] - where[0], found[0].center[1] - where[1]) <= 8


def test_a_look_learned_from_the_corner_is_thrown_away():
    """Installs that already learned the corner drop it when their settings load."""
    img = corner(hs.SCENES["snow"](0), 2)
    box = _old_filled_disk(img)
    assert box is not None
    assert castlook.learn_shake([(img, box)] * 3, 1.0) is None
    cx, cy, half = *box.center, 65
    mask = castlook._light(img[cy - half:cy + half, cx - half:cx + half])
    bad = castlook.ShakeLook(130, mask, 0.875, 3)
    assert castlook.ShakeLook.from_json(bad.to_json()) is None


def test_a_learned_button_look_does_not_match_the_corner():
    samples = []
    for s in range(3):
        img = hs.see_through_shake(fg.scene(), 400 + 300 * s, 300 + 100 * s)
        samples.append((img, v.find_shake_buttons(img, COLOR, 25)[0]))
    look = castlook.learn_shake(samples, 1.0)
    for lines, dy in LAYOUTS:
        assert not look.find(corner(hs.SCENES["snow"](0), lines, dy)), (lines, dy)


def test_the_corner_changes_no_other_reading():
    """The reel, both Waraxe reels, the power bar and the catch message read the same with it."""
    reel = fg.styled_reel(fg.scene(), "glass")
    pictures = [fg.scene(), reel, fg.power_bar(fg.scene(), 0.5), fg.catch_message(fg.scene().copy())]
    for img in pictures:
        if img is None:
            continue
        for lines in (1, 2):
            with_hud = corner(img.copy(), lines)
            for read in (lambda p: v.find_reel(p, "#434B5B", 25), lambda p: v.find_dual_reels(p, "#434B5B", 25),
                         v.find_power_bar, v.find_catch_message):
                assert read(with_hud) == read(img)


def test_the_corner_coming_back_is_not_a_boss_warning():
    """The corner hides during a reel and shows again at its end, inside the strip watched for warnings."""
    def notes(draw):
        spot = bosses.WarningSpotter()
        scene = hs.SCENES["night"](0)
        for i in range(12):
            img = draw(scene.copy()) if i >= 8 else scene
            spot.look(img[690:1080], (909 - 690, 940 - 690), (572, 1348), 1.0, i / 30)
        return spot.all_seen()
    assert not notes(corner)
    # Something new on the right that isn't in the corner still counts.
    assert notes(lambda p: cv2.rectangle(p, (1400, 760), (1520, 840), (40, 40, 250), -1))
