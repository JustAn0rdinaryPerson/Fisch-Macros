"""Learning the cast power bar and the shake button while calibrating (core/castlook.py).

Everything is drawn by hand (no game pictures). Each check compares the general finders alone with
the general finders plus the learned look, on the same pictures: the learned look must see more and
must never let go of a cast early or see a button that is not there."""
import random

import cv2
import numpy as np
import pytest

import fakegame as fg
import hardscenes as hs
from fisch_macro.core import castlook, vision as v
from fisch_macro.core.tuning import RodState

SCENES = dict(hs.SCENES, stripes=hs.glow_stripes, green=hs.green_floor, water=lambda s: fg.scene())


def real_bar(img, fill, x=1130, top=448, length=272, zone=11, grey=167, green=(90, 200, 80)):
    """The power bar as measured from the game: 1 px black outline, light grey empty part, a filled
    green zone with darker edges, a white fill rising from the bottom."""
    bottom = top + length
    cv2.rectangle(img, (x - 1, top - 1), (x + 10, bottom), (0, 0, 0), 1)
    cv2.rectangle(img, (x, top), (x + 9, bottom - 1), (grey, grey, grey), -1)
    cv2.rectangle(img, (x, top), (x + 9, top + zone), green, -1)
    cv2.rectangle(img, (x, top), (x + 9, top + zone), tuple(int(c * 0.6) for c in green), 1)
    h = int((length - zone) * fill)
    for i in range(h):
        g = int(235 + 20 * i / max(1, h))
        cv2.line(img, (x, bottom - 1 - i), (x + 9, bottom - 1 - i), (g, g, g), 1)
    return img, bottom - h <= top + zone + 3


def fake_bar(img, fill):
    fill = min(fill, 0.97)          # its zone is a hollow outline: the fill stops under it
    fg.power_bar(img, fill)
    return img, 720 - int(272 * fill) <= 459 + 3


def _learn_power(draw):
    samples = []
    for f in (0.2, 0.4, 0.6, 0.8):
        img, _ = draw(fg.scene(), f)
        samples.append((img, v.find_power_bar(img)))
    return castlook.learn_power(samples, 1.0)


@pytest.fixture(scope="module")
def looks():
    return {"real": _learn_power(real_bar), "fake": _learn_power(fake_bar)}


def _casts(seeds=(0,)):
    for name, scene in SCENES.items():
        for s in seeds:
            base = scene(s)
            rng = np.random.default_rng(11 + s)
            for kind, draw in (("fake", fake_bar), ("real", real_bar)):
                for smear in (None, "static", "drift"):
                    y0 = int(rng.integers(470, 700))
                    frames = []
                    for i, fill in enumerate(np.linspace(0, 1, 26)):
                        img, touching = draw(base.copy(), fill)
                        if smear:
                            hs.overhead_text_smear(img, y=y0 - (2 * i if smear == "drift" else 0), x0=1000, x1=1300)
                        frames.append((touching, img))
                    yield kind, frames


def _play(frames, reader):
    """(caught the Perfect moment, let go early)."""
    for touching, img in frames:
        bar = v.find_power_bar(img)
        if (bar is not None and bar.perfect) or (reader is not None and reader.read(img, bar)):
            return touching, not touching
    return False, False


def test_power_look_is_learned(looks):
    real = looks["real"]
    assert real is not None and abs(real.length - 272) <= 3 and 8 <= real.zone_h <= 14
    assert 150 <= real.empty <= 185 and real.fill >= 235
    assert castlook.PowerLook.from_json(real.to_json()) == real


