"""The Terminus challenge: only reeling, which boss is on, and the bosses that hide the reel."""
import math
import time

import cv2
import fakegame as fg
import numpy as np
import pytest

from fisch_macro.core import bosses as bossbook
from fisch_macro.core import live_engine, terminus, win32
from fisch_macro.core.reel import BOUNCE, BarModel, SmartController
from fisch_macro.core.reeltrack import ReelTracker
from fisch_macro.core.skills import View
from fisch_macro.core.vision import ReelReading, Track
from fisch_macro.ui.pages.terminus import describe, record_text
from test_live_engine import PROFILE, FakeGrabber, FakeInput

TRACK = Track(909, 940, 572, 1348)
EMPTY, BAR = (122, 38, 46), (165, 78, 92)


def halibut(left, right, fish, bar=BAR, over=None):
    """A solid dark blue track with a lighter bar and a black fish line."""
    img = np.full((1080, 1920, 3), (40, 90, 210), np.uint8)
    img[909:940, 572:1348] = EMPTY
    x = lambda s: 572 + int(s * 776)
    img[909:940, x(left):x(right)] = bar
    img[895:955, x(fish) - 4:x(fish) + 5] = (12, 10, 14)
    if over is not None:
        over(img)
    return img


def learned():
    run = terminus.Run()
    run.boss, run.sure = 5, True
    for i in range(120):
        left = 0.02 + (i % 12) * 0.045
        img = halibut(left, left + 0.42, 0.5)
        r = ReelReading(TRACK, 960, int(572 + left * 776), int(572 + (left + 0.42) * 776), 0.3, exact=True)
        assert run.read(img, TRACK, 1.0, r, i / 60) is r
    assert run.empty.look() is not None and run.full == pytest.approx(0.42, abs=0.01)
    run.reel_begins(10.0)
    return run


def at_boss(run, n, sure=True):
    run.boss = run.reel_boss = n
    run.sure = run.reel_sure = sure
    return run


def shares(r):
    return tuple(None if v is None else (v - 572) / 776 for v in (r.fish_x, r.bar_left, r.bar_right))


def counter(img, n, color=(45, 38, 255)):
    cv2.rectangle(img, (540, 169), (1379, 192), (15, 40, 110), -1)
    cv2.rectangle(img, (540, 169), (540 + int(839 * n / 25), 192), color, -1)
    return img


@pytest.mark.parametrize("n", range(1, 26))
def test_the_counter_tells_the_boss(n):
    img = counter(np.full((1080, 1920, 3), (20, 120, 230), np.uint8), n)
    assert terminus.read_counter(img) == n
    assert terminus.read_counter(cv2.resize(img, (1280, 720), interpolation=cv2.INTER_AREA), 2 / 3) == n


@pytest.mark.parametrize("n", (1, 2, 3, 14, 25))
def test_the_counter_over_an_orange_scene_and_while_it_fades(n):
    """The first run: a bar 864 px wide, right in front of glowing orange crystals."""
    img = np.full((1080, 1920, 3), (5, 92, 204), np.uint8)
    cv2.rectangle(img, (528, 160), (1391, 181), (20, 12, 45), -1)
    for color in ((36, 22, 231), (30, 25, 165)):
        cv2.rectangle(img, (528, 160), (527 + int(864 * n / 25), 181), color, -1)
        assert terminus.read_counter(img) == n


@pytest.mark.parametrize("words, color, is_", (("Complete!", (80, 200, 60), "done"), ("Failed.", (102, 47, 207), "lost")))
def test_the_words_at_the_end(words, color, is_):
    img = fg.scene()
    assert terminus.challenge_result(img) == ""
    cv2.putText(img, f"Terminus Challenge {words}", (740, 880), cv2.FONT_HERSHEY_SIMPLEX, 0.8, color, 2)
    assert terminus.challenge_result(img) == is_
    small = cv2.resize(img, (1280, 720), interpolation=cv2.INTER_AREA)
    assert terminus.challenge_result(small, 2 / 3) == is_


def test_a_caught_boss_is_not_read_out_of_the_bare_scene():
    run = learned()
    run.closing = True
    assert run.read(halibut(0.3, 0.5, 0.45, (200, 60, 230)), TRACK, 1.0, None, 11.0) is None and not run.how


def test_the_counter_between_two_reels_is_the_next_boss():
    run = terminus.Run()
    run.reel_begins(0)
    for _ in range(2):
        run.note_counter(2)
    run.closing = True                          # caught; the counter comes up before the reel is gone
    for n in (2, 2, 3, 3):                      # it fills up from the last boss's number
        run.note_counter(n)
    assert (run.boss, run.reel_boss) == (3, 2)
    run.reel_ends(20.0, True)
    run.reel_begins(21.5)
    assert (run.boss, run.sure, run.reel_boss) == (3, True, 3)


def test_a_red_scene_is_no_counter():
    img = np.full((1080, 1920, 3), (20, 120, 230), np.uint8)
    assert terminus.read_counter(img) is None
    img[:400] = (20, 20, 230)
    assert terminus.read_counter(img) is None


