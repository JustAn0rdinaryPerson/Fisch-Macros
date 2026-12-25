"""The rods whose meter fills while the button is held, and the ones with things to catch (core/skills.py,
ChargeController in core/reel.py). Scenes are drawn here with the places, sizes, colors and speeds measured
on showcase videos."""
import random
import time

import cv2
import numpy as np
import pytest

from fisch_macro.core import skills
from fisch_macro.core.reel import BOUNCE, BarModel, ChargeController, SmartController
from tests.test_live_engine import slow_clock  # noqa: F401 (a slower clock where the machine is slow)
from tests.test_rod_games import px, run_engine, scene, view

FILLED, EMPTY = (225, 200, 245), (102, 82, 120)


def meter(img, left, right, margin, charge, y=892, fish=None):
    a, b = px(left), px(right)
    inset = margin * (b - a)
    x0, x1 = int(round(a + inset)), int(round(b - inset))
    img[y:y + 4, x0:x1] = EMPTY
    img[y:y + 4, x0:x0 + int(round(charge * (x1 - x0)))] = FILLED
    if fish is not None:
        img[y - 6:950, px(fish) - 3:px(fish) + 3] = (90, 70, 60)
    return img


# ------------------------------------------------------------------ the charge meter
@pytest.mark.parametrize("margin,y", [(0.072, 891), (0.142, 896)])
@pytest.mark.parametrize("scale", [1.0, 1.3333])
def test_the_meter_is_read(margin, y, scale):
    for charge in (0.0, 0.2, 0.5, 0.8, 1.0):
        img = meter(scene(), 0.3, 0.6, margin, charge, y, fish=0.42)
        assert skills.read_meter(view(img, scale), 0.3, 0.6, margin) == pytest.approx(charge, abs=0.04)


def play(ctl, seed, push=2.2, fall=2.2, half=0.15, fps=60, lag=0.04, seconds=15, piece=None, charge=True):
    """A made-up reel. Returns (share of the time with the fish in the bar, good releases, pieces sent)."""
    r = random.Random(seed)
    x = fish = goal = 0.5
    v = turn = began = level = 0.0
    rate, changed = 2.0, -9.0
    held = real = False
    inside = good = pieces = 0
    todo = []
    for i in range(seconds * fps):
        t = i / fps
        if t >= turn:
            goal, turn = r.uniform(0.08, 0.92), t + r.uniform(0.6, 1.6)
        fish += max(-0.3 / fps, min(0.3 / fps, goal - fish))
        h = half * (1 - 0.1 * min(3.5, t - began)) if piece and real else half
        up = (t - began) * rate
        level = 0.0 if not real else up if up <= 1 else max(0.0, 3 - 2 * up)
        if charge:
            ctl.note(None if piece else level, held, t - changed)
            want = ctl.beat_step(t, fish, x - h, x + h, held, t - changed)
        else:
            want = ctl.update(t, fish, x - h, x + h)
        if want != held:
            held, changed = want, t
            todo.append((t + lag, want))
        while todo and todo[0][0] <= t:
            _, now_held = todo.pop(0)
            if real and not now_held:
                good += level >= 0.8 and abs(fish - x) <= h
                pieces += int((t - began) / 0.5)
            if now_held and not real:
                began, rate = t, r.uniform(1.4, 3.2)
            real = now_held
        v += (push if real else -fall) / fps
        x += v / fps
        if not h <= x <= 1 - h:
            x, v = min(max(x, h), 1 - h), -BOUNCE * v          # as the game's bar does
        inside += abs(fish - x) <= h
    return inside / (seconds * fps), good, pieces


@pytest.mark.parametrize("push,fall,half,least", [(2.2, 2.2, 0.15, 10), (4.0, 3.0, 0.12, 4)])
def test_it_lets_go_at_the_right_charge_and_keeps_the_fish(push, fall, half, least):
    runs = [play(ChargeController(BarModel(), 0.1), s, push, fall, half) for s in range(3)]
    plain = [play(SmartController(BarModel()), s, push, fall, half, charge=False) for s in range(3)]
    assert np.mean([r[0] for r in runs]) >= 0.92
    assert np.mean([r[1] for r in runs]) >= least                      # in 15 s
    assert np.mean([r[1] for r in runs]) >= 2.5 * np.mean([r[1] for r in plain])


def test_presents_are_held_for_half_a_second():
    runs = [play(ChargeController(BarModel(), 0.05, 0.5, 7), s, piece=0.5) for s in range(3)]
    plain = [play(SmartController(BarModel()), s, piece=0.5, charge=False) for s in range(3)]
    assert np.mean([r[0] for r in runs]) >= 0.92
    assert np.mean([r[2] for r in runs]) >= 2 * np.mean([r[2] for r in plain])


