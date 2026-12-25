"""The Black Fairy: its reel's glass bar, and Space on Soul Judgement's knife. The scenes are drawn here, at
1920x1080 size, with the colors and places measured on real reels."""
import time

import cv2
import numpy as np
import pytest

from fisch_macro.core import blackfairy as bf
from fisch_macro.core import live_engine, reeldesign, win32
from fisch_macro.core import reeldesign as rd
from fisch_macro.core.vision import Track

# picture: fish, bar left, bar right (screen px), progress; the places are the ones of real reels
REELS = {"middle": (962, 759, 1152, 0.20), "left": (758, 602, 994, 0.465),
         "at the end": (672, 572, 965, 0.52), "fish near the cross": (791, 585, 979, 0.55)}
TRACK = Track(909, 940, 572, 1348)
SCENE = (62, 50, 48)
DESIGN = next(d for d in reeldesign.designs() if d.name == "Black Fairy")


def stripes(h, w, color=(10, 5, 190)):
    """A hunt's circle on the sea (the Megalodon's): slanted stripes behind everything."""
    y, x = np.mgrid[:h, :w]
    img = np.full((h, w, 3), SCENE, np.uint8)
    img[(x + 1.4 * y) % 74 < 34] = color
    return img


def reel(name, color=(10, 5, 190)):
    """The reel's strip, drawn: a dark guitar neck with strings, a dark glass bar with a thin light line
    along its top and a light strip at both ends, a cross on the bar's middle, and the dagger."""
    fish, left, right, fill = REELS[name]
    fish, left, right = fish - 502, left - 502, right - 502
    s = stripes(rd.STRIP_H, rd.STRIP_W, color).astype(np.float32)
    s[96:158, 40:880] = (24, 24, 26)
    for y in (113, 120, 127, 134):
        s[y, 70:846] = (60, 66, 70)
    glass = s[105:146, left:right]
    glass[:] = 0.8 * np.array((38, 38, 40)) + 0.2 * np.array((60, 50, 80))
    s[105:107, left:right] = (92, 104, 96)
    for i, v in enumerate((92, 80, 72, 70, 56, 44)):
        s[107:146, left + i] = s[107:146, right - 1 - i] = v
    middle = (left + right) // 2
    s[114:124, middle - 26:middle + 26] = (40, 70, 76)
    s[108:148, middle - 7:middle + 7] = (24, 50, 54)
    x0, x1, y0, y1 = DESIGN.box
    s[y0 - 3:y1 + 2, x0:x1] = rd._along(DESIGN.empty, x1 - x0)
    cut = int((x1 - x0) * fill)
    s[y0 - 3:y1 + 2, x0:x0 + cut] = rd._along(DESIGN.fill, cut)
    for (r0, r1), colors, w in zip(((60, 106), (106, 146), (146, 180)), DESIGN.fish, DESIGN.fish_weight):
        for i in np.flatnonzero(w > 0.1):
            s[r0:r1, fish - rd.FISH_HALF + i] = colors[i]
    return s.clip(0, 255).astype(np.uint8)


def blade():
    """The knife's place, drawn without its line: the blade with a light back, three holes and a dark handle,
    and the white Space key in a dark diamond under the middle hole."""
    img = stripes(200, 540)
    shape = np.array([[45, 91], [62, 50], [110, 16], [160, 9], [379, 9], [379, 91]], np.int32)
    cv2.fillPoly(img, [shape], (44, 46, 45))
    cv2.fillPoly(img, [np.array([[262, 30], [379, 30], [379, 91], [240, 91]], np.int32)], (108, 114, 110))
    img[9:30, 160:379] = (140, 146, 144)
    cv2.fillPoly(img, [np.array([[45, 91], [62, 58], [84, 82], [90, 91]], np.int32)], (214, 218, 216))
    img[12:62, 380:500] = (28, 34, 36)
    img[62:84, 380:415] = (20, 24, 26)
    for x in (209, 341):
        cv2.ellipse(img, (x, 50), (9, 6), 0, 0, 360, (12, 10, 14), -1)
    cv2.ellipse(img, (276, 51), (14, 22), 0, 0, 360, (4, 3, 5), -1)
    diamond = np.array([[276, 110], [318, 151], [276, 192], [234, 151]], np.int32)
    cv2.fillPoly(img, [diamond], (26, 34, 38))
    cv2.polylines(img, [diamond], True, (120, 140, 140), 1)
    img[144:158, 252:301] = (250, 250, 250)
    img[146:148, 265:288] = (40, 40, 40)
    return img