@pytest.mark.parametrize("learned_look", [True, False])
def test_power_bar_fill_catches_more_perfect_moments(looks, learned_look):
    """With or without calibration: the fill is watched row by row (the learned look only adds
    the zone's height)."""
    plain, learned, total = {"fake": 0, "real": 0}, {"fake": 0, "real": 0}, {"fake": 0, "real": 0}
    for kind, frames in _casts():
        total[kind] += 1
        plain[kind] += _play(frames, None)[0]
        hit, too_soon = _play(frames, castlook.PowerReader(looks[kind] if learned_look else None, 1.0))
        assert not too_soon
        learned[kind] += hit
    # The bar drawn the way the game draws it: every Perfect moment seen, also through the text
    # over your head and over snow, glowing stripes and green ground.
    # Only casts where the text over your head covers the zone itself at that moment are missed.
    assert learned["real"] >= 0.9 * total["real"] and learned["real"] - plain["real"] >= 0.25 * total["real"], \
        (plain, learned)
    # The older drawing (hollow zone outline, which the fill never enters): never worse.
    assert learned["fake"] >= plain["fake"], (plain, learned)


@pytest.mark.parametrize("learned_look", [True, False])
def test_power_bar_fill_never_lets_go_early(looks, learned_look):
    """The fill rests under the zone (or drops) while the text over your head, with its dark
    shadow and white letters, drifts across the bar."""
    for name in ("water", "snow", "night", "lava", "green", "stripes"):
        base = SCENES[name](0)
        for rest in (0.7, 0.85, 0.93, 0.96):
            for y0, dy in ((560, -4), (470, -1), (700, -8), (460, 0), (500, -2)):
                reader = castlook.PowerReader(looks["real"] if learned_look else None, 1.0)
                fills = list(np.linspace(0, rest, 15)) + [rest] * 10 + list(np.linspace(rest, 0.3, 6))
                for i, f in enumerate(fills):
                    img, _ = real_bar(base.copy(), f)
                    hs.overhead_text_smear(img, y=y0 + dy * i, x0=1000, x1=1300)
                    assert not reader.read(img, v.find_power_bar(img)), (name, rest, y0, i)


def test_power_reader_reads_a_small_capture(looks):
    """While casting only a small spot around the bar is captured; the reading must match."""
    reader = castlook.PowerReader(looks["real"], 1.0)
    for fill in np.linspace(0, 1, 20):
        img, touching = real_bar(fg.scene(), fill)
        hs.overhead_text_smear(img, y=600, x0=1000, x1=1300)
        bar = v.find_power_bar(img)
        spot = img[400:760, 1090:1170]
        got = reader.read(spot, bar, (1090, 400))
        assert not got or touching
        if got:
            break
    assert got


# ------------------------------------------------------------------ shake button
def _cursor(img, x, y):
    pts = np.array([[x, y], [x, y + 22], [x + 6, y + 17], [x + 10, y + 26], [x + 13, y + 24], [x + 9, y + 16],
                    [x + 16, y + 16]])
    cv2.fillPoly(img, [pts], (255, 255, 255))
    cv2.polylines(img, [pts], True, (0, 0, 0), 1)


@pytest.fixture(scope="module")
def shake():
    samples = []
    for s in range(3):
        img = hs.see_through_shake(fg.scene(), 400 + 300 * s, 300 + 100 * s)
        samples.append((img, v.find_shake_buttons(img, "#3E445A", 25)[0]))
    look = castlook.learn_shake(samples, 1.0)
    assert look is not None
    return look


def test_shake_look_round_trips(shake):
    back = castlook.ShakeLook.from_json(shake.to_json())
    assert back is not None and back.side == shake.side and np.array_equal(back.mask, shake.mask)
    assert castlook.ShakeLook.from_json({"side": 120, "bits": "zz", "score": 0.7}) is None


