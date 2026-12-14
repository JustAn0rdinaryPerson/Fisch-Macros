"""The smart reel controller, the bar model, the minigame tracker and the reel bar scan."""
import random

import fakegame as fg
from fisch_macro.core import vision
from fisch_macro.core.minigame import MinigameTracker
from fisch_macro.core.reel import BarModel, Pwm, ReelController, SmartController


def simulate(kind, push=3.0, fall=2.0, fish_kind="fast", secs=15, fps=60, seed=1):
    """A simple model of the game's bar: holding speeds it up to the right, letting go to the left."""
    rnd = random.Random(seed)
    dt, half = 1 / fps, 0.15
    x, v, fish, target, change = 0.5, 0.0, 0.5, 0.5, 0.0
    speed = {"calm": 0.15, "fast": 0.45}[fish_kind]
    ctl = SmartController(BarModel()) if kind == "smart" else ReelController(kind, 0.5, 0.2, 8)
    pwm = Pwm()
    held, prev, toggles, inside = False, None, 0, 0
    for i in range(int(secs * fps)):
        t = i * dt
        if t >= change:
            target, change = rnd.uniform(0.05, 0.95), t + rnd.uniform(0.8, 2.0)
        fish += max(-speed * dt, min(speed * dt, target - fish))
        v += (push if held else -fall) * dt
        x += v * dt
        if x - half < 0:
            x, v = half, -0.2 * v
        if x + half > 1:
            x, v = 1 - half, -0.2 * v
        if kind == "smart":
            new = ctl.update(t, fish, x - half, x + half)
        else:
            new = pwm.step(ctl.update((fish - x) * 778, 0.3 * 778, dt, x * 778))
        toggles += prev is not None and new != prev
        prev = held = new
        inside += abs(fish - x) <= half
    return inside / (secs * fps), toggles / secs, ctl


def test_smart_controller_stays_on_the_fish_with_few_clicks():
    on, clicks, ctl = simulate("smart")
    old_on, old_clicks, _ = simulate("proportional")
    assert on >= 0.9 and on > old_on
    assert clicks < 0.7 * old_clicks         # far less clicking


def test_bar_model_measures_the_rod():
    _on, _clicks, ctl = simulate("smart", push=4.0, fall=1.5)
    assert abs(ctl.model.push - 4.0) < 0.8 and abs(ctl.model.fall - 1.5) < 0.4
    assert ctl.model.samples >= 5


def test_tracker_needs_the_old_message_gone_before_counting_an_instant_catch():
    now = [0.0]
    tr = MinigameTracker(clock=lambda: now[0])
    msg = fg.catch_message(fg.scene())
    plain = fg.scene()
    tr.set_phase("casting")
    assert not tr.instant_catch(msg)          # the last catch's message is still up
    now[0] = 0.5
    assert not tr.instant_catch(plain)
    now[0] = 1.0
    assert not tr.instant_catch(plain)        # gone long enough: armed
    now[0] = 1.2
    assert tr.instant_catch(msg)
    assert tr.last_outcome.caught and tr.last_outcome.how == "instant"


def test_catch_message_found_only_for_a_catch():
    assert vision.find_catch_message(fg.catch_message(fg.scene()))
    assert vision.find_catch_message(fg.catch_message(fg.dark_scene()))
    assert not vision.find_catch_message(fg.reel(fg.scene(), 851, 960))
    assert not vision.find_catch_message(fg.dark_scene())


def test_bar_scan_and_hint():
    img = fg.styled_reel(fg.dark_scene(), "two_tone")
    r = vision.find_reel(img, "#454958", 25)
    colors, frac = vision.bar_signature(img, r.track, (r.bar_left, r.bar_right))
    assert len(colors) == 2 and abs(frac - 260 / 778) < 0.02
    r2 = vision.find_reel(img, "#454958", 25, bar_hint=colors)
    assert (r2.bar_left, r2.bar_right) == (r.bar_left, r.bar_right)