def screen(name="middle", knife=None, scale=1.0, color=(10, 5, 190)):
    img = np.full((1080, 1920, 3), SCENE, np.uint8)
    img[799:1061, 502:1418] = reel(name, color)
    if knife is not None:
        img[569:769, 690:1230] = knife
    return img if scale == 1.0 else cv2.resize(img, None, fx=scale, fy=scale, interpolation=cv2.INTER_AREA)


def at(scale):
    return Track(*(int(round(v * scale)) for v in (909, 940, 572, 1348)))


LINE = [(69, 64, 39), (7, 2, 6, 2, 3), (12, 25, 42, 40)]        # the line's columns over the blade, as measured


def with_line(img, x):
    """The line drawn with its middle `x` px from the middle of the hole."""
    img = img.copy()
    col = np.array([v for part in LINE for v in part], np.float32)
    left = 276 + x - 5
    for i in range(int(left), int(left) + len(col) + 1):
        if 0 <= i < img.shape[1]:
            share = np.interp(i - left, np.arange(len(col)), col)
            img[1:104, i] = share
    return img


# ------------------------------------------------------------------ the reel
@pytest.mark.parametrize("scale", [1.0, 2 / 3, 4 / 3])
@pytest.mark.parametrize("name", REELS)
def test_the_reel_is_read(name, scale):
    fish, left, right, progress = REELS[name]
    r = reeldesign.read(screen(name, scale=scale), reeldesign.for_rod("Black Fairy"), scale)
    assert r is not None and r.exact
    assert abs(r.fish_x / scale - fish) <= 5
    assert abs(r.bar_left / scale - left) <= 4 and abs(r.bar_right / scale - right) <= 4
    assert r.progress == pytest.approx(progress, abs=0.03)


@pytest.mark.parametrize("color", [SCENE, (170, 140, 60), (225, 215, 190), (10, 5, 230)])
@pytest.mark.parametrize("name", REELS)
def test_the_scene_behind_makes_no_difference(name, color):
    """The Megalodon's red striped circle is a hunt on the sea, not the rod."""
    fish, left, right, _p = REELS[name]
    r = reeldesign.read(screen(name, color=color), reeldesign.for_rod("Black Fairy"), 1.0)
    assert r is not None and abs(r.fish_x - fish) <= 5 and abs(r.bar_left - left) <= 4 and abs(r.bar_right - right) <= 4


def test_no_red_of_the_hunt_was_learned():
    d = next(d for d in reeldesign.designs() if d.name == "Black Fairy")
    for colors in (d.bar, d.track, d.left, d.right, d.fill, d.empty):
        assert (colors[:, 2] - colors[:, :2].max(axis=1)).max() < 25


@pytest.mark.parametrize("x, y", [(700, 925), (1050, 915), (1260, 920), (962, 700), (860, 610)])
def test_the_mouse_pointer_is_not_part_of_it(x, y):
    img = screen("middle", with_line(blade(), -188))
    hand = np.array([[0, 0], [5, 1], [6, 9], [14, 11], [14, 20], [4, 21], [-3, 12]]) + (x, y)
    cv2.fillPoly(img, [hand.astype(np.int32)], (255, 255, 255))
    r = reeldesign.read(img, reeldesign.for_rod("Black Fairy"), 1.0)
    assert r is not None and abs(r.fish_x - 962) <= 5 and abs(r.bar_left - 759) <= 4 and abs(r.bar_right - 1152) <= 4
    k = bf.find_knife(img, TRACK)
    assert k is None or k.line is None or abs(k.line + 188) <= 3


def test_the_other_skin_keeps_its_own_design():
    assert {d.name for d in reeldesign.for_rod("Black Fairy")} == {"Black Fairy", "Black Fairy (Bitter Bass)"}


# ------------------------------------------------------------------ the knife
@pytest.mark.parametrize("scale", [1.0, 2 / 3, 4 / 3])
@pytest.mark.parametrize("line", [-188, -60, -11, 0, 40])
def test_the_line_on_the_knife_is_found(line, scale):
    k = bf.find_knife(screen(knife=with_line(blade(), line), scale=scale), at(scale), scale)
    assert k is not None and k.line == pytest.approx(line, abs=2)


