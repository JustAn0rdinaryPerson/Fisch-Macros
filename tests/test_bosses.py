"""Boss fights during the reel: the wiki list, spotting attacks, learning warnings, dodging, the book."""
import json
import math

import numpy as np
import pytest

from fisch_macro.core import bosses, events
from fisch_macro.core.reel import BarModel, SmartController
from fisch_macro.core.reeltrack import ReelTracker

FPS = 60
DT = 1 / FPS


# ------------------------------------------------------------------ the list from the wiki
def test_every_boss_says_what_it_does_what_to_watch_for_and_what_the_macro_does():
    cat = bosses.catalog()
    assert len(cat) >= 20
    group_keys = {k for k, _ in bosses.groups()}
    for b in cat:
        assert b.group in group_keys, b
        assert b.does and b.look_out and b.macro, b.name
    names = {f for b in cat for f in b.fish}
    for fish in ("Legionnaire Lamprey", "Helios Sunray", "Tidecrasher Archon", "Kerauno Wyrm", "Styx Angler",
                 "Olympian Devil", "Megalodon", "Scylla", "The Kraken", "Skeletal Leviathan", "Frostwyrm"):
        assert fish in names, fish


def test_boss_hunts_are_real_event_ids():
    ids = set(events.ids())
    for b in bosses.catalog():
        if b.hunt:
            assert b.hunt in ids, (b.name, b.hunt)


@pytest.mark.parametrize("name, boss", [
    ("Megalodon", "megalodon"), ("Shiny Ancient Megalodon", "megalodon"), ("Big Scylla", "scylla"),
    ("Kraken", "kraken"), ("Prismize Olympian Devil", "olympian_devil"), ("Skeletal Leviathan", "leviathan"),
])
def test_a_caught_fish_is_matched_to_its_boss(name, boss):
    assert bosses.boss_for_fish(name).id == boss


def test_ordinary_fish_are_not_bosses():
    assert bosses.boss_for_fish("Christmas Tree Trout") is None
    assert bosses.boss_for_fish("") is None


# ------------------------------------------------------------------ spotting attacks
def feed(w, frames, start=0.0):
    """frames: (progress, fish, bar_left, bar_right, held). Returns the time after the last frame."""
    t = start
    for p, fish, left, right, held in frames:
        w.note_progress(t, p, (left, right) if left is not None else None)
        w.update(t, fish, left, right, held, p)
        t += DT
    return t


def steady(n, p0, rate=0.015, fish=0.5, left=0.35, right=0.65):
    """Hovering on the fish (tapping), progress changing at rate per second (0.015: a boss at -90%)."""
    return [(min(1.0, p0 + rate * i * DT), fish, left, right, i % 2 == 0) for i in range(n)]


def test_a_rampage_is_seen_as_one_attack_that_took_progress():
    w = bosses.BossWatcher()
    t = feed(w, steady(60, 0.55))
    t = feed(w, steady(60, 0.3), start=t)          # 55% -> 30% in a blink
    kinds = [e.kind for e in w.reel.events]
    assert kinds == ["hit"], kinds
    assert w.reel.events[0].amount == pytest.approx(0.25, abs=0.03)
    t = feed(w, steady(60, 0.31), start=t)
    assert w.finish(t).is_boss                     # filling at a boss's -90%


def test_one_misread_frame_is_not_an_attack():
    w = bosses.BossWatcher()
    frames = steady(60, 0.3)
    frames[30] = (0.05,) + frames[30][1:]
    feed(w, frames)
    assert not w.reel.events


def test_progress_draining_normally_is_not_an_attack():
    w = bosses.BossWatcher()
    feed(w, steady(120, 0.6, rate=-0.3, fish=0.9))   # the fish got out: progress falls 30% a second
    assert not w.reel.events