def test_a_new_reel_is_the_next_boss_unless_it_only_blinked():
    run = terminus.Run()
    run.reel_begins(0)
    for _ in range(3):
        run.note_counter(3)
    assert (run.boss, run.name, run.sure) == (3, "Scylla", True)
    run.reel_ends(20.0, True)
    run.reel_begins(20.65)                      # lost for a moment: the same reel
    assert run.boss == 3
    run.reel_ends(30.0, True)
    run.reel_begins(31.0)
    assert (run.boss, run.sure) == (4, False)   # counted on
    run.reel_ends(40.0, True)
    for _ in range(3):
        run.note_counter(5)                     # read before its reel came up
    run.reel_begins(41.0)
    assert (run.boss, run.sure) == (5, True)
    for _ in range(3):
        run.note_counter(4)                     # it never counts down ...
    assert run.boss == 5 and not run.restarted
    for _ in range(3):
        run.note_counter(1)                     # ... but starts over after a loss
    assert run.restarted and run.lost_at == 5


@pytest.mark.parametrize("bar, how", [((200, 40, 220), "pink"), ((130, 200, 70), "green")])
def test_a_pink_or_green_bar(bar, how):
    run = learned()

    def glow(img):
        soft = cv2.GaussianBlur(img[860:990], (0, 0), 7)
        img[860:905], img[944:990] = soft[:45], soft[84:]
    r = run.read(halibut(0.3, 0.5, 0.45, bar, glow), TRACK, 1.0, None, 11.0)
    fish, left, right = shares(r)
    assert fish == pytest.approx(0.45, abs=0.01)
    assert left == pytest.approx(0.3, abs=0.02) and right == pytest.approx(0.5, abs=0.02)


def test_a_whirlpool_over_the_bars_end():
    run = learned()
    at_boss(run, terminus.CHARYBDIS)

    def pool(img):
        cv2.circle(img, (572 + int(0.22 * 776), 924), 32, (250, 210, 60), -1)
    r = run.read(halibut(0.2, 0.62, 0.5, over=pool), TRACK, 1.0, None, 11.0)
    fish, left, right = shares(r)
    assert fish == pytest.approx(0.5, abs=0.01)
    assert left == pytest.approx(0.2, abs=0.03) and right == pytest.approx(0.62, abs=0.02)
    aim = run.steer(fish, left, right, fish)
    assert aim - 0.21 > run.pools[0][1] - 0.01          # clear of the whirlpool ...
    assert abs(aim - fish) < 0.21                       # ... with the fish still in the bar


def test_backing_off_the_fish_while_the_pink_meter_is_high():
    run = learned()
    at_boss(run, terminus.CHARYBDIS)

    def meter(share):
        def draw(img):
            cv2.rectangle(img, (754, 1001), (1167, 1009), (80, 40, 60), -1)
            cv2.rectangle(img, (754, 1001), (754 + int(413 * share), 1009), (210, 60, 200), -1)
        return draw
    good = ReelReading(TRACK, 960, 800, 1126, 0.3, exact=True)
    aims = []
    for share in (0.3, 0.8, 0.5, 0.3):      # high: back off, until it is low again
        run.read(halibut(0.29, 0.71, 0.5, over=meter(share)), TRACK, 1.0, good, 11.0)
        assert run.meter == pytest.approx(share, abs=0.03)
        aims.append(run.steer(0.5, 0.29, 0.71, 0.5))
    assert aims[0] == aims[3] == 0.5
    assert abs(aims[1] - 0.5) > 0.21 and abs(aims[2] - 0.5) > 0.21


def strip(share, left=0.29, right=0.71):
    """Bloop Fish's meter: a thin strip right under the bar, red from its left, the rest pale."""
    def draw(img):
        a, b = 572 + int(left * 776), 572 + int(right * 776)
        cv2.rectangle(img, (a - 1, 948), (b + 1, 955), (15, 10, 20), -1)
        cv2.rectangle(img, (a, 949), (b, 954), (235, 235, 235), -1)
        if share:
            cv2.rectangle(img, (a, 949), (a + int((b - a) * share), 954), (72, 70, 250), -1)
    return draw


def bloop(run, share, now, progress, inside=True):
    """One frame of the fight: what the macro reads, and where it wants the bar."""
    left, right, fish = 0.29, 0.71, 0.5 if inside else 0.8
    good = ReelReading(TRACK, 572 + fish * 776, 572 + int(left * 776), 572 + int(right * 776), progress, exact=True)
    run.read(halibut(left, right, fish, over=strip(share)), TRACK, 1.0, good, now)
    run.note_progress(now, progress)
    return run.steer(fish, left, right, fish, now)


@pytest.mark.parametrize("scale", (1.0, 2 / 3))
@pytest.mark.parametrize("share", (0.05, 0.3, 0.75, 1.0))
def test_reading_the_meter_under_bloop_fishs_bar(share, scale):
    img = halibut(0.29, 0.71, 0.45, over=strip(share))
    size = (int(1920 * scale), int(1080 * scale))
    img = cv2.resize(img, size, interpolation=cv2.INTER_AREA)
    track = Track(*(int(round(v * scale)) for v in (909, 940, 572, 1348)))
    assert terminus.read_break(View(img, track, scale), 0.29, 0.71) == pytest.approx(share, abs=0.03)
    bare = cv2.resize(halibut(0.29, 0.71, 0.45), size, interpolation=cv2.INTER_AREA)
    assert terminus.read_break(View(bare, track, scale), 0.29, 0.71) is None