def test_learned_shake_button_finds_cut_rings(shake):
    plain = learned = total = 0
    for name, scene in SCENES.items():
        for s in (0, 1, 2):
            base = scene(s)
            rng = np.random.default_rng(500 + s)
            for var in ("plain", "cursor", "edgecut"):
                cx, cy = int(rng.integers(200, 1700)), int(rng.integers(150, 800))
                img = hs.see_through_shake(base.copy(), cx, cy)
                if var == "cursor":
                    _cursor(img, cx + 40, cy - 70)
                    _cursor(img, cx - 5, cy + 50)
                if var == "edgecut":
                    cv2.circle(img, (cx + 55, cy - 30), 22, (250, 250, 255), -1)
                total += 1
                b = v.find_shake_buttons(img, "#3E445A", 25)
                ok = bool(b and abs(b[0].center[0] - cx) <= 8 and abs(b[0].center[1] - cy) <= 8)
                plain += ok
                if not b:
                    b = shake.find(img)
                learned += bool(b and abs(b[0].center[0] - cx) <= 8 and abs(b[0].center[1] - cy) <= 8)
    assert learned > plain and learned / total >= 0.97, f"{plain} -> {learned} of {total}"


def test_learned_shake_button_sees_nothing_without_a_button(shake):
    for name, scene in SCENES.items():
        for s in range(3):
            base = scene(s)
            assert not shake.find(base), name
            busy = base.copy()
            fg.catch_message(busy)
            hs.event_banner(busy)
            hs.hotbar(busy)
            assert not shake.find(busy), name + " with text"
            reel = fg.power_bar(fg.styled_reel(base.copy(), "glass"), 0.5)
            assert not shake.find(reel), name + " with a reel"


# ------------------------------------------------------------------ learning while calibrating
class _Tuner:
    calibrating = True

    def __init__(self):
        self.state = RodState("k")

    def save_cast_looks(self, power=None, shake=None):
        if power:
            self.state.power_look = power
        if shake:
            self.state.shake_look = shake


def test_calibration_learns_both_and_keeps_them():
    tuner = _Tuner()
    learner = castlook.CastLearner(tuner)
    assert learner.info() == {"power_learned": False, "shake_learned": False, "zone_learned": False}
    learner.start_cast()
    for f in (0.15, 0.3, 0.45, 0.6, 0.75):
        img, _ = real_bar(fg.scene(), f)
        learner.record_power(img, v.find_power_bar(img))
    assert learner.end_cast(1.0) and learner.power is not None
    for s in range(3):
        img = hs.see_through_shake(fg.scene(), 500 + 200 * s, 400)
        learned = learner.record_shake(img, v.find_shake_buttons(img, "#3E445A", 25)[0], 1.0)
    assert learned and learner.shake is not None
    assert learner.info() == {"power_learned": True, "shake_learned": True, "zone_learned": False}
    # Saved with the rod, and back after a restart.
    back = RodState.from_json("k", tuner.state.to_json())
    again = castlook.CastLearner(type("T", (), {"state": back, "calibrating": False})())
    assert again.power == learner.power and again.shake is not None


def test_nothing_is_learned_outside_calibration():
    tuner = _Tuner()
    tuner.calibrating = False
    learner = castlook.CastLearner(tuner)
    for f in (0.15, 0.3, 0.45, 0.6, 0.75):
        img, _ = real_bar(fg.scene(), f)
        learner.record_power(img, v.find_power_bar(img))
    assert not learner.end_cast(1.0) and learner.power is None


def test_calibration_window_ticks_power_bar_and_shake_button():
    from fisch_macro.ui.calibration import parts_text
    text = parts_text(None, {"power_learned": True, "zone_learned": True, "shake_learned": False})
    assert "✓ Power bar" in text and "✓ Perfect cast color" in text and "○ Shake button" in text


# ------------------------------------------------------------------ Perfect cast color
def test_zone_color_is_measured_inside_the_bar():
    for name in ("water", "snow", "night", "lava", "busy", "stripes"):
        img, _ = real_bar(SCENES[name](0), 0.5)
        assert castlook.zone_color(img, v.find_power_bar(img)) == (80, 200, 90), name