def test_a_caught_reel_emptying_is_not_an_attack():
    w = bosses.BossWatcher()
    t = feed(w, steady(60, 0.9, rate=0.1))
    feed(w, [(0.0, 0.5, 0.35, 0.65, False)] * 10, start=t)
    assert not w.reel.events


def test_a_shrunken_bar_after_a_hit_is_a_squeeze_and_pauses_learning():
    w = bosses.BossWatcher()
    t = feed(w, steady(60, 0.3))
    t = feed(w, steady(5, 0.2), start=t)                                   # the hit
    t = feed(w, steady(110, 0.2, left=0.42, right=0.58), start=t)          # bar 47% smaller for ~1.8 s
    assert w.squeezed and w.effect_on(t)
    t = feed(w, steady(20, 0.65), start=t)
    assert not w.squeezed
    sq = [e for e in w.reel.events if e.kind == "squeeze"]
    assert sq and sq[0].amount == pytest.approx(0.47, abs=0.05)
    assert 1.6 <= sq[0].duration <= 2.2
    assert not w.effect_on(t + 1.0)


def bar_path(n, x0, v0, accel):
    out, x, v = [], x0, v0
    for _ in range(n):
        out.append(x)
        v += accel * DT
        x += v * DT
    return out


def test_holding_while_the_bar_flies_the_other_way_is_a_lock():
    w = bosses.BossWatcher()
    t = 0.0
    for x in bar_path(30, 0.5, 0.0, 2.2):          # holding: the bar speeds up to the right, as it should
        w.update(t, x, x - 0.15, x + 0.15, True)
        t += DT
    assert not w.effect_on(t)
    last = x
    for x in bar_path(50, last, -0.6, 0.0):         # Kraken: flung left while the button is held
        w.update(t, x, x - 0.15, x + 0.15, True)
        t += DT
    assert w.effect_on(t)
    for x in bar_path(40, x, -0.6, 2.2):            # free again: holding brings it back
        w.update(t, x, x - 0.15, x + 0.15, True)
        t += DT
    w.finish(t)
    assert [e.kind for e in w.reel.events] == ["lock"]


