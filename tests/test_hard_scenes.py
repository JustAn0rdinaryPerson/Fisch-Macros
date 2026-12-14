"""Detection over bright and busy backgrounds (snow, ice, lava, night, sparkles, glowing stripes),
the event banner, the hotbar and the text that floats over your head. All drawn by hand: no game
pictures in the repo. The scenes are hard on purpose, so a few misses are allowed per check; the
numbers below are what the detectors managed when this was written, and must not get worse."""
import numpy as np
import pytest

import fakegame as fg
import hardscenes as hs
from fisch_macro.core import vision as v

FISH = "#454958"
SEEDS = (0, 1)


@pytest.mark.parametrize("name", sorted(hs.SCENES))
def test_nothing_seen_on_a_bare_scene(name):
    for s in SEEDS:
        img = hs.SCENES[name](s)
        assert v.find_reel(img, FISH, 25) is None
        assert v.find_power_bar(img) is None
        assert not v.find_shake_buttons(img, "#3E445A", 25)


def test_reels_read_over_hard_scenes():
    styles = [fg.WHITE, fg.BROWN, "two_tone", "dark_purple", "gradient", "glass"]
    good = total = 0
    for name, scene in hs.SCENES.items():
        for s in SEEDS:
            base = scene(s)
            rng = np.random.default_rng(100 + s)
            for st in styles:
                bl, fx = int(rng.integers(575, 1089)), int(rng.integers(600, 1320))
                img = fg.styled_reel(base.copy(), st, bar_left=bl, fish_x=fx)
                r = v.find_reel(img, FISH, 25, background=base)
                total += 1
                good += bool(r and abs(r.fish_x - fx) <= 3 and r.bar_left is not None
                             and abs(r.bar_left - bl) <= 8 and abs(r.bar_right - (bl + 260)) <= 8)
    assert good / total >= 0.93, f"{good}/{total}"


def test_power_bar_over_hard_scenes():
    scenes = dict(hs.SCENES, stripes=hs.glow_stripes, green=hs.green_floor)
    good = total = 0
    for name, scene in scenes.items():
        for s in SEEDS:
            for fill in (0.3, 0.6, 0.9):
                p = v.find_power_bar(fg.power_bar(scene(s), fill))
                total += 1
                good += bool(p and abs(p.fill - fill) <= 0.06 and abs(p.x - 1135) <= 4)
    assert good / total >= 0.95, f"{good}/{total}"


def test_shake_over_hard_scenes():
    good = total = 0
    for name, scene in hs.SCENES.items():
        for s in SEEDS:
            rng = np.random.default_rng(100 + s)
            cx, cy = int(rng.integers(200, 1700)), int(rng.integers(150, 800))
            b = v.find_shake_buttons(hs.see_through_shake(scene(s), cx, cy), "#3E445A", 25)
            total += 1
            good += bool(b and abs(b[0].center[0] - cx) <= 6 and abs(b[0].center[1] - cy) <= 6)
    assert good / total >= 0.8, f"{good}/{total}"


def test_glowing_stripes_are_not_a_power_bar():
    for s in SEEDS:
        assert v.find_power_bar(hs.glow_stripes(s)) is None


def test_event_banner_is_ignored():
    img = hs.event_banner(fg.scene())
    assert v.find_reel(img, FISH, 25) is None
    assert v.find_power_bar(img) is None
    assert not v.find_shake_buttons(img, "#3E445A", 25)
    assert not v.find_catch_message(img)


def test_hotbar_is_not_a_reel():
    img = hs.hotbar(hs.lava(0))
    assert v.find_reel(img, FISH, 25) is None
    assert v.find_reel(img, FISH, 25, style="solid") is None


def test_power_bar_read_through_the_text_over_your_head():
    img = fg.power_bar(hs.snow(0), 0.8)
    img = hs.overhead_text_smear(img, y=500)
    p = v.find_power_bar(img)
    assert p is not None and abs(p.fill - 0.8) <= 0.06


@pytest.mark.parametrize("name", ["snow", "ice", "sparkles"])
def test_pale_tinted_track_with_a_pink_fish(name):
    img = hs.tinted_reel(hs.SCENES[name](0))
    r = v.find_reel(img, FISH, 25)
    assert r is not None and abs(r.fish_x - 958) <= 3
    assert r.bar_left is not None and abs(r.bar_left - 770) <= 8 and abs(r.bar_right - 1140) <= 8


@pytest.mark.parametrize("name", ["night", "sparkles"])
def test_yarncaster_style_reel(name):
    for bar_left, fish_x in ((571, 1095), (700, 760)):
        img = hs.yarn_reel(hs.SCENES[name](0), bar_left=bar_left, fish_x=fish_x, progress=0.2)
        r = v.find_reel(img, FISH, 25)
        assert r is not None and abs(r.fish_x - fish_x) <= 3, r
        assert r.bar_left is not None and abs(r.bar_left - bar_left) <= 8 and abs(r.bar_right - (bar_left + 316)) <= 8, r
        assert r.progress is not None and abs(r.progress - 0.2) <= 0.03, r