def fight(refills):
    """Its meter runs low at 60% progress. Returns (run, seconds the bar was kept off the fish)."""
    run = at_boss(learned(), terminus.BLOOP)
    now, progress, level, off = 20.0, 0.60, 0.12, 0.0
    while now < 34:
        away = abs(bloop(run, level, now, progress) - 0.5) > 0.21
        progress = progress - 0.12 * 0.05 if away else progress + 0.01 * 0.05
        level = max(0.03, min(1.0, level + (0.01 if away and refills else -0.0005)))
        off += 0.05 * away
        now += 0.05
    return run, off


def test_letting_the_fish_out_when_bloop_fishs_meter_is_nearly_empty():
    run, off = fight(refills=True)
    assert run.dips >= 1 and run.dips_failed == 0
    assert 0.4 < off / run.dips <= terminus.DIP_S + 0.1        # each costs about a tenth of the progress


def test_dips_that_do_not_refill_the_meter_stop_after_the_second():
    run, off = fight(refills=False)
    assert run.dips == run.dips_failed == 2 and off <= 2 * terminus.DIP_S + 0.2
    run.reel_begins(60.0)
    assert run.dips_failed == 0                                 # the next reel starts afresh


@pytest.mark.parametrize("boss, sure, progress, level", [
    (7, True, 0.92, 0.05),       # nearly caught
    (7, True, 0.2, 0.05),        # too little to spare
    (7, True, 0.6, 0.4),         # the meter is fine
    (7, False, 0.6, 0.05),       # its number wasn't read
    (8, True, 0.6, 0.05),        # another boss
])
def test_no_dip_when_it_does_not_pay(boss, sure, progress, level):
    run = at_boss(learned(), boss, sure)
    assert all(bloop(run, level, 20 + i / 20, progress) == 0.5 for i in range(60)) and not run.dips


def test_the_clicks_teach_nothing_while_bloop_fish_has_locked_them():
    run = at_boss(learned(), terminus.BLOOP)
    for i in range(20):
        bloop(run, 0.05, 20 + i / 20, 0.9)
    assert not run.locked(21.0)
    bloop(run, 0.05, 21.0, 0.54)
    bloop(run, 0.05, 21.05, 0.54)
    assert run.locked(21.1) and run.locked(23.9) and not run.locked(24.2)


@pytest.mark.parametrize("width", [0.42, 0.42 * terminus.HALF_BAR])
@pytest.mark.parametrize("thick", [0.4, 0.75])
def test_sand_over_the_reel(width, thick):
    run = at_boss(learned(), 18)

    def sand(img):
        pale = np.linspace(0.9, 1.1, 1920)[None, :, None] * np.array((150, 185, 220.0))
        img[:] = np.clip(img * (1 - thick) + pale * thick, 0, 255).astype(np.uint8)
    r = run.read(halibut(0.35, 0.35 + width, 0.45, over=sand), TRACK, 1.0, None, 11.0)
    fish, left, right = shares(r)
    assert fish == pytest.approx(0.45, abs=0.01)
    assert left == pytest.approx(0.35, abs=0.02) and right == pytest.approx(0.35 + width, abs=0.02)


def black(left, right, red=0):
    img = np.zeros((1080, 1920, 3), np.uint8)
    if red:
        ramp = np.clip((np.arange(1920) - 960) * red / 480, 0, 1) * 130
        img[..., 2] = ramp.astype(np.uint8)
    line = (0, 0, 0) if red and red > 0 else (70, 70, 70)
    cv2.rectangle(img, (572, 906), (1348, 941), line, 2)
    x0, x1 = 572 + int(left * 776), 572 + int(right * 776)
    cv2.rectangle(img, (x0, 901), (x1, 948), (90, 90, 90), 2)
    return img


@pytest.mark.parametrize("red, side", [(0, 0.5), (1, 0.24), (-1, 0.76)])
def test_the_black_screen(red, side):
    run = at_boss(learned(), 24)
    r = run.read(black(0.3, 0.74, red), TRACK, 1.0, None, 11.0)
    _fish, left, right = shares(r)
    assert left == pytest.approx(0.3, abs=0.015) and right == pytest.approx(0.74, abs=0.015)
    assert run.steer(0.5, left, right, 0.9) == pytest.approx(side, abs=0.03)
    # Nothing on it for long: that is the screen fading out, not a reel.
    nothing = np.zeros((1080, 1920, 3), np.uint8)
    assert run.read(nothing, TRACK, 1.0, None, 11.5) is not None
    assert run.read(nothing, TRACK, 1.0, None, 13.0) is None


def test_an_ordinary_reading_is_left_alone():
    run = learned()
    r = ReelReading(TRACK, 960, 800, 1126, 0.3, exact=True)
    assert run.read(halibut(0.29, 0.71, 0.5), TRACK, 1.0, r, 11.0) is r
    assert run.steer(0.5, 0.29, 0.71, 0.47) == 0.47


# ------------------------------------------------------------------ getting ready for what a boss does
def test_every_boss_has_a_profile():
    assert sorted(terminus.PROFILES) == list(range(1, terminus.COUNT + 1))
    known = {b.name for b in bossbook.catalog()}
    for n, p in terminus.PROFILES.items():
        assert p.expect and 0 < p.bar <= 1 and 0 <= p.above < 1
        assert all(bossbook.boss_for_fish(terminus.boss_name(w)).name in known for w in p.warnings)
        assert all(book_name(w) == terminus.boss_name(w) for w in p.warnings)     # what the book files them under


