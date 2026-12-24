"""The smart reel controller, the bar model, the minigame tracker and the reel bar scan."""
import random

import fakegame as fg
import steerbench
from fisch_macro.core import vision
from fisch_macro.core.minigame import MinigameTracker
from fisch_macro.core.reel import BarModel, FinishLine, ProgressTrail, Pwm, ReelController, SmartController, flip_point
from fisch_macro.core.reel import RHYTHM_BEAT_S, RHYTHM_LIMIT_S, RHYTHM_SLOW_S, RhythmController, rhythm_rod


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


def test_bar_rests_on_the_end_when_the_fish_is_there():
    ctl = SmartController(BarModel())
    assert ctl.update(0.0, 0.05, 0.0, 0.3) is False      # fish at the left end: rest the bar on that end
    ctl.held = False
    assert ctl.update(0.0, 0.95, 0.7, 1.0) is True       # fish at the right end: keep it pressed there
    ctl = SmartController(BarModel())
    assert ctl.update(0.0, 0.9, 0.0, 0.3) is True        # pinned left, fish far right: go get it


def test_flip_point_and_finish_line():
    assert flip_point("Dreambreaker") == 0.40 and flip_point("Flimsy Rod") is None and flip_point("") is None
    _, let_go = _play([0.93, 0.95, 0.97, 0.995])         # one full reading is not enough
    assert not any(let_go)
    _, let_go = _play([0.93, 0.95, 0.97, 0.999, 0.999, 0.97])      # two in a row: done, and a wobble keeps it done
    assert let_go == [False] * 4 + [True, True]
    _, let_go = _play([0.5, 0.995, 0.7, 0.995])
    assert not any(let_go)
    _, let_go = _play([0.94, 0.95, 0.96] + [None] * 10)  # solid bar right after 96%: full
    assert let_go[-1]


def _play(readings, fps=60):
    """Feeds one reading per frame. Returns the finish line and, per frame, whether it let go."""
    f = FinishLine()
    return f, [f.update(p, i / fps) for i, p in enumerate(readings)]


def test_one_wrong_high_reading_does_not_turn_unreadable_frames_into_a_full_bar():
    # Santa's Wishkeeper (Dec 23): let go three times in one reel, once at about two thirds full.
    _, let_go = _play([0.93, None, None, None, 0.96, 0.94])
    assert not any(let_go)
    _, let_go = _play([0.66, 0.92] + [None] * 60 + [0.67])
    assert not any(let_go)
    _, let_go = _play([0.66, 1.0, 1.0, 1.0, 0.66])       # a few full misreads from far below
    assert not any(let_go)


def test_a_reel_that_stays_open_after_it_read_full_is_steered_again():
    f, let_go = _play([0.66] * 10 + [1.0] * 300)
    assert 85 <= sum(let_go) <= 95, sum(let_go)          # a second and a half, once
    assert not let_go[-1] and f.full and "still open" in f.false_alarm
    f, let_go = _play(([1.0] * 20 + [0.94] * 5) * 20)    # in short bursts: the same time in all
    assert sum(let_go) <= 95, sum(let_go)
    f, let_go = _play([0.66] + [1.0] * 10 + [0.66] * 60 + [1.0] * 100)      # back down and steady: wrong ...
    assert sum(let_go) <= 30 and not any(let_go[40:]) and "66%" in f.false_alarm      # ... not trusted again


def test_a_closing_reel_is_not_steered_while_its_bar_empties():
    # Nate's Blade (Dec 23): full, unreadable for 0.7 s, then 22% and emptying. Pressing then casts the rod.
    rise = [0.80 + i * 0.003 for i in range(61)]
    empty = [0.22 - i * 0.008 for i in range(28)]
    for gap in ([None] * 42, []):                        # ... or straight from 98% down
        f, let_go = _play(rise + gap + empty)
        assert all(let_go[len(rise) + len(gap):]) and not f.false_alarm
        assert not any(let_go[:len(rise)])
    steps = rise + [0.8, 0.6, 0.4, 0.2, 0.05, 0.0, 0.0]     # down over a few frames
    assert all(_play(steps)[1][-5:])


def test_progress_taken_near_the_end_is_steered_on():
    f, let_go = _play([0.80 + i * 0.003 for i in range(61)] + [0.60] * 60)     # a boss takes a third of it
    assert sum(let_go) <= 24 and not let_go[-1]
    f, let_go = _play([0.80 + i * 0.003 for i in range(67)] + [0.94 - i * 0.001 for i in range(60)])   # the fish got out
    assert not let_go[-1] and not f.false_alarm


