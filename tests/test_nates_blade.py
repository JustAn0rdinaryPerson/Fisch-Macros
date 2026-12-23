"""Nate's Blade's reel: its bar's dark border was calibrated as the fish and the red glow as the bar."""
from pathlib import Path

import cv2
import numpy as np
import pytest

from fisch_macro.core import reellook, vision
from fisch_macro.core.calibration import ReelLearner
from fisch_macro.core.reellook import Frame, Palette, ReelLook
from fisch_macro.core.vision import Track

SHOTS = Path(__file__).parent / "fixtures" / "nates_blade"
FISH = "#454958"
# (picture, the track in it, fish x, bar left, bar right, progress), measured by hand
REAL = [("start.png", Track(51, 82, 30, 810, True), 420, 302, 538, 0.09),
        ("fish_outside.png", Track(50, 81, 32, 812, True), 330, 77, 314, 0.29),
        ("slash.png", Track(50, 85, 30, 810, True), 420, 263, 567, 0.33)]


def _screen(name: str, track: Track) -> tuple[np.ndarray, Track]:
    """The picture put where the reel sits on a 1920x1080 screen."""
    pic = cv2.imread(str(SHOTS / name))
    img = np.full((1080, 1920, 3), (110, 115, 135), np.uint8)
    x, y = 570 - track.left, 910 - track.top
    img[y:y + pic.shape[0], x:x + pic.shape[1]] = pic
    return img, Track(910, 910 + track.bottom - track.top, 570, 1350, True)


@pytest.mark.parametrize("name,track,fish,left,right,progress", REAL)
@pytest.mark.parametrize("scale", [1.0, 2 / 3, 4 / 3])
def test_the_real_parts_are_read(name, track, fish, left, right, progress, scale):
    img, at = _screen(name, track)
    if scale != 1.0:
        img = cv2.resize(img, None, fx=scale, fy=scale, interpolation=cv2.INTER_AREA)
    known = Track(*(int(round(v * scale)) for v in (at.top, at.bottom, at.left, at.right)), True)
    r = vision.find_reel(img, FISH, 25, scale, known)
    dx = 570 - track.left
    assert r is not None and r.bar_found and r.exact
    assert abs(r.fish_x / scale - (fish + dx)) <= 5
    assert abs(r.bar_left / scale - (left + dx)) <= 5
    assert abs(r.bar_right / scale - (right + dx)) <= 5
    assert r.progress == pytest.approx(progress, abs=0.02)


def test_a_new_reel_is_found_without_knowing_where():
    img, _ = _screen(*REAL[0][:2])
    r = vision.find_reel(img, FISH, 25)
    assert r.exact and abs(r.track.left - 570) <= 3 and abs(r.track.right - 1350) <= 3


def _bad_look() -> ReelLook:
    """What calibration saved on Dec 23: a 2 px "fish" in the bar's own reds, a bar with its glow."""
    bar = Palette(np.array([9, 10, 5233], np.int32), ["#AF2727", "#520303", "#942121", "#6C0404"])
    fish = Palette(np.array([4177], np.int32), ["#5C1919", "#B02727", "#770404"])
    return ReelLook(track=[570, 909, 1350, 940], solid=True, widths=[0.4308, 0.3667], bar=bar, fish=fish, fish_w=2.0)


def test_a_saved_look_with_the_border_as_the_fish_is_dropped():
    assert ReelLook.from_json(_bad_look().to_json()) is None
    good = _bad_look()
    good.fish, good.fish_w = Palette(np.array([4177], np.int32), ["#434B5B"]), 8.0
    assert ReelLook.from_json(good.to_json()) is not None


def _pool(n: int = 10) -> list[Frame]:
    out = []
    for name, track, *_ in REAL[:2]:
        img, at = _screen(name, track)
        out += [Frame(img[800:1030, 500:1420].copy(), (500, 800), reel=1,
                      known=Track(at.top - 800, at.bottom - 800, at.left - 500, at.right - 500, True))
                for _ in range(n)]
    return out


def test_calibration_learns_the_yellow_fish_and_the_real_bar():
    learner = ReelLearner(expected_width=0.3)
    learner._learn(_pool(), 1.0, 1080, "", "")
    look = learner.look
    assert look is not None and look.score == 1.0 and look.matches_stats
    assert look.fish_w >= 10 and look.fish.colors[0].startswith("#FF")
    assert look.bar_symbol is None and look.fish_symbol is None       # the spiked wheel is no symbol


def test_reference_shots_with_wrong_labels_are_read_again(monkeypatch):
    frames = _pool(6)
    for f in frames:          # as saved: the "fish" on the bar's left border, the bar with its glow
        r = reellook.label(f.img, f.origin, 1.0, FISH, 25, "", f.known)
        f.track, f.fish, f.bar, f.known = r.track, float(r.bar[0]) + 1, (r.bar[0], r.bar[1] + 75), None
    monkeypatch.setattr("fisch_macro.core.shots.load_refs", lambda folder: (frames, 1.0))
    learner = ReelLearner(expected_width=0.3)
    assert learner.learn_from_refs("unused", wait=True)
    assert learner.look is not None and learner.look.matches_stats and learner.look.fish_w >= 10


def test_other_reels_are_not_taken_for_it():
    img = np.full((1080, 1920, 3), (110, 115, 135), np.uint8)
    img[909:940, 572:1348] = (40, 24, 30)                 # a solid purple track
    img[909:940, 800:1100] = (90, 60, 120)
    img[895:950, 950:962] = (62, 223, 255)
    assert vision.find_blade_reel(img, Track(909, 940, 572, 1348, True)) is None