def test_something_light_behind_the_bar_is_not_the_meter():
    ctl = ChargeController(BarModel())
    for i in range(2, 20):
        ctl.note(1.0, True, i / 60)
        assert ctl._filling(i / 60) is None


# ------------------------------------------------------------------ falling things
def star(img, x, y, color=(120, 130, 240), r=28):
    a = np.arange(10) * np.pi / 5 - np.pi / 2
    rr = np.where(np.arange(10) % 2 == 0, r, r * 0.5)
    pts = np.stack([x + rr * np.cos(a), y + rr * np.sin(a)], axis=1).round().astype(np.int32)
    cv2.fillPoly(img, [pts], color)
    return img


def present(img, x, y):
    cv2.rectangle(img, (int(x) - 26, int(y) - 24), (int(x) + 26, int(y) + 24), (30, 25, 215), -1)
    cv2.rectangle(img, (int(x) - 5, int(y) - 24), (int(x) + 5, int(y) + 24), (50, 165, 230), -1)
    return img


@pytest.mark.parametrize("kind,draw,speed", [(skills.Shells, star, 395), (skills.RedPresents, present, 1000)])
@pytest.mark.parametrize("scale", [1.0, 1.3333])
def test_the_bar_goes_under_what_falls_and_keeps_the_fish(kind, draw, speed, scale):
    game, aims = kind(), []
    fish, half = 0.5, 0.15
    for i in range(80):
        t = i / 60
        y = 520 + speed * t
        img = scene()
        if y < 905:
            draw(img, px(0.68), y)
        game.look(view(img, scale), t, 1 / 60)
        aims.append(game.steer(t, fish, 0.35, 0.65, fish))
    moved = [a for a in aims if a != fish]
    assert game.shown == 1 and len(moved) >= 10
    assert all(abs(a - 0.68) <= half and abs(a - fish) <= half for a in moved)
    assert aims[-1] == fish                                            # and back


def test_what_is_too_far_from_the_fish_is_left_alone():
    game = skills.Shells()
    for i in range(30):
        t = i / 60
        game.look(view(star(scene(), px(0.9), 520 + 395 * t)), t, 1 / 60)
        assert game.steer(t, 0.3, 0.15, 0.45, 0.3) == 0.3
    assert game.shown == 1


def test_what_does_not_fall_is_not_caught():
    game = skills.RedPresents()
    for i in range(60):
        game.look(view(present(scene(), px(0.6), 700 + i % 3)), i / 60, 1 / 60)
        assert game.steer(i / 60, 0.5, 0.35, 0.65, 0.5) == 0.5


# ------------------------------------------------------------------ the harpoon's marks and the fruit
def mark(img, x, fill):
    cv2.circle(img, (x, 870), 21, fill, -1)
    cv2.circle(img, (x, 870), 21, (60, 8, 0), 3)
    cv2.line(img, (x, 856), (x, 876), (60, 8, 0), 4)
    cv2.circle(img, (x, 884), 2, (60, 8, 0), -1)
    return img