def test_a_bar_that_is_unreadable_from_92_percent_on_is_steered_until_it_can_be_full():
    # Nate's Blade (Dec 23, 21:18): let go at 92%, and the reel stayed open for 4 more seconds.
    rise = [0.80 + i * 0.002 for i in range(61)]         # 12% a second: 6% more takes 0.5 s
    _, let_go = _play(rise + [None] * 60)
    held = let_go.index(True) - len(rise)
    assert 26 <= held <= 34, held


def test_a_real_catch_lets_go_once_until_the_reel_closes():
    # As in the Dec 13 recording: fills up, turns solid for 0.2 s, then empties as the reel slides away.
    f, let_go = _play([i / 400 for i in range(320, 387)] + [None] * 12 + [0.12, 0.03, 0.0])
    changes = [i for i in range(1, len(let_go)) if let_go[i] != let_go[i - 1]]
    assert len(changes) == 1 and all(let_go[75:]), changes
    assert not f.false_alarm
    # A rod whose slash jumps straight to full counts too.
    _, let_go = _play([0.7] * 5 + [1.0] * 12)
    assert let_go[-1]


def test_progress_trail_keeps_the_log_short():
    trail = ProgressTrail()
    for i in range(121):
        trail.add(i / 60, None if i == 60 else i / 200)
    assert trail.summary() == "0.0s:0 0.5s:15 1.0s:? 1.5s:45 2.0s:60"
    assert trail.recent().split()[-1] == "60" and len(trail.recent().split()) == 8


def test_no_clicking_while_the_fish_sits_at_an_end():
    for fish in (0.03, 0.97):
        ctl, dt, half, x, v, held, toggles = SmartController(BarModel()), 1 / 60, 0.15, 0.5, 0.0, False, 0
        for i in range(600):
            v += (2.2 if held else -2.2) * dt
            x += v * dt
            if x - half < 0:
                x, v = half, -0.2 * v
            if x + half > 1:
                x, v = 1 - half, -0.2 * v
            new = ctl.update(i * dt, fish, x - half, x + half)
            toggles += i > 120 and new != held
            held = new
        assert toggles == 0 and abs(fish - x) <= half


def test_catch_message_with_a_pale_teal_name():
    assert vision.find_catch_message(fg.catch_message(fg.dark_scene(), "Crackfin Minnow", fg.PALE_TEAL))
    assert vision.find_catch_message(fg.catch_message(fg.scene(), "Crackfin Minnow", fg.PALE_TEAL))


def test_pale_snow_next_to_white_is_not_a_catch_message():
    img = fg.scene()
    img[820:900, 500:1400] = fg.PALE_TEAL              # pale ice...
    img[840:870, 600:880] = (250, 250, 250)            # ...beside white snow, with no dark outline
    assert not vision.find_catch_message(img)


def test_glitch_filter_skips_one_off_jumps_only():
    from fisch_macro.core.reel import GlitchFilter
    g = GlitchFilter()
    assert g.ok(0.5, 0.4, 0.6) and g.ok(0.52, 0.41, 0.61)
    assert not g.ok(0.95, 0.41, 0.61)                    # the fish "jumps" for a frame: skipped
    assert g.ok(0.53, 0.42, 0.62)                        # back to normal
    assert not g.ok(0.53, 0.0, 0.1) and not g.ok(0.53, 0.0, 0.1)
    assert g.ok(0.53, 0.0, 0.1)                          # still there after 2 frames: it is real
    assert g.skipped_total == 3
    assert g.ok(0.55, 0.0, 0.3)                          # the bar growing is fine


def play_requiem(push=2.2, fall=2.2, fish_speed=0.0, fast_fish=False, fps=60, seed=1, bar=0.4, secs=None):
    """The Requiem's reel: progress from the fish being in the bar plus every press and release there.
    Returns (times the button changed, share of time on the fish, the controller, seconds to fill)."""
    rnd = random.Random(seed)
    dt, half = 1 / fps, bar / 2
    x, v, fish, target, change = 0.5, 0.0, 0.5, 0.5, 0.0
    swim = 0.45 if fast_fish else 0.15
    ctl, held, changed, fill, on, i = RhythmController(BarModel()), False, -9.0, 0.2, 0, 0
    changes, queue = [], [False] * 3        # a press shows in the game about 50 ms later
    while (fill < 1 if secs is None else i * dt < secs) and i * dt < 60:
        t = i * dt
        i += 1
        if t >= change:
            target, change = rnd.uniform(0.05, 0.95), t + rnd.uniform(0.8, 2.0)
        fish += max(-swim * dt, min(swim * dt, target - fish))
        queue.append(held)
        v += (push if queue.pop(0) else -fall) * dt
        x += v * dt
        if not half <= x <= 1 - half:
            x, v = min(1 - half, max(half, x)), -0.2 * v
        inside = abs(fish - x) <= half
        on += inside
        fill += (1 + fish_speed) / 6.8 * dt * (1 if inside else -1)
        ctl.note_progress(t, fill if secs is None else None, inside)
        new = ctl.beat_step(t, fish, x - half, x + half, held, t - changed)
        if new != held:
            changes.append(t)
            held, changed = new, t
            fill += (0.02 if fish_speed <= -0.5 else 0.05) * inside
    return changes, on / i, ctl, i * dt