def test_zone_color_is_not_learned_over_green_ground():
    """Green ground or grass right beside the bar: the zone cannot be told apart, so no color."""
    for s in (0, 1, 2):
        img, _ = real_bar(hs.green_floor(s), 0.5)
        bar = v.find_power_bar(img)
        assert bar is None or castlook.zone_color(img, bar) is None
    grass = np.full((1080, 1920, 3), (60, 200, 70), np.uint8)
    img, _ = real_bar(grass, 0.5)
    bar = v.find_power_bar(img)
    assert bar is None or castlook.zone_color(img, bar) is None


def test_zone_color_needs_casts_that_agree():
    assert castlook.agreed_color([(80, 200, 90), (82, 198, 91)]) is None             # too few casts
    assert castlook.agreed_color([(80, 200, 90), (82, 198, 91), (79, 203, 88), (20, 240, 20)]) == (80, 200, 90)
    assert castlook.agreed_color([(80, 200, 90), (20, 240, 20), (160, 120, 60)]) is None


def test_calibration_learns_the_perfect_color_from_clean_casts_only():
    tuner = _Tuner()
    tuner.samples = []
    tuner.sample = lambda path, value: tuner.samples.append((path, value))
    tuner.save_zone_color = lambda c: setattr(tuner.state, "zone_color", c)
    learner = castlook.CastLearner(tuner)
    for i, scene in enumerate((hs.green_floor(0), fg.scene(), hs.green_floor(1), hs.snow(0), hs.night(0))):
        learner.start_cast()
        for f in (0.2, 0.5, 0.8):
            img, _ = real_bar(scene.copy(), f)
            if i == 3 and f < 0.8:
                hs.overhead_text_smear(img, y=462, x0=1000, x1=1300)   # shadow over the zone: darker
            bar = v.find_power_bar(img)
            if bar is not None:
                learner.record_zone(img, bar, (0, 0), 1.0)
        learner.end_cast(1.0)
    # The green-ground casts gave nothing; the shadowed cast kept its brightest (clean) frame.
    assert [p for p, _ in tuner.samples] == ["casting.perfect_color"] * 3
    assert learner.zone == "#50C85A" and tuner.state.zone_color == "#50C85A"
    assert learner.info()["zone_learned"]
    back = RodState.from_json("k", tuner.state.to_json())
    assert back.zone_color == "#50C85A"


def toxin_bar(img, fill, x=1119, top=443, length=249, zone=19):
    """The Toxinburst Rod's power bar (Gabriel's picture, Dec 19): its Perfect zone fades from green
    to almost black over ~19 rows, with the outline green along the zone and black below it; the
    fill stops right under the dark end of the zone, and its top is a dimmer grey."""
    bottom = top + length
    cv2.rectangle(img, (x - 1, top - 1), (x + 9, bottom), (0, 0, 0), 1)
    cv2.rectangle(img, (x, top), (x + 8, bottom - 1), (110, 110, 110), -1)
    for i in range(zone):
        k = 1 - i / zone
        cv2.line(img, (x, top + i), (x + 8, top + i), (int(30 + 40 * k), int(30 + 130 * k), int(25 + 60 * k)), 1)
        edge = (int(10 + 60 * k), int(20 + 140 * k), int(12 + 80 * k))
        img[top + i, x - 1] = edge
        img[top + i, x + 9] = edge
    h = int((length - zone) * fill)
    for i in range(h):
        g = int(230 - 80 * i / (length - zone))
        cv2.line(img, (x, bottom - 1 - i), (x + 8, bottom - 1 - i), (g, g, g), 1)
    return img, bottom - h <= top + zone + 2


def _shout(img, text_right, y):
    """White words with a dark outline, like "Need a bigger tree!", ending at x = text_right."""
    font, size, th = cv2.FONT_HERSHEY_SIMPLEX, 0.9, 2
    (w, _), _ = cv2.getTextSize("Need a bigger tree!", font, size, th)
    org = (text_right - w, y)
    cv2.putText(img, "Need a bigger tree!", org, font, size, (0, 0, 0), th + 3, cv2.LINE_AA)
    cv2.putText(img, "Need a bigger tree!", org, font, size, (255, 255, 255), th, cv2.LINE_AA)