@pytest.mark.parametrize("scale", [1.0, 1.3333])
def test_the_bar_waits_where_the_harpoon_lands(scale):
    game, aims = skills.Harpoons(), []
    for i in range(120):
        t = i / 60
        img = scene((150, 90, 70))
        if t < 1.0:                                                    # it goes light and dark
            mark(img, px(0.3), (235, 85, 75) if i // 15 % 2 else (140, 55, 45))
        game.look(view(img, scale), t, 1 / 60)
        aims.append(game.steer(t, 0.5, 0.35, 0.65, 0.5))
    assert game.shown == 1
    # From soon after it shows until the last harpoon is down, 0.65 s after it is gone; they land up to 0.035
    # beside it.
    assert all(abs(a - 0.3) <= 0.15 - 0.025 and abs(a - 0.5) <= 0.15 for a in aims[10:97])
    assert aims[110] == 0.5


def test_a_mark_on_a_dark_screen_is_seen():
    """Dec 24: with the player dying on a dark red screen, the mark's dark ring didn't stand out."""
    game = skills.Harpoons()
    for i in range(12):
        fill = (140, 49, 51) if i % 2 else (211, 70, 59)
        game.look(view(mark(scene((24, 26, 44)), px(0.67), fill)), i / 20, 1 / 20)
    assert game.shown == 1 and len(game._marks) == 1 and abs(game._marks[0]["x"] - 0.67) < 0.01


def test_the_bar_goes_along_with_a_fish_that_leaves_the_mark():
    """Dec 24: the bar stayed at the mark as the fish swam off, and the fish got out for 0.7 s."""
    def aims(speed):
        game = skills.Harpoons()
        for i in range(20):
            t = i / 20
            game.look(view(mark(scene((150, 90, 70)), px(0.25), (235, 85, 75))), t, 1 / 20)
            fish = 0.5 + speed * max(0.0, t - 0.6)
            aim = game.steer(t, fish, fish - 0.2, fish + 0.2, fish)
        return aim, fish
    aim, fish = aims(0.0)
    assert fish - aim > 0.08                             # at rest: the mark is in the bar as well
    aim, fish = aims(0.3)
    assert abs(fish - aim) < 0.08                        # swimming off: the bar is nearly back on it


def test_the_bar_touches_the_fruit_near_the_fish():
    game = skills.Fruit()
    img = scene()
    cv2.circle(img, (px(0.7), 926), 20, (200, 80, 140), -1)            # grapes
    cv2.ellipse(img, (px(0.05), 926), (18, 24), 0, 0, 360, (70, 215, 250), -1)
    img[905:944, px(0.35):px(0.65)] = 240
    for i in range(10):
        game.look(view(img), i / 60, 1 / 60)
        aim = game.steer(i / 60, 0.5, 0.35, 0.65, 0.5)
    assert game.shown == 2
    assert 0.53 <= aim <= 0.62 and aim + 0.15 >= 0.7 - skills.Fruit.HALF    # touches it, with the fish well inside
    for i in range(10, 14):                                            # the bar is on it: eaten
        aim = game.steer(i / 60, 0.5, aim - 0.05, aim + 0.25, 0.5)
        game.look(view(img), i / 60, 1 / 60)
    assert game.steer(14 / 60, 0.5, 0.42, 0.72, 0.5) == 0.5


def test_nothing_is_found_in_an_empty_scene():
    for color in ((70, 62, 66), (200, 170, 150), (60, 90, 60), (190, 100, 60)):
        for kind in (skills.Shells, skills.RedPresents, skills.Harpoons, skills.Fruit):
            assert not kind().find(view(scene(color)))


def test_which_rods():
    for rod, kind in (("Cupid's Bow", skills.CupidCharge), ("Maelstrom", skills.Charge), ("Santa's Wishkeeper", skills.Presents),
                      ("Lemonade Serenade", skills.HoldDrops), ("Starshell Rod", skills.Shells),
                      ("Santa's Miracle Rod", skills.RedPresents), ("Halibut Harpoon", skills.Harpoons),
                      ("Fruitline", skills.Fruit)):
        assert type(skills.for_rod(rod)) is kind
    assert skills.for_rod("Cupid's Embrace") is None


# ------------------------------------------------------------------ in the engine
def test_the_engine_reads_the_meter_and_lets_go(monkeypatch):
    """That the engine wires it all up. How well it is timed is tested above, where no slow machine gets in the way."""
    from tests import test_live_engine
    from tests.fakegame import styled_reel
    made, read, let_go = [], [], []
    note, released = ChargeController.note, skills.Charge.released
    monkeypatch.setattr(ChargeController, "note", lambda self, charge, held, since: (
        read.append(charge or 0.0), note(self, charge, held, since))[1])
    monkeypatch.setattr(skills.Charge, "released", lambda self, charge: (let_go.append(charge), released(self, charge))[1])

    class Remembered(test_live_engine.FakeInput):
        def __init__(self, *a, **kw):
            super().__init__(*a, **kw)
            made.append(self)

        def set_held(self, hold):
            if hold != self.mouse_held:
                self.changed_at = time.monotonic()                     # as the real one does
            super().set_held(hold)
    monkeypatch.setattr(test_live_engine, "FakeInput", Remembered)
    s = {"t": 0.0, "x": 0.5, "v": 0.0, "level": 0.0}
    asked = [(-1.0, False)]                                            # the game shows a press 0.05 s later

    def picture(t):
        asked.append((t, bool(made and made[-1].mouse_held)))
        while s["t"] < t:
            held = next(h for at, h in reversed(asked) if at + 0.05 <= s["t"] or at < 0)
            s["t"] += 0.004
            s["v"] += (2.2 if held else -2.2) * 0.004
            s["x"] += s["v"] * 0.004
            if not 0.2 <= s["x"] <= 0.8:
                s["x"], s["v"] = min(max(s["x"], 0.2), 0.8), 0.0
            if held:
                s["level"] += 2.0 * 0.004
            else:
                s["level"] = 0.0
        left = s["x"] - 0.2
        img = styled_reel(scene(), (235, 235, 235), bar_left=px(left), bar_w=310, fish_x=px(0.5))
        return meter(img, left, left + 0.4, 0.142, min(1.0, s["level"]))
    run_engine(monkeypatch, picture, "Maelstrom", 8.0)
    assert max(read) >= 0.4 and let_go, (max(read), let_go)