def test_normal_hold_and_release_with_momentum_is_not_a_lock():
    w = bosses.BossWatcher()
    t, x, v = 0.0, 0.3, 0.0
    for i in range(600):
        held = (i // 40) % 2 == 0                  # long holds and releases, the bar swinging back and forth
        a = 2.2 if held else -2.2
        v += a * DT
        x += v * DT
        if x < 0.16 or x > 0.84:
            x, v = max(0.16, min(0.84, x)), 0.0
        w.update(t, x, x - 0.15, x + 0.15, held)
        t += DT
    w.finish(t)
    assert not [e for e in w.reel.events if e.kind == "lock"]


def test_progress_falling_with_the_fish_in_the_bar_is_a_reversal():
    w = bosses.BossWatcher()
    t = feed(w, steady(60, 0.4))
    t = feed(w, steady(60, 0.645, rate=-0.15), start=t)     # red bar: draining with the fish inside
    t = feed(w, steady(30, 0.5), start=t)
    w.finish(t)
    assert "reverse" in [e.kind for e in w.reel.events]


# ------------------------------------------------------------------ warnings and dodging
TRACK = (220, 252)          # rows of the track in the strip
TRACK_X = (572, 1348)


def strip(warn: tuple[int, int] | None = None, color=(40, 40, 230), zone="above"):
    img = np.full((420, 1920, 3), (90, 60, 30), np.uint8)       # dark blue water
    img[TRACK[0]:TRACK[1], TRACK_X[0]:TRACK_X[1]] = (20, 20, 20)
    if warn is not None:
        y0, y1 = (120, 200) if zone == "above" else (300, 360)
        img[y0:y1, warn[0]:warn[1]] = color                      # a red warning mark
    return img


def run_attack(w, t, warn_px, bar=(0.38, 0.62), hit=True, warn_s=0.9):
    """A warning shows over warn_px for warn_s, then (maybe) a hit lands while the bar is at bar."""
    for _ in range(10):
        w.look(strip(), TRACK, TRACK_X, 1.0, t)
        w.note_progress(t, 0.5, bar)
        t += DT
    n = int(warn_s * FPS)
    for _ in range(n):
        w.look(strip(warn_px), TRACK, TRACK_X, 1.0, t)
        w.note_progress(t, 0.5, bar)
        t += DT
    for _ in range(6):
        w.look(strip(), TRACK, TRACK_X, 1.0, t)
        w.note_progress(t, 0.3 if hit else 0.5, bar)
        t += DT
    for _ in range(30):
        w.look(strip(), TRACK, TRACK_X, 1.0, t)
        w.note_progress(t, 0.3 if hit else 0.5, bar)
        t += DT
    return t


def test_a_warning_that_comes_before_hits_is_learned_and_then_dodged():
    spot = bosses.WarningSpotter()
    w = bosses.BossWatcher(spot)
    warn = (900, 1000)                       # over the middle of the reel, where the bar is
    t = run_attack(w, 0.0, warn)
    t = run_attack(w, t, warn)
    learned = spot.confirmed_now()
    assert len(learned) == 1 and learned[0].zone == "above" and learned[0].hits == 2
    assert learned[0].trusted
    # Next reel: the learned warning is known from the start.
    spot2 = bosses.WarningSpotter(learned)
    w2 = bosses.BossWatcher(spot2)
    t = 0.0
    for _ in range(10):
        w2.look(strip(), TRACK, TRACK_X, 1.0, t)
        t += DT
    for _ in range(5):
        w2.look(strip(warn), TRACK, TRACK_X, 1.0, t)
        t += DT
    a = (warn[0] - TRACK_X[0]) / (TRACK_X[1] - TRACK_X[0])
    b = (warn[1] - TRACK_X[0]) / (TRACK_X[1] - TRACK_X[0])
    fish = (a + b) / 2
    target = w2.steer_target(t, fish, fish - 0.12, fish + 0.12)
    assert target <= a - 0.12 or target >= b + 0.12, (target, a, b)
    assert w2.reel.dodges == 1
    # Gone: back to the fish.
    for _ in range(20):
        w2.look(strip(), TRACK, TRACK_X, 1.0, t)
        t += DT
    assert w2.steer_target(t, fish, fish - 0.12, fish + 0.12) == fish
    assert w2.reel.dodged == 1


def test_something_showing_far_from_the_bar_gets_no_credit_for_a_hit():
    spot = bosses.WarningSpotter()
    w = bosses.BossWatcher(spot)
    t = run_attack(w, 0.0, (600, 680), bar=(0.7, 0.95))
    run_attack(w, t, (600, 680), bar=(0.7, 0.95))
    assert not spot.confirmed_now()


def test_an_untrusted_warning_is_not_dodged():
    spot = bosses.WarningSpotter([bosses.Warning("above", 0, 220, 230, hits=1, seen=1)])
    w = bosses.BossWatcher(spot)
    t = 0.0
    for img in [strip()] * 10 + [strip((900, 1000))] * 5:
        w.look(img, TRACK, TRACK_X, 1.0, t)
        t += DT
    assert w.steer_target(t, 0.47, 0.35, 0.59) == 0.47


def test_the_water_moving_is_not_a_warning():
    spot = bosses.WarningSpotter()
    rng = np.random.default_rng(1)
    t = 0.0
    for _ in range(120):
        img = strip()
        img = np.clip(img.astype(np.int16) + rng.integers(-12, 12, img.shape), 0, 255).astype(np.uint8)
        spot.look(img, TRACK, TRACK_X, 1.0, t)
        t += DT
    assert not spot._seen


# ------------------------------------------------------------------ the bar and the rod's learning
def test_tracker_takes_the_shrunken_bar_as_it_is_during_an_attack():
    tr = ReelTracker()
    t = 0.0
    for _ in range(20):
        tr.update(t, 0.5, 0.35, 0.65)
        t += DT
    # The bar shrinks with its left edge in place: normally rebuilt to full width (a hidden edge).
    est = tr.update(t, 0.45, 0.35, 0.50)
    assert est.fixed and est.bar_right == pytest.approx(0.65, abs=0.01)
    t += DT
    tr.resize_until = t + 0.3
    est = tr.update(t, 0.45, 0.35, 0.50)
    assert not est.fixed
    assert est.bar_right - est.bar_left == pytest.approx(0.15, abs=0.01)


def test_smart_controller_learns_nothing_while_told_not_to():
    model = BarModel()
    ctl = SmartController(model)
    ctl.learn = False
    t, x, v = 0.0, 0.3, 0.0
    for _ in range(120):
        ctl.update(t, 0.9, x - 0.1, x + 0.1)
        v += (8.0 if ctl.held else -8.0) * DT        # wildly different from the model: a boss's doing
        x = max(0.11, min(0.89, x + v * DT))
        t += DT
    assert model.push == pytest.approx(2.2) and model.fall == pytest.approx(2.2)


def test_the_bar_is_steered_just_as_well_while_nothing_is_learned():
    """During a boss's attack nothing is learned, but the bar still moves: with its speed taken as 0 the
    macro braked too late and swung the bar past the fish, over and over (first Terminus run)."""
    def outside(learn):
        ctl = SmartController(BarModel(1.3, 1.3, 0.0))
        ctl.learn = learn
        t, x, v, out = 0.0, 0.5, 0.0, 0
        for i in range(600):
            fish = 0.5 + 0.2 * math.sin(t * 1.5)
            ctl.update(t, fish, x - 0.19, x + 0.19)
            v += (1.3 if ctl.held else -1.3) * DT
            x += v * DT
            if not 0.19 < x < 0.81:
                x, v = min(0.81, max(0.19, x)), 0.0
            out += abs(fish - x) > 0.1
            t += DT
        return out
    assert outside(False) <= outside(True) + 6 <= 60


# ------------------------------------------------------------------ the book
def test_book_keeps_each_boss_and_its_warnings(tmp_path):
    book = bosses.BossBook(tmp_path / "bosses.json")
    reel = bosses.BossReel(events=[bosses.BossEvent("hit", 1.0, 0.6, 0.25),
                                   bosses.BossEvent("squeeze", 1.1, amount=0.3, duration=2.0)],
                           warnings=[bosses.Warning("above", 5, 220, 230, hits=2, seen=2)], dodges=2, dodged=1)
    assert book.record("Shiny Megalodon", reel, caught=True) == "Megalodon (all kinds)"
    assert book.record(None, bosses.BossReel(events=[bosses.BossEvent("lock", 2.0, duration=1.0)]),
                       caught=False) == bosses.UNKNOWN
    again = bosses.BossBook(tmp_path / "bosses.json")
    e = again.entry("Megalodon (all kinds)")
    assert e["reels"] == 1 and e["caught"] == 1 and e["events"]["hit"]["count"] == 1
    text = bosses.describe_entry(e)
    assert "25% progress" in text and "Dodged 1 of 2" in text
    ws = again.warnings()
    assert len(ws) == 1 and ws[0].owner == "Megalodon (all kinds)" and ws[0].trusted
    # A later reel where that warning showed with no hit after it: counted against it.
    spot = bosses.WarningSpotter(ws)
    ws[0].seen += 5
    again.note_known(spot)
    assert not bosses.BossBook(tmp_path / "bosses.json").warnings()[0].trusted
    raw = json.loads((tmp_path / "bosses.json").read_text())
    assert set(raw) == {"version", "bosses", "rods"} and raw["version"] == bosses.BOOK_VERSION
    again.reset()
    assert bosses.BossBook(tmp_path / "bosses.json").names() == []


def test_broken_book_starts_fresh(tmp_path):
    (tmp_path / "bosses.json").write_text("{nope", encoding="utf-8")
    assert bosses.BossBook(tmp_path / "bosses.json").names() == []


# ------------------------------------------------------------------ ordinary reels are not boss fights
def test_a_catch_read_at_80_percent_then_emptying_is_not_an_attack():
    # Live (Dec 20): the reel often closes before the fill reads full, so the last reading is 75-90%,
    # then empty as the caught reel slides away. That was saved as a "boss attack" on every catch.
    w = bosses.BossWatcher()
    t = feed(w, steady(90, 0.3, rate=0.35))                       # up to ~82%
    feed(w, [(0.0, 0.5, 0.35, 0.65, False)] * 12, start=t)
    assert not w.reel.events


def test_drops_while_the_reel_slides_in_are_not_attacks():
    w = bosses.BossWatcher()
    t = feed(w, [(0.6, 0.5, 0.35, 0.65, i % 2 == 0) for i in range(8)])   # misread while sliding in
    feed(w, steady(60, 0.1), start=t)
    w.finish(t + 1.0)
    assert not w.reel.events


def test_progress_that_snaps_back_after_a_few_frames_is_a_misread():
    # Something drawn over the progress bar (Fischmas effects) reads it low for a few frames.
    w = bosses.BossWatcher()
    t = feed(w, steady(60, 0.3))
    t = feed(w, steady(8, 0.1, rate=0.0), start=t)
    t = feed(w, steady(60, 0.56), start=t)
    w.finish(t)
    assert not w.reel.events


def test_a_drop_right_before_the_reel_ends_is_the_reel_ending():
    w = bosses.BossWatcher()
    t = feed(w, steady(60, 0.3))
    t = feed(w, steady(6, 0.2, rate=0.0), start=t)              # then the reel is gone (lost fish)
    w.finish(t)
    assert not w.reel.events and not w.reel.is_boss


def test_fights_learned_by_the_first_version_are_forgotten(tmp_path):
    # Version 1 counted every catch's closing reel as an attack and learned "warnings" from them.
    path = tmp_path / "bosses.json"
    path.write_text(json.dumps({"version": 1, "bosses": {"Noxious Coral Cod": {
        "reels": 9, "warnings": [{"zone": "above", "hue": 130, "sat": 200, "val": 200, "hits": 5, "seen": 5}]}}}))
    book = bosses.BossBook(path)
    assert book.names() == [] and book.warnings() == []
    assert json.loads(path.read_text())["version"] == bosses.BOOK_VERSION


# ------------------------------------------------------------------ the progress speed decides
def test_a_fish_filling_at_an_ordinary_speed_is_never_a_boss_whatever_the_reel_shows():
    # Dec 23: rods draw their own effects over the bars, and those were taken for boss attacks.
    w = bosses.BossWatcher()
    t = feed(w, steady(90, 0.2, rate=0.2))                     # +36%: an ordinary fish
    assert w.verdict() == "normal" and w.fish_speed() == pytest.approx(0.36, abs=0.05)
    t = feed(w, steady(60, 0.1, rate=0.2), start=t)            # a big drop in a blink, then on as before
    t = feed(w, [(0.2, 0.5, 0.40, 0.55, False)] * 30, start=t)  # and the bar "shrinks"
    assert not w.effect_on(t) and not w.squeezed and not w.recent_hit(t)
    reel = w.finish(t)
    assert not reel.is_boss and reel.verdict == "normal"


@pytest.mark.parametrize("fish_speed", [-0.7, -0.9, -1.0])
def test_a_reel_filling_at_a_boss_speed_is_slow(fish_speed):
    w = bosses.BossWatcher()
    rate = (1 + fish_speed) / bosses.BASE_FILL_S
    t = feed(w, steady(120, 0.3, rate=rate))
    reel = w.finish(t)
    assert reel.slow and reel.fish_speed == pytest.approx(fish_speed, abs=0.06)
    # Some ordinary fish are that slow too: with nothing attacking it is no boss fight.
    assert not reel.is_boss


def test_the_rods_own_progress_speed_counts():
    # Rod +100% with a -90% boss fills at (1 + 1 - 0.9) / 6.8: faster than an ordinary fish on a
    # plain rod, still a boss for this rod.
    rate = 1.1 / bosses.BASE_FILL_S
    plain, fast = bosses.BossWatcher(), bosses.BossWatcher(rod_speed=1.0)
    for w in (plain, fast):
        feed(w, steady(120, 0.1, rate=rate))
    assert plain.verdict() == "normal" and fast.verdict() == "boss"     # "boss": a boss's speed


def test_too_little_reel_says_nothing_yet():
    w = bosses.BossWatcher()
    feed(w, steady(40, 0.3))
    assert w.verdict() == "unsure" and w.fish_speed() is None


def test_the_fish_outside_the_bar_is_not_measured():
    w = bosses.BossWatcher()
    feed(w, [(0.5, 0.9, 0.1, 0.4, True)] * 120)
    assert w.fish_speed() is None


def test_each_rods_fill_rate_and_own_effects_are_learned(tmp_path):
    book = bosses.BossBook(tmp_path / "bosses.json")
    assert book.rod_rate("Toxinburst") is None
    look = bosses.Warning("above", 60, 200, 220, 0, 1)
    for k in (0.16, 0.17, 0.15, 0.01):                  # the last one a boss reel that slipped through
        book.note_rod("Toxinburst", bosses.BossReel(fill_k=k, verdict="normal", seen=[look]))
    book.note_rod("Toxinburst", bosses.BossReel(fill_k=0.02, verdict="boss", seen=[look]))
    again = bosses.BossBook(tmp_path / "bosses.json")
    assert again.rod_rate("Toxinburst") == pytest.approx(0.16, abs=0.011)
    looks = again.rod_looks("Toxinburst")
    assert len(looks) == 1 and looks[0].seen == 4
    assert again.names() == []


def test_the_rods_own_effect_is_never_a_warning():
    img = np.full((300, 900, 3), 40, np.uint8)
    rows, xs = (140, 160), (100, 800)
    own = bosses.Warning("above", 60, 255, 255, 0, 5)
    spot = bosses.WarningSpotter(rod_looks=[own])
    spot.look(img, rows, xs, 1.0, 0.0)
    shown = img.copy()
    shown[60:100, 300:400] = (0, 255, 0)                  # bright green above the reel (hue 60)
    for i in range(1, 6):
        spot.look(shown, rows, xs, 1.0, i * DT)
    assert spot._seen == []
    assert [w.hue for w in spot.all_seen()] == [pytest.approx(60, abs=2)]


def test_wiki_progress_speeds_are_all_boss_level():
    speeds = [v for b in bosses.catalog() for _f, v in b.speed]
    assert len(speeds) >= 40
    assert all(v <= -70 for v in speeds), speeds           # the official wiki: -80% or lower, every one
    for b in bosses.catalog():
        if b.group != "area":
            assert b.speed, b.name
    names = {f for b in bosses.catalog() for f in b.fish}
    for fish in ("Krampus Kraken", "Hollyfrost Serpent", "Northstar Shark"):
        assert fish in names, fish


def test_a_rods_wiki_bar_colors_are_its_own_looks():
    looks = bosses.wiki_rod_looks("Acidgrinder")         # its charge meter under the reel: red to green
    assert looks and {w.zone for w in looks} == {"above", "below", "left", "right"}
    assert all(w.seen >= bosses.ROD_LOOK_MIN for w in looks)
    assert bosses.wiki_rod_looks("acidgrinder") and not bosses.wiki_rod_looks("Flimsy Rod")
    assert bosses.wiki_rod_looks("") == []