@pytest.mark.parametrize("scene", ["water", "snow", "night"])
@pytest.mark.parametrize("y", [470, 485, 500])
def test_words_beside_the_bar_do_not_hide_the_fill(scene, y):
    """The catch shout right beside the bar, on the rows where the fill meets the zone, must not
    delay the Perfect cast, and the faded end of the zone counts as the zone."""
    base = SCENES[scene](0)
    reader = castlook.PowerReader(None, 1.0)
    let_go = None
    for fill in np.linspace(0, 1, 26):
        img, touching = toxin_bar(base.copy(), fill)
        _shout(img, 1104, y)
        if reader.read(img, v.find_power_bar(img)):
            let_go = touching
            break
    assert let_go is True, (reader.fill_top, reader.zone_h)


def test_faded_zone_is_measured_to_its_dark_end():
    img, _ = toxin_bar(fg.scene(), 0.5)
    bar = v.find_power_bar(img)
    assert bar is not None
    z = castlook.measure_zone(img, bar.x, bar.top, bar.bottom, 1.0)
    assert z is not None and 15 <= z <= 21, z


@pytest.mark.parametrize("rest", [0.85, 0.93])
def test_words_beside_the_bar_never_let_go_early(rest):
    reader = castlook.PowerReader(None, 1.0)
    fills = list(np.linspace(0, rest, 15)) + [rest] * 10 + list(np.linspace(rest, 0.3, 6))
    for f in fills:
        img, _ = toxin_bar(fg.scene(), f)
        _shout(img, 1104, 480)
        assert not reader.read(img, v.find_power_bar(img)), f


def _fischmas_cast(fill_top: int):
    """Gabriel's Fischmas power bar (Toxinburst Rod over snow, Dec 19): a dozen catch lines from
    Propagation's extra catches cover the lower part of the bar, and the zone fades from green to
    light grey. The fill is drawn in wherever the bar's outline shows (the lines stay over it)."""
    from pathlib import Path
    base = cv2.imread(str(Path(__file__).parent / "fixtures" / "fischmas_casts" / "catch_lines_over_bar_snow.png"))
    img = base.copy()
    for y in range(fill_top, 294):
        if base[y, 98].max() < 60:
            img[y, 99:106] = 245
    return img, v.PowerBar(102, 45, 294, 0.0, False)


def test_fill_under_catch_lines_is_seen_at_the_zone():
    """Casts there held the full 4 s, 41 times in one session: the zone was measured 6 rows tall
    (it runs 13) and the bar, cut short by the lines, was not the learned length."""
    look = castlook.PowerLook(279, 6, 110, 234.4, 24)     # his calibration learned a 6-row zone
    reader = castlook.PowerReader(look, 1.0)
    for top in (290, 230, 180, 120, 80, 65):
        img, bar = _fischmas_cast(top)
        found = v.find_power_bar(img, whole=True)
        assert not reader.read(img, found or bar), top
    img, bar = _fischmas_cast(59)
    found = v.find_power_bar(img, whole=True)
    assert reader.read(img, found or bar), (reader.zone_h, reader.fill_top, found)


def test_fill_under_catch_lines_never_lets_go_early():
    reader = castlook.PowerReader(castlook.PowerLook(279, 6, 110, 234.4, 24), 1.0)
    for top in (290, 230, 180, 120, 80, 70, 66, 70, 90):
        img, bar = _fischmas_cast(top)
        found = v.find_power_bar(img, whole=True)
        assert not reader.read(img, found or bar), top