def book_name(n):
    return bossbook.boss_for_fish(terminus.boss_name(n)).name


def test_the_fish_is_kept_where_a_smaller_bar_still_has_it():
    run = at_boss(learned(), 12)                        # past 30% it leaves 30% of the bar
    aim = lambda now: run.steer(0.5, 0.29, 0.71, 0.66, now) - 0.5
    run.note_progress(10.0, 0.2)
    assert aim(10.0) == pytest.approx(0.16)             # not yet: a harpoon's mark may pull the bar this far
    run.note_progress(12.0, 0.5)
    assert aim(12.0) < 0.3 * 0.21
    for i, p in enumerate((0.33, 0.33)):                # it struck: nothing new for 4 s
        run.note_progress(12.1 + i * 0.05, p)
    assert run.hits == 1 and aim(13.0) == pytest.approx(0.16) and aim(16.5) < 0.3 * 0.21
    at_boss(run, 16)
    assert aim(16.5) == pytest.approx(0.16)


def test_one_wrong_progress_reading_is_no_attack():
    run = at_boss(learned(), 1)
    for i, p in enumerate((0.5, 0.5, 0.3, 0.5, 0.5, 0.5)):
        run.note_progress(10 + i * 0.05, p)
    assert run.hits == 0 and run.slowed(10.3) is None
    for i, p in enumerate((0.42, 0.40)):
        run.note_progress(10.4 + i * 0.05, p)
    assert run.hits == 1 and run.slowed(11) == 0.2 and run.slowed(14) is None


def test_a_dragons_pulse_is_no_catch():
    run = at_boss(learned(), 5)
    for i in range(16):
        run.note_progress(10 + i * 0.05, 0.7 + i * 0.017)
    assert run.pulsing(11.0) and not run.pulsing(14.5)
    assert not at_boss(run, 5, sure=False).pulsing(11.0)        # only when it is sure to be the dragon


def test_a_known_smaller_bar_is_taken_at_once():
    run = at_boss(learned(), 4)
    assert run.widths() == pytest.approx((0.42, 0.21), abs=0.01)
    for sizes, wide in ((run.widths(), 0.21), ((), 0.42)):
        t = ReelTracker()
        t.sizes = sizes
        for i in range(20):
            t.update(i * 0.03, 0.5, 0.3, 0.72)
        for i in range(20, 22):
            est = t.update(i * 0.03, 0.5, 0.3, 0.51)            # its left end where it was
        assert est.bar_right - est.bar_left == pytest.approx(wide, abs=0.01)


def test_a_boss_that_shrinks_the_bar_does_not_change_its_usual_width():
    run = at_boss(learned(), 3)
    for i in range(400):
        r = ReelReading(TRACK, 960, 800, 800 + int(0.42 * 0.8 * 776), 0.6, exact=True)
        run.read(halibut(0.294, 0.63, 0.5), TRACK, 1.0, r, 11 + i / 60)
    assert run.full == pytest.approx(0.42, abs=0.01)