@pytest.mark.parametrize("name", REELS)
def test_no_knife_no_press(name):
    assert bf.find_knife(screen(name), TRACK) is None


def test_a_blade_without_the_space_icon_is_not_enough():
    img = with_line(blade(), -11)
    img[125:180] = SCENE
    assert bf.find_knife(screen(knife=img), TRACK) is None


def test_the_icon_without_the_blade_is_not_enough():
    img = with_line(blade(), -11)
    img[:105] = SCENE
    assert bf.find_knife(screen(knife=img), TRACK) is None


def test_a_knife_without_its_line_has_none():
    k = bf.find_knife(screen(knife=blade()), TRACK)
    assert k is not None and k.line is None


@pytest.mark.parametrize("x", range(-200, 101, 4))
def test_the_line_is_found_all_along_the_blade(x):
    k = bf.find_knife(screen(knife=with_line(blade(), x)), TRACK)
    assert k is not None and k.line is not None and abs(k.line - x) <= 3


def test_the_knife_is_hidden_from_the_boss_watcher():
    img = screen(knife=with_line(blade(), -11))
    out = bf.without_knife(img, TRACK, 1.0)
    assert not out[569:769, 690:1230].any()
    assert (out[769:] == img[769:]).all() and img[600, 800].any()


# ------------------------------------------------------------------ when to press
def cross(speed=335.0, way=1, fps=60, jitter=0.0, seed=1, seen_from=0.0, lead=bf.PRESS_LEAD_S):
    """Runs the timing on one knife as the game plays it: the line crosses once at a steady speed, 235 px
    before the hole to 240 px past it, and only the part over the blade is seen. `lead`: how long the game
    really takes. Returns where the line is when each press lands, and where it was when it was sent."""
    rng = np.random.default_rng(seed)
    judge = bf.SoulJudgement()
    out, t = [], 0.0
    while t < 475 / speed:
        x = way * (speed * t - 235)
        line = x + rng.normal(0, 0.7) if bf.SPAN[0] < x < bf.SPAN[1] and t >= seen_from else None
        wait = judge.update(t, bf.Knife(line), 1 / fps)
        if wait is not None:
            out.append(way * (speed * (t + wait + lead) - 235))
        t += 1 / fps + rng.uniform(0, jitter)
    return out


@pytest.mark.parametrize("fps, jitter", [(60, 0.0), (60, 0.012), (30, 0.01), (144, 0.0)])
@pytest.mark.parametrize("way", [1, -1])
@pytest.mark.parametrize("speed", [320, 335, 341, 670])
def test_the_press_lands_on_the_hole_once(speed, way, fps, jitter):
    """Measured on videos at 320 to 341 px/s, from either side; twice that is only to be safe."""
    for seed in range(20):
        hits = cross(speed, way, fps, jitter, seed)
        assert len(hits) == 1 and abs(hits[0]) <= bf.CENTER_HALF


@pytest.mark.parametrize("way", [1, -1])
@pytest.mark.parametrize("lead", [0.005, 0.02, 0.06, 0.075])
def test_a_faster_or_slower_game_is_still_hit(lead, way):
    hits = cross(way=way, lead=lead)
    assert len(hits) == 1 and abs(hits[0]) <= bf.CENTER_HALF


@pytest.mark.parametrize("way", [1, -1])
def test_a_line_seen_too_late_is_still_pressed_on_the_blade(way):
    """It crosses once, so there is no better moment to wait for: +10% beats nothing."""
    hits = cross(way=way, seen_from=0.8)
    assert len(hits) == 1 and 0 < way * hits[0] < 120


def test_each_new_knife_gets_its_own_press():
    judge, presses, t = bf.SoulJudgement(), 0, 0.0
    for _ in range(2):
        for i in range(60):
            presses += judge.update(t, bf.Knife(-190 + 5 * i), 1 / 60) is not None
            t += 1 / 60
        for _ in range(60):
            assert judge.update(t, None, 1 / 60) is None
            t += 1 / 60
    assert presses == 2 and judge.shown == 2