# ------------------------------------------------------------------ when to let go
def _fills(rate, fps=22, secs=1.4, noise=0.0, start=0.0):
    """(time, fill) of a power bar moving up and down at a steady speed."""
    rnd = random.Random(5)
    out = []
    for i in range(int(secs * fps)):
        t = start + (i + rnd.uniform(-0.15, 0.15)) / fps
        x = max(0.0, t) * rate % 2
        out.append((t, min(1.0, max(0.0, min(x, 2 - x) + rnd.gauss(0, noise)))))
    return out


def test_fill_timer_knows_the_top_ahead_of_time():
    for fps in (15, 22, 60):
        for rate in (1.2, 1.7, 2.2):                    # Gabriel's recordings: 1.25 to 2.05
            timer = castlook.FillTimer()
            for t, fill in _fills(rate, fps, noise=0.006):
                timer.add(t, fill)
                if timer.peak is not None and timer.next_top(t) - t < 0.2:      # soon enough to act on
                    top = timer.next_top(t)
                    lap = top * rate % 2                # 1: right at the top
                    assert abs(lap - 1) < 0.07, (fps, rate, t, timer.rate, lap)
            assert abs(timer.rate - rate) < 0.12, (fps, rate, timer.rate)


def test_fill_timer_is_not_fooled_by_a_fill_that_stops_or_jumps():
    timer = castlook.FillTimer()
    for i, fill in enumerate((0.3, 0.3, 0.6, 0.6, 0.7, 0.3, 0.68, 0.68, 0.2, 0.6)):
        timer.add(i * 0.05, fill)
    assert timer.peak is None and timer.next_top(1.0) is None


def _flash(img, fill, inside, x=1135, top=390, bottom=770, w=15):
    """The power bar right after letting go: grown, glowing, its fill in the flash's color (BGR)."""
    glow = img.copy()
    cv2.rectangle(glow, (x - 14, top - 8), (x + 14, bottom + 8), inside, -1)
    cv2.addWeighted(cv2.GaussianBlur(glow, (0, 0), 6), 0.4, img, 0.6, 0, img)
    y = int(bottom - fill * (bottom - top))
    cv2.rectangle(img, (x - w // 2 - 1, top), (x + w // 2 + 1, bottom), (60, 60, 60), 1)
    cv2.rectangle(img, (x - w // 2, y), (x + w // 2, bottom - 1), inside, -1)
    return img


@pytest.mark.parametrize("name", sorted(SCENES))
def test_the_flash_after_a_cast_tells_whether_it_was_perfect(name):
    """Gabriel's clips, Dec 24: the game said PERFECT, but the grown, tinted bar was not read as a power bar, so
    nearly every cast counted as missed. Fill colors from those clips."""
    scene = SCENES[name]
    for fill in (1.0, 0.95):
        assert v.cast_flash(_flash(scene(1), fill, (133, 247, 138)), 1135, 448, 720) is True, fill
    for fill in (0.95, 0.75, 0.6):
        assert v.cast_flash(_flash(scene(1), fill, (178, 176, 248)), 1135, 448, 720) is False, fill
    assert v.cast_flash(scene(1), 1135, 448, 720) is None                       # no bar at all
    held, _ = real_bar(scene(1), 0.97)
    assert v.cast_flash(held, 1135, 448, 720) is None                           # not let go yet


@pytest.mark.parametrize("at", [500, 560, 620])
def test_something_green_behind_the_bar_is_not_its_perfect_zone(at):
    """The Requiem is a neon green rod held right behind the see-through bar."""
    img, _ = real_bar(fg.scene(), 0.25)
    cv2.rectangle(img, (1085, at), (1127, at + 22), (60, 190, 90), -1)
    cv2.rectangle(img, (1142, at), (1185, at + 22), (60, 190, 90), -1)
    cv2.rectangle(img, (1130, at), (1139, at + 22), (60, 150, 80), -1)
    bar = v.find_power_bar(img)
    assert bar is None or abs(bar.top - 448) <= 4, bar