def test_requiem_rhythm_is_steady_and_never_too_fast():
    assert rhythm_rod("Requiem") and not rhythm_rod("Remembrance") and not rhythm_rod("")
    assert RHYTHM_LIMIT_S + 0.04 <= RHYTHM_BEAT_S < RHYTHM_SLOW_S
    for push, fall in ((1.0, 1.0), (1.3, 1.3), (2.2, 2.2)):       # what real rods measure, and the default
        for fast, least in ((False, 0.95), (True, 0.8)):
            for seed in range(4):
                changes, on, ctl, _ = play_requiem(push, fall, fast_fish=fast, seed=seed, secs=15)
                gaps = [b - a for a, b in zip(changes, changes[1:])]
                assert min(gaps) >= ctl.beat - 1e-6
                assert sum(gaps) / len(gaps) <= ctl.beat + 0.35, (push, fall, fast)    # and it keeps going
                assert on >= least, (push, fall, fast, seed, on)


def test_requiem_speeds_up_only_when_the_fish_does_not_lock_the_progress():
    changes, _on, ctl, secs = play_requiem(fish_speed=0.0)
    assert ctl.beat == RHYTHM_BEAT_S and secs < 5
    for speed in (-0.5, -0.9):
        changes, _on, ctl, _ = play_requiem(fish_speed=speed)
        assert ctl.beat == RHYTHM_SLOW_S
        assert min(b - a for a, b in zip(changes, changes[1:])) >= RHYTHM_SLOW_S - 1e-6


# ------------------------------------------------------------------ steering on a late, uneven picture
def _smart(gain=0.8, dead_px=8, prediction=0.2, push=1.3, fall=1.3):
    from fisch_macro.core import live_engine
    ctl = SmartController(BarModel(push, fall))
    live_engine._set_smart(ctl, {"sensitivity": gain / 1.6, "prediction": prediction, "dead_zone_px": dead_px}, 776)
    return ctl


def test_steering_stays_centered_when_frames_are_slow():
    """Dec 23 (Santa's Wishkeeper, Nate's Blade): 15 to 23 frames a second. Steering on where the bar was
    put it 34 to 48 px off on average, moving away from the fish a fifth of the time."""
    r = steerbench.average(_smart, fps=20, read_s=0.045)
    assert r.off * 776 < 24 and r.away < 0.06 and r.inside > 0.98


def test_steering_makes_up_for_a_late_screen():
    r = steerbench.average(_smart, fps=45, delay=0.1)
    assert r.off * 776 < 22 and r.away < 0.04
    assert abs(r.ctl.model.delay - 0.1) < 0.025          # measured, not told


def test_a_bar_on_a_resting_fish_is_hardly_clicked():
    r = steerbench.average(_smart, fps=50)
    assert r.changes < 4 and r.off * 776 < 20


def test_push_and_fall_are_measured_right_at_any_frame_rate():
    for fps, read_s in ((20, 0.045), (50, 0.012)):
        m = steerbench.play(_smart(push=2.2, fall=2.2), fps=fps, read_s=read_s, push=1.5, fall=0.9).ctl.model
        assert abs(m.push - 1.5) < 0.35 and abs(m.fall - 0.9) < 0.3, (fps, m.push, m.fall)


def test_looking_ahead_is_kept_short():
    """Most profiles had learned to aim 0.36 s ahead: every time the fish turned, the bar went on the old way."""
    assert _smart(prediction=1.0).lookahead <= 0.12


def test_an_unread_bar_is_carried_on_with_the_presses_made():
    ctl = _smart()
    x, v, held = 0.5, 0.0, False
    for i in range(12):                                  # falling to the left, let go all the while
        ctl.update(i * 0.02, 0.45, x - 0.2, x + 0.2, held=False, changed_at=-1.0, acts_at=i * 0.02)
        v -= 1.3 * 0.02
        x += v * 0.02
    # The guess given for it says it stands still: it does not, and must be caught before it passes the fish.
    assert ctl.update(0.26, 0.45, 0.3, 0.7, held=False, changed_at=-1.0, acts_at=0.26, bar_seen=False)


def test_a_new_aim_is_not_taken_for_a_fast_fish():
    ctl = _smart()
    for i in range(10):
        ctl.update(i * 0.02, 0.4, 0.2, 0.6)
    ctl.update(0.2, 0.7, 0.2, 0.6)                       # a dodge: aim over there from now on
    assert ctl._fish_speed(0.2) == 0.0