def sword(img, at, wide=5):
    x = 572 + int(at * 776)
    cv2.rectangle(img, (x - wide // 2, 880), (x + wide // 2, 965), (42, 43, 170), -1)


def test_the_bar_leaves_a_sword_before_it_strikes():
    img = halibut(0.29, 0.71, 0.5, over=lambda i: (sword(i, 0.35), sword(i, 0.9)))
    assert terminus.swords(View(img, TRACK)) == pytest.approx([0.35, 0.9], abs=0.004)
    small = cv2.resize(img, (1280, 720), interpolation=cv2.INTER_AREA)
    assert terminus.swords(View(small, Track(606, 627, 381, 899), 2 / 3)) == pytest.approx([0.35, 0.9], abs=0.006)
    assert not terminus.swords(View(halibut(0.29, 0.71, 0.5, over=lambda i: sword(i, 0.35, 40)), TRACK))
    good = ReelReading(TRACK, 960, 797, 1123, 0.3, exact=True)
    for boss, moves in ((22, True), (25, True), (21, False)):
        run = at_boss(learned(), boss)
        for t in (11.0, 11.05):
            run.read(img, TRACK, 1.0, good, t)
        aim = run.steer(0.5, 0.29, 0.71, 0.5, 11.05)
        assert (aim - 0.21 > 0.36) == moves and abs(aim - 0.5) < 0.21
        assert run.dodged == moves
        run.read(halibut(0.29, 0.71, 0.5), TRACK, 1.0, good, 11.3)
        assert run.steer(0.5, 0.29, 0.71, 0.5, 11.3) == 0.5


BLUE, ORANGE, GREY, YELLOW = (184, 102, 50), (75, 103, 188), (96, 74, 81), (102, 180, 181)


def patch(img, a, b, color):
    img[909:940, 572 + int(a * 776):572 + int(b * 776)] = color


def draw(kind, img):
    """The mark of an attack that lands at 0.42 to 0.52 or so."""
    if kind == "trident":
        patch(img, 0.44, 0.50, BLUE)
    elif kind == "spear":
        patch(img, 0.44, 0.50, ORANGE)
    elif kind == "lightning":
        patch(img, 0.40, 0.54, GREY)
        patch(img, 0.46, 0.48, YELLOW)
    elif kind == "beam":
        for x in (0.40, 0.54):
            cv2.line(img, (572 + int(x * 776), 0), (572 + int(x * 776), 1079), (190, 70, 185), 6)
    else:
        x = 572 + int(0.47 * 776)
        cv2.rectangle(img, (x - 100, 330), (x + 100, 440), (22, 140, 216), -1)


@pytest.mark.parametrize("scale", (1.0, 2 / 3))
@pytest.mark.parametrize("kind, a, b", [("trident", 0.44, 0.50), ("spear", 0.44, 0.50), ("lightning", 0.40, 0.54),
                                        ("beam", 0.40, 0.54), ("harp", 0.41, 0.53)])
def test_reading_where_an_attack_will_land(kind, a, b, scale):
    img = halibut(0.29, 0.71, 0.6, over=lambda i: draw(kind, i))
    bare = halibut(0.29, 0.71, 0.6)
    img, bare = (cv2.resize(i, (int(1920 * scale), int(1080 * scale)), interpolation=cv2.INTER_AREA) for i in (img, bare))
    track = Track(*(int(round(v * scale)) for v in (909, 940, 572, 1348)))
    every = ("trident", "spear", "lightning", "beam")
    if kind == "harp":
        assert terminus.harp(View(img, track, scale)) == pytest.approx((a, b), abs=0.012)
    else:
        (name, x, z), = terminus.marks(View(img, track, scale), every)
        assert name == kind and (x, z) == pytest.approx((a, b), abs=0.012)
    assert not terminus.marks(View(bare, track, scale), every) and terminus.harp(View(bare, track, scale)) is None


def face(kind, boss, fish, half=0.21, shown=0.6):
    """The bar follows the steering while an attack is marked and lands. Returns (run, [(time, bar's middle)])."""
    run, ctl = at_boss(learned(), boss), SmartController(BarModel(1.3, 1.3, 0.06), 0.63, 0.12)
    ctl.learn, ctl.calm = False, terminus.CALM
    x, v, held, changed, path = fish, 0.0, False, -9.0, []
    for i in range(150):
        now = 20 + i * 0.02
        img = halibut(x - half, x + half, fish, over=(lambda i_: draw(kind, i_)) if 0.4 <= now - 20 <= 0.4 + shown else None)
        r = ReelReading(TRACK, 572 + fish * 776, 572 + int((x - half) * 776), 572 + int((x + half) * 776), 0.5, exact=True)
        if kind == "harp":
            run.look_up(img, TRACK, 1.0, now)
        run.read(img, TRACK, 1.0, r, now)
        aim = run.steer(fish, x - half, x + half, fish, now)
        ctl.calm = None if run.leaving else terminus.CALM
        want = ctl.update(now, aim, x - half, x + half, held=held, changed_at=changed, acts_at=now)
        if want != held:
            held, changed = want, now
        v += (1.3 if held else -1.3) * 0.02
        x += v * 0.02
        path.append((now - 20.4, x))
    return run, path


@pytest.mark.parametrize("kind, boss", [("trident", 19), ("lightning", 21), ("beam", 23), ("harp", 20), ("trident", 25)])
def test_the_bar_is_away_when_a_heavy_attack_lands(kind, boss):
    run, path = face(kind, boss, 0.55)
    lands = terminus.MARKS_S[kind]
    a, b = (0.40, 0.54) if kind in ("lightning", "beam") else (0.44, 0.50) if kind == "trident" else (0.41, 0.53)
    at = [x for t, x in path if abs(t - lands) < 0.06]
    assert all(x - 0.21 > b - 0.01 or x + 0.21 < a + 0.01 for x in at), at
    assert run.dodged == 1
    assert sum(abs(x - 0.55) > 0.21 for t, x in path) * 0.02 < 0.9       # and soon back on the fish
    assert abs(path[-1][1] - 0.55) < 0.21


def test_a_light_attack_is_not_worth_losing_the_fish():
    run, path = face("spear", 22, 0.47)
    assert all(abs(x - 0.47) < 0.21 for _t, x in path) and not run.dodged


def test_only_what_costs_more_than_the_fish_is_worth_leaving_it_for():
    run = terminus.Run()
    worth = lambda kind, beyond: run._worth_it([kind], 0.5 + 0.2 + beyond, 0.5, 0.2)
    assert worth("harp", 0.15) and worth("lightning", 0.05) and worth("beam", 0.0)
    assert not worth("beam", 0.05) and not worth("lightning", 0.15) and not worth("harp", 0.4)


def test_marks_only_count_for_the_bosses_that_make_them():
    for boss, sure in ((7, True), (24, True), (19, False)):
        run = at_boss(learned(), boss, sure)
        good = ReelReading(TRACK, 572 + 0.47 * 776, 800, 1126, 0.3, exact=True)
        for i in range(60):
            run.read(halibut(0.29, 0.71, 0.47, over=lambda im: draw("trident", im)), TRACK, 1.0, good, 20 + i / 40)
            assert run.steer(0.47, 0.29, 0.71, 0.47, 20 + i / 40) == 0.47


def test_a_sword_too_near_the_fish_is_not_worth_losing_it():
    run = at_boss(learned(), 22)
    good = ReelReading(TRACK, 960, 797, 1123, 0.3, exact=True)
    for t in (11.0, 11.05):
        run.read(halibut(0.29, 0.71, 0.5, over=lambda i: sword(i, 0.47)), TRACK, 1.0, good, t)
    assert run.steer(0.5, 0.29, 0.71, 0.5, 11.05) == 0.5


def red_progress(img, fill):
    img[980:984, 751:1169] = (25, 20, 35)
    img[980:984, 751:751 + int(418 * fill)] = (8, 8, 75)


def test_red_progress_is_read_and_not_taken_for_empty():
    for fill in (0.2, 0.45, 0.9):
        img = halibut(0.29, 0.71, 0.5, over=lambda i: red_progress(i, fill))
        empty = ReelReading(TRACK, 960, 797, 1123, 0.0, exact=True)
        got = at_boss(learned(), 15).read(img, TRACK, 1.0, empty, 11.0)
        assert got.progress == pytest.approx(fill, abs=0.02) and got.bar_found
        assert at_boss(learned(), 14).read(img, TRACK, 1.0, empty, 11.0) is empty
    blue = halibut(0.29, 0.71, 0.5, over=lambda i: cv2.rectangle(i, (751, 980), (960, 983), (190, 85, 80), -1))
    assert terminus.read_red(View(blue, TRACK)) == (False, None)


def test_a_whipped_bar_is_small_and_slow():
    run = at_boss(learned(), 15)
    small = ReelReading(TRACK, 960, 880, 880 + int(0.21 * 776), 0.4, exact=True)
    whole = ReelReading(TRACK, 960, 797, 1123, 0.4, exact=True)
    for r, slow in ((whole, None), (small, 0.43), (whole, None)):
        run.read(halibut(0.29, 0.71, 0.5), TRACK, 1.0, r, 11.0)
        assert run.slowed(11.0) == slow


def test_a_fish_outside_the_bar_comes_before_a_harpoons_mark():
    run = at_boss(learned(), 16)
    assert run.steer(0.80, 0.29, 0.71, 0.70) == 0.80
    assert run.steer(0.65, 0.29, 0.71, 0.55) == 0.55


def test_only_this_bosss_warnings_count():
    s = bossbook.WarningSpotter([bossbook.Warning("above", 20, 200, 200, 9, 10, owner=o)
                                 for o in ("Unknown boss", "Helios Sunray")])
    show = lambda: s._match(5.0, bossbook._Seen(5.0, 5.0, "above", (0.4, 0.5), 20, 200, 200))
    for n, sure, there in ((20, True, True), (25, True, True), (22, True, False), (3, True, False), (3, False, True)):
        s.owners = at_boss(terminus.Run(), n, sure).warned_by()
        s._seen.clear()
        show()
        assert (s.danger(5.1) is not None) == there


def test_a_slowed_bar_is_told_by_how_it_moves():
    for real, told in ((0.2, 0.2), (1.0, 1.0)):
        c = SmartController(BarModel(1.3, 1.3, 0.06))
        x, v, held, changed, was = 0.5, 0.0, False, -9.0, []
        for i in range(200):
            now = i * 0.02
            x, v = x + v * 0.02, v + (1.3 if (was[-3] if len(was) > 2 else False) else -1.3) * real * 0.02
            c.slowed = 0.2 if now > 1 else None
            c.learn = False
            want = c.update(now, 0.5, x - 0.2, x + 0.2, held=held, changed_at=changed, acts_at=now)
            was.append(held)
            if want != held:
                held, changed = want, now
        assert c._pull == told and abs(x - 0.5) < 0.2
        c.slowed = None
        c.update(9.0, 0.5, 0.3, 0.7, held=held)
        assert c._pull == 1.0


# ------------------------------------------------------------------ a thrown bar
def throw(regrip, side, seconds=4.0, lock_s=0.8, dt=0.055, n=16):
    """A boss throws the bar to `side` (1 right). The game then ignores the button until it changes again after
    the lock. The button already is what brings the bar back. Returns (seconds until the bar turned, clicks)."""
    run = at_boss(terminus.Run(), n)
    x, v, half, want = 0.5, 0.0, 0.1, side < 0
    held, game, changed = want, side > 0, -1.0
    t = clicks = 0
    while t < seconds:
        for _ in range(11):
            v += (1.3 if game else -1.3) * dt / 11
            x += v * dt / 11
            if not half <= x <= 1 - half:
                x, v = min(1 - half, max(half, x)), -0.55 * v
        t += dt
        if t > lock_s and game == want:
            return t, clicks
        press = want
        if regrip and run.regrip(t, x - half, x + half, held, changed, 0.09):
            press, clicks = not want, clicks + 1
        if press != held:
            held, changed = press, t
            if t > lock_s:
                game = held
    return None, clicks


@pytest.mark.parametrize("side", [1, -1])
def test_a_thrown_bar_is_clicked_back(side):
    """Dec 26, Ancestral Abaia: thrown to the right with the button let go, the bar stayed there until the end."""
    assert throw(False, side)[0] is None
    back, clicks = throw(True, side)
    assert back is not None and back < 1.4 and clicks <= 4


def test_only_bosses_that_throw_the_bar_get_extra_clicks():
    assert throw(True, 1, n=15) == (None, 0)


@pytest.mark.parametrize("held", [True, False])
def test_a_bar_that_answers_is_left_alone(held):
    run = at_boss(terminus.Run(), 14)
    for i in range(12):                      # braking counts as answering, and so does bouncing off an end
        t = i * 0.055
        x = 0.5 + (-0.5 * t + 0.65 * t * t if held else 0.5 * t - 0.65 * t * t)
        assert not run.regrip(t, x - 0.1, x + 0.1, held, -1.0, 0.09)
    run.begin()
    for i in range(20):                      # held at the right end, or let go at the left one: it belongs there
        left = 0.8 if held else 0.0
        assert not run.regrip(5 + i * 0.055, left, left + 0.2, held, -1.0, 0.09)


# ------------------------------------------------------------------ the engine
def play(monkeypatch, tmp_path, frames, seconds):
    """Runs a Terminus run over a script of (until, picture)."""
    from PySide6.QtWidgets import QApplication
    app = QApplication.instance() or QApplication([])
    monkeypatch.setenv("FISCH_MACRO_HOME", str(tmp_path))
    monkeypatch.setattr(win32, "foreground_roblox", lambda: 1)

    class Grab(FakeGrabber):
        def grab(self, region):
            t = time.monotonic() - self.t0
            img = next((f for until, f in frames if t < until), frames[-1][1])
            x, y, w, h = region
            return img[y:y + h, x:x + w].copy()
    monkeypatch.setattr(live_engine, "Grabber", Grab)
    eng = live_engine.LiveEngine()
    eng.input = FakeInput(eng._may_send)
    eng.terminus = True
    news, catches = [], []
    eng.terminus_news.connect(news.append)
    eng.catch_finished.connect(catches.append)
    eng.configure(PROFILE)
    eng.start()
    end = time.monotonic() + seconds
    while time.monotonic() < end and not (news and news[-1].get("over")):
        app.processEvents()
        time.sleep(0.02)
    eng.stop()
    app.processEvents()
    assert not catches and not eng.input.mouse_held
    assert not [e for e in eng.input.events if e not in ("down", "up")]     # no key, no click anywhere
    return eng, news


def bosses():
    bare, bar = fg.scene(), fg.scene()
    fg.hotbar(bar)
    reel = fg.reel(fg.scene(), 700, 1100, progress=0.5)
    flash = reel.copy()
    fg.hotbar(flash)
    return bare, bar, reel, flash, fg.reel(fg.scene(), 851, 960, progress=0.97)


def test_a_run_reels_boss_after_boss_and_never_casts(monkeypatch, tmp_path):
    bare, bar, reel, flash, full = bosses()
    done = bar.copy()
    cv2.putText(done, "Terminus Challenge Complete!", (790, 880), cv2.FONT_HERSHEY_SIMPLEX, 0.7, (80, 200, 60), 2)
    frames = [(0.5, bar), (0.8, bare), (1.4, counter(reel.copy(), 24)), (2.0, reel), (2.1, flash), (2.7, reel),
              (3.1, full), (4.3, bare), (5.5, reel), (5.9, full), (6.6, bare), (99, done)]
    eng, news = play(monkeypatch, tmp_path, frames, 12)
    assert news[-1]["over"] == "done"
    assert [n["boss"] for n in news if n["boss"]][0] == 24 and news[-1]["boss"] == 25
    assert news[-1]["reels"] == 2                                     # the hotbar's flash didn't end the reel
    start = eng.input.down_times[0] - FakeGrabber.started
    assert start > 0.8                                                # nothing before the first reel
    assert not [t for t in eng.input.down_times if 4.0 < t - FakeGrabber.started < 4.3]     # nor between them
    book = terminus.Book(tmp_path / "terminus.json")
    assert (book.best, book.clears) == (25, 1)


def test_a_boss_at_98_percent_is_still_steered(monkeypatch, tmp_path):
    """Dec 25: the bar was let go at 98%, the reel stayed open, the fish got out and the boss took it all back."""
    _bare, bar, reel, _flash, _full = bosses()
    nearly = [fg.reel(fg.scene(), 700, 1100, progress=p) for p in (0.9, 0.95, 1.0)]
    left = fg.reel(fg.scene(), 600, 760, progress=1.0)             # the fish is out on the right: hold
    frames = [(1.2, counter(reel.copy(), 6)), (1.8, reel), (2.0, nearly[0]), (2.2, nearly[1]), (2.6, nearly[2]),
              (3.6, left), (99, bar)]
    eng, _news = play(monkeypatch, tmp_path, frames, 8)
    assert [t for t in eng.input.down_times if 2.6 < t - FakeGrabber.started < 3.2]


def test_a_lost_run_names_the_boss(monkeypatch, tmp_path):
    _bare, bar, reel, _flash, _full = bosses()
    _eng, news = play(monkeypatch, tmp_path, [(1.2, counter(reel.copy(), 6)), (2.0, reel), (99, bar)], 8)
    assert news[-1]["over"] == "lost" and "boss 6, Ancient Goldwraith" in news[-1]["text"]
    book = terminus.Book(tmp_path / "terminus.json")
    assert book.best == 5 and "lost at boss 6, Ancient Goldwraith" in record_text(book)


def test_the_words_end_a_lost_run_at_once(monkeypatch, tmp_path):
    bare, bar, reel, _flash, _full = bosses()
    lost = bare.copy()                          # no hotbar: only the words tell
    cv2.putText(lost, "Terminus Challenge Failed.", (740, 880), cv2.FONT_HERSHEY_SIMPLEX, 0.8, (102, 47, 207), 2)
    _eng, news = play(monkeypatch, tmp_path, [(1.2, counter(reel.copy(), 3)), (2.0, reel), (99, lost)], 6)
    assert news[-1]["over"] == "lost" and "boss 3, Scylla" in news[-1]["text"]


def test_a_run_waits_for_roblox_instead_of_pausing(monkeypatch, tmp_path):
    """Start is pressed in the app, so Roblox isn't focused yet. The first run paused itself there."""
    _bare, bar, reel, _flash, _full = bosses()
    lost = []
    focus = live_engine.LiveEngine.start

    def start(eng):
        eng.focus_lost.connect(lambda: lost.append(1))
        since = time.monotonic()
        monkeypatch.setattr(win32, "foreground_roblox", lambda: 1 if time.monotonic() - since > 0.8 else None)
        focus(eng)
    monkeypatch.setattr(live_engine.LiveEngine, "start", start)
    eng, news = play(monkeypatch, tmp_path, [(2.5, counter(reel.copy(), 6)), (99, bar)], 8)
    assert not lost and eng.input.down_times[0] - FakeGrabber.started > 0.7
    assert news[-1]["over"] == "lost" and news[-1]["reels"] == 1


def test_the_pages_words(tmp_path):
    assert "first boss" in describe({"boss": None, "reels": 0})
    assert describe({"boss": 7, "name": "Bloop Fish", "sure": True, "reels": 7}) == "Boss 7 of 25: Bloop Fish"
    assert describe({"boss": 3, "name": "Scylla", "sure": True, "reels": 3, "expect": "it bites"}) \
        == "Boss 3 of 25: Scylla. Watching for: it bites."
    (tmp_path / "t.json").write_text("[broken")
    assert record_text(terminus.Book(tmp_path / "t.json")) == "No runs yet."


def test_the_session_of_a_run(monkeypatch, tmp_path):
    """No breaks in a run, its bosses aren't catches, and the session stops when the run is over."""
    from PySide6.QtWidgets import QApplication

    from fisch_macro.core.engine import FishingEngine, SessionController
    _app = QApplication.instance() or QApplication([])
    profile = {"safety": {"break_every_min": 1, "break_every_max": 1, "breaks_enabled": True}}
    c = SessionController(FishingEngine(), lambda: ("Main", profile))
    news, ends = [], []
    c.terminus_news.connect(news.append)
    c.session_ended.connect(lambda _stats, why: ends.append(why))
    c.start(terminus=True)
    assert c.running and c.terminus and c.engine.terminus and c._next_break_at is None
    c.engine.terminus_news.emit({"boss": 7, "name": "Bloop Fish", "sure": True, "reels": 7})
    assert c.running and news[-1]["boss"] == 7
    c.engine.terminus_news.emit({"boss": 7, "over": "lost", "text": "Terminus run lost at boss 7, Bloop Fish"})
    assert not c.running and ends == ["Terminus run lost at boss 7, Bloop Fish"] and not c.goal_reached
    c.start()                                   # ordinary fishing afterwards casts again
    assert not c.terminus and not c.engine.terminus
    c.stop()


def braked_at(calm, slowed=None):
    """Where the bar's middle is when the steering first brakes on its way from 0.25 to a fish at 0.7."""
    c = SmartController(BarModel(1.3, 1.3, 0.06), 0.63, 0.12)
    c.calm, c.slowed, c.learn = calm, slowed, False
    for i in range(80):
        t = i * 0.02
        x = 0.25 + 1.3 * (slowed or 1) * t * t / 2
        if not c.update(t, 0.7, x - 0.17, x + 0.17, held=True, changed_at=-1.0, acts_at=t):
            return x
    return None


def test_calm_steering_brakes_earlier_but_not_with_a_slowed_bar():
    assert braked_at(terminus.CALM) < braked_at(None) - 0.03
    assert braked_at(terminus.CALM, 0.43) == braked_at(None, 0.43)


def test_the_bar_is_expected_to_bounce_off_the_end():
    c = SmartController(BarModel(1.3, 1.3, 0.0))
    c._presses = [(-math.inf, False)]
    x, v = c._carry_on(0.21, -0.75, 0.0, 0.1, 0.17)
    assert x == pytest.approx(0.17) and v == pytest.approx(BOUNCE * (0.75 + 1.3 * 0.1))


def lands(soft):
    """A bar a whip made small and slow comes in fast to a fish near the right end. Frames with the fish inside."""
    c = SmartController(BarModel(1.3, 1.3, 0.06), 0.72, 0.12)
    c.slowed, c.learn, c._pull, c._pull_from = 0.43, False, 0.43, 0.0
    if not soft:
        c._too_hard = lambda *_a: False
    x, v, held, changed, inside = 0.70, 0.62, True, -1.0, 0
    for i in range(75):
        now = i * 0.02
        want = c.update(now, 0.92, x - 0.095, x + 0.095, held=held, changed_at=changed, acts_at=now)
        if want != held:
            held, changed = want, now
        v += (0.56 if held else -0.56) * 0.02
        x += v * 0.02
        if x > 0.905:
            x, v = 0.905, -BOUNCE * v
        inside += abs(x - 0.92) <= 0.095
    return inside


def test_a_slowed_bar_does_not_hit_the_end_so_hard_that_it_loses_the_fish():
    assert lands(True) > lands(False)