def test_a_moment_unseen_is_still_the_same_knife():
    judge, presses = bf.SoulJudgement(), 0
    for i in range(75):
        k = None if i % 9 == 0 else bf.Knife(-190 + 335 * i / 60)
        presses += judge.update(i / 60, k, 1 / 60) is not None
    assert presses == 1 and judge.shown == 1


def test_nothing_is_pressed_without_a_line():
    judge = bf.SoulJudgement()
    assert all(judge.update(i / 60, bf.Knife(None), 1 / 60) is None for i in range(200))


def test_the_gain_tells_the_middle_from_the_rest():
    judge = bf.SoulJudgement()
    judge._trail = [(0.9, -10.0), (1.0, -2.0)]
    judge.note_press(1.0, 0.2)
    judge.note_progress(1.2, 0.3)
    assert judge.centers == 0
    judge.note_progress(1.8, 0.78)
    assert judge.centers == 1


@pytest.mark.parametrize("gap", [1 / 60, 1 / 30, 1 / 20, 0.07])
@pytest.mark.parametrize("way", [1, -1])
def test_slow_frames_still_press_on_the_middle(gap, way):
    for first in np.linspace(0, gap, 12, endpoint=False):
        judge, t, wait = bf.SoulJudgement(), float(first), None
        while wait is None and t < 1.4:
            wait = judge.update(t, bf.Knife(way * (335 * t - 235)), 1 / 60)      # it asks for 60 a second
            t += gap
        assert wait is not None
        assert abs(335 * (t - gap + wait + bf.PRESS_LEAD_S) - 235) <= bf.CENTER_HALF


def test_a_waiting_press_is_dropped_when_the_reel_ends():
    taps = []
    p = bf.Presser(taps.append)
    p.press_in(0.15)
    p.close()
    time.sleep(0.25)
    assert taps == []
    p = bf.Presser(taps.append)
    p.press_in(0.0)
    time.sleep(0.05)
    p.close()
    assert taps == ["space"]


# ------------------------------------------------------------------ the engine
def test_the_engine_reels_and_presses_space_on_the_knife(monkeypatch):
    from PySide6.QtWidgets import QApplication

    from tests.test_live_engine import PROFILE, FakeInput
    app = QApplication.instance() or QApplication([])
    bare = blade()
    knives = {x: screen("middle", with_line(bare, x)) for x in range(-240, 241, 2)}
    plain, empty = screen("middle"), np.full((1080, 1920, 3), SCENE, np.uint8)
    t0 = []

    def line(t):                                # knives from 1.2 s and 3.2 s, one from each side
        for start, way in ((1.2, 1), (3.2, -1)):
            if start <= t < start + 1.4:
                return way * (335 * (t - start) - 235)
        return None

    class Grab:
        def __init__(self):
            t0.append(time.monotonic())

        def grab(self, region):
            t = time.monotonic() - t0[0]
            x = line(t)
            img = empty if t < 0.3 or t > 5.0 else plain if x is None else knives[int(round(x / 2)) * 2]
            a, b, w, h = region
            return img[b:b + h, a:a + w].copy()

        def close(self):
            pass
    monkeypatch.setattr(win32, "foreground_roblox", lambda: 1)
    monkeypatch.setattr(live_engine, "Grabber", Grab)
    eng = live_engine.LiveEngine()
    eng.input = FakeInput(eng._may_send)
    taps = []
    eng.input.tap_key = lambda name, press_ms=30: taps.append((name, time.monotonic() - t0[0])) or True
    eng.configure(dict(PROFILE, rod={"name": "Black Fairy"}, reel=dict(PROFILE["reel"], timeout_s=20)))
    eng.start()
    end = time.monotonic() + 5.0
    while time.monotonic() < end:
        app.processEvents()
        time.sleep(0.02)
    eng.stop()
    app.processEvents()
    spaces = [t for n, t in taps if n == "space"]
    assert len(spaces) == 2, taps
    for t in spaces:
        assert abs(line(t + bf.PRESS_LEAD_S)) <= bf.CENTER_HALF + 6      # a busy test machine wobbles a little
    assert eng.input.mouse_held is False


def test_other_rods_never_look_for_the_knife():
    assert bf.is_black_fairy("Black Fairy") and bf.is_black_fairy("Flimsy Rod", "black fairy 2")
    assert not bf.is_black_fairy("Fabulous Rod", "Main")
