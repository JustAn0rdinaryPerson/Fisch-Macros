"""Each rod's own reel art (data/reel_designs.json): the reader finds the track, bar, fish line and
progress of a reel drawn that way, and leaves everything else alone. The reels are drawn here from the
measured numbers; no wiki picture is part of the repository."""
import cv2
import numpy as np
import pytest

from fisch_macro.core import reeldesign, reellook, vision
from fisch_macro.core import reeldesign as rd
from fisch_macro.core.calibration import ReelLearner
from fisch_macro.core.live_engine import LiveEngine
from fisch_macro.core.vision import Track

ALL = reeldesign.designs()
SCENE = (70, 78, 74)


def one(name):
    return next(d for d in ALL if d.name == name)


def paint(d, fish=420, left=250, right=620, fill=0.4, scene=SCENE):
    """The strip with a reel in this design's colors: fish and bar ends in strip px. `scene`: one color,
    or a picture of the strip's size."""
    s = np.empty((rd.STRIP_H, rd.STRIP_W, 3), np.float32)
    s[:] = scene
    x0, x1 = rd.PAD_X, rd.PAD_X + rd.TRACK_W
    track = rd._along(d.track, rd.TRACK_W)
    s[110:141, x0:x1] = track if d.solid else 0.3 * s[110:141, x0:x1] + 0.7 * track
    bar = rd._along(d.bar, right - left)
    bar[:rd.END_N], bar[-rd.END_N:] = d.left, d.right
    s[106:146, left:right] = bar
    px0, px1, py0, py1 = d.box
    n = px1 - px0
    if len(d.fill):
        cut = int(n * fill)
        s[py0 - 1:py1 + 1, px0:px1] = rd._along(d.empty, n)
        s[py0 - 1:py1 + 1, px0:px0 + cut] = rd._along(d.fill, cut)
    for (y0, y1), colors, w in zip(((88, 106), (106, 146), (146, 160)), d.fish, d.fish_weight):
        for i in np.flatnonzero(w > 0.3):
            s[y0:y1, fish - rd.FISH_HALF + i] = colors[i]
    return s.clip(0, 255).astype(np.uint8)


def screen(strip, scale=1.0, dy=0):
    """The strip where the reel sits on a 1920x1080 screen (scaled to other sizes)."""
    img = np.full((1080, 1920, 3), SCENE, np.uint8)
    y, x = rd.REST_TOP - rd.PAD_TOP + dy, 960 - rd.STRIP_W // 2
    img[y:y + rd.STRIP_H, x:x + rd.STRIP_W] = strip
    return img if scale == 1.0 else cv2.resize(img, None, fx=scale, fy=scale, interpolation=cv2.INTER_AREA)


X = 960 - rd.STRIP_W // 2           # screen x of the strip's first column


# ------------------------------------------------------------------ what to look for
@pytest.mark.parametrize("d", ALL, ids=lambda d: d.name)
def test_every_design_reads_its_own_reel(d):
    r = d.read_strip(paint(d, scene=(8, 8, 8)))
    assert r is not None
    assert abs(r[0] - 420) <= 4 and abs(r[1] - 250) <= 6 and abs(r[2] - 620) <= 6
    if len(d.fill):
        assert r[3] == pytest.approx(0.4, abs=0.04)


@pytest.mark.parametrize("d", ALL, ids=lambda d: d.name)
def test_over_a_brighter_scene_a_design_reads_right_or_not_at_all(d):
    """Some designs are black on black: when the scene hides the bar's ends, the usual readers must judge."""
    r = d.read_strip(paint(d))
    assert r is None or (abs(r[0] - 420) <= 4 and abs(r[1] - 250) <= 6 and abs(r[2] - 620) <= 6)


def test_a_see_through_bar_is_read_by_its_frame_over_a_bright_scene():
    """Astraeus Serenade in game: the scene shines through its dark bar, which read as bare track."""
    d = one("Astraeus Serenade")
    s = paint(d).astype(np.float32)
    s[108:144, 252:614] += np.linspace(5, 70, 362)[None, :, None]         # the scene shining through
    s[111:140, 70:250] += 45
    s[111:140, 620:846] += 30
    line = np.array([90, 196, 216]), np.array([250, 90, 160])
    s[106:146, 250:252], s[106:146, 618:620] = line
    for (y0, y1), colors, w in zip(((88, 106), (106, 146), (146, 160)), d.fish, d.fish_weight):
        for i in np.flatnonzero(w > 0.3):
            s[y0:y1, 410 + i] = colors[i]
    r = d.read_strip(s.clip(0, 255).astype(np.uint8))
    assert r is not None
    assert abs(r[0] - 420) <= 4 and abs(r[1] - 250) <= 5 and abs(r[2] - 620) <= 5


@pytest.mark.parametrize("rod, count", [
    ("Doomsekkar Rod", 2), ("Eldritch Rod", 1), ("Frostbane Rod", 1), ("Sword of Light", 1), ("Webweaver Rod", 1),
    ("Verdant Oath", 2), ("Lemonade Serenade", 5)])
def test_the_rods_only_the_fandom_wiki_shows_have_designs(rod, count):
    assert len(reeldesign.for_rod(rod)) >= count


def test_a_symbol_on_the_bar_is_not_the_fish():
    """Boglin Branch wraps a grey X around the bar's middle, which starts right behind the fish line."""
    d = one("Boglin Branch")
    s = paint(d, fish=560)
    r = d.read_strip(s)
    assert r is not None and abs(r[0] - 560) <= 4
    assert abs(r[1] - 250) <= 6 and abs(r[2] - 620) <= 6


def test_a_full_progress_bar_that_ends_like_an_empty_one_is_full():
    """Boglin Branch: white to purple when full, black to the same purple when empty."""
    d = one("Boglin Branch")
    for fill in (0.15, 0.5, 0.9, 1.0):
        assert d.read_strip(paint(d, fill=fill))[3] == pytest.approx(fill, abs=0.04)
    assert np.abs(d.fill[-1] - d.empty[-1]).max() < 25


def test_a_whirlpool_over_the_bars_end_does_not_move_it():
    """Chasm-Stalker's whirlpool washes the bar's end out in pale blue, and the track beside it. It
    comes mid-reel, when the bar's width is known."""
    d = one("Chasm-Stalker")
    s = paint(d, fish=360).astype(np.float32)
    for x in range(480, 680):
        k = max(0.0, 1 - abs(x - 580) / 100)
        s[112:140, x] = s[112:140, x] * (1 - 0.75 * k) + np.array([225, 200, 190]) * 0.75 * k
    s = s.clip(0, 255).astype(np.uint8)
    cv2.ellipse(s, (575, 126), (22, 18), 20, 0, 300, (245, 225, 215), 5)
    r = d.read_strip(s, width=370, last_fish=355, last_bar=430)
    assert r is not None and abs(r[0] - 360) <= 4
    assert abs(r[1] - 250) <= 6 and abs(r[2] - 620) <= 8


def test_the_bar_of_a_split_verdant_oath_is_its_green_middle():
    """The two logs beside the green cost 20% progress when the fish touches them: not the bar."""
    d = one("Verdant Oath (split bar)")
    s = paint(d, fish=470, left=380, right=560)
    s[106:146, 300:380] = s[106:146, 560:640] = (38, 88, 122)
    r = d.read_strip(s)
    assert r is not None and abs(r[0] - 470) <= 4
    assert abs(r[1] - 380) <= 6 and abs(r[2] - 560) <= 6


def test_a_progress_bar_far_below_the_track_is_read():
    """Webweaver hangs its progress bar under the spider's legs, twice as far down as other rods."""
    d = one("Webweaver Rod")
    assert d.read_strip(paint(d, fill=0.6))[3] == pytest.approx(0.6, abs=0.04)


def test_bombs_on_the_track_are_not_the_fish():
    """Doomsekkar drops pumpkin bombs on the track: green and purple blobs, 60 px wide."""
    d = one("Doomsekkar Rod (first art)")
    s = paint(d)
    for x in (120, 700, 790):
        cv2.circle(s, (x, 126), 26, (110, 30, 60), -1)
        cv2.circle(s, (x, 126), 27, (40, 230, 130), 3)
    r = d.read_strip(s)
    assert r is not None and abs(r[0] - 420) <= 4
    assert abs(r[1] - 250) <= 6 and abs(r[2] - 620) <= 6


@pytest.mark.parametrize("name", ["Lemonade Serenade", "Cerebra"])
def test_a_track_of_colored_glass_is_read_over_a_bright_scene(name):
    """Bright over the wiki's black, but in game the sand and the sky shine through these tracks."""
    d = one(name)
    s = paint(d)
    glass = (0.6 * rd._along(d.track, rd.TRACK_W) + 0.4 * np.array([170, 215, 250])).clip(0, 255)
    s[110:141, 70:250], s[110:141, 620:846] = glass[:180], glass[550:]
    r = d.read_strip(s)
    assert r is not None and abs(r[0] - 420) <= 4
    assert abs(r[1] - 250) <= 6 and abs(r[2] - 620) <= 6


@pytest.mark.parametrize("name", ["Lemonade Serenade", "Cerebra"])
@pytest.mark.parametrize("fill", [0.12, 0.5, 0.97, 1.0])
def test_a_see_through_progress_bar_is_read_over_a_bright_scene(name, fill):
    """Its empty part is black on the wiki's black; over a bright sky it is grey."""
    d = one(name)
    s = paint(d, fill=fill)
    px0, px1, py0, py1 = d.box
    s[py0 - 1:py1 + 1, px0 + int((px1 - px0) * fill):px1] = (138, 108, 126)
    assert d.find_progress(s.astype(np.float32)) == pytest.approx(fill, abs=0.04)


# ------------------------------------------------------------------ what to leave alone
@pytest.mark.parametrize("name", ["Onirifalx", "Tryhard Rod", "Fabulous Rod"])
def test_a_slash_across_the_bar_is_not_the_fish(name):
    d = one(name)
    s = paint(d)
    cv2.line(s, (500, 84), (560, 165), (255, 255, 255), 5)
    r = d.read_strip(s)
    assert r is not None and abs(r[0] - 420) <= 4
    assert abs(r[1] - 250) <= 6 and abs(r[2] - 620) <= 6


def test_a_bare_scene_is_no_reel():
    rng = np.random.default_rng(3)
    s = cv2.GaussianBlur(rng.integers(0, 255, (rd.STRIP_H, rd.STRIP_W, 3), np.uint8), (0, 0), 6)
    assert [d.name for d in ALL if d.read_strip(s)] == []


def test_another_rods_reel_is_never_read_wrong():
    """With the wrong rod picked, a design may read a reel it shares its colors with, but only right."""
    wrong = []
    for on_screen in ("Onirifalx", "Darkheart", "Lullaby", "Beach Ball Rod"):
        s = paint(one(on_screen))
        for d in ALL:
            r = d.read_strip(s)
            if r and (abs(r[0] - 420) > 6 or abs(r[1] - 250) > 8 or abs(r[2] - 620) > 8):
                wrong.append((on_screen, d.name, r))
    assert wrong == []


# ------------------------------------------------------------------ which design, and where
def test_a_rod_is_found_by_its_name_or_the_profiles():
    assert {d.name for d in reeldesign.for_rod("fabulous rod")} == {"Fabulous Rod"}
    assert {d.name for d in reeldesign.for_rod("Flimsy Rod", "Fabulous")} == {"Fabulous Rod"}
    assert {d.rod for d in reeldesign.for_rod("Lemonade Serenade")} == {"Lemonade Serenade"}    # and its skins
    assert reeldesign.for_rod("Flimsy Rod", "My profile") == ()
    assert reeldesign.for_rod("", "") == ()


@pytest.mark.parametrize("scale", [1.0, 2 / 3, 4 / 3])
def test_the_reel_is_read_on_the_whole_screen(scale):
    d = one("Fabulous Rod")
    r = reeldesign.read(screen(paint(d), scale), (d,), scale)
    assert r is not None and r.exact and r.bar_found
    assert abs(r.fish_x / scale - (X + 420)) <= 5
    assert abs(r.bar_left / scale - (X + 250)) <= 6 and abs(r.bar_right / scale - (X + 620)) <= 6
    assert abs(r.track.left / scale - 572) <= 2 and abs(r.track.top / scale - 909) <= 2


def test_the_reel_is_read_in_a_cut_out_around_a_known_track():
    d = one("Fabulous Rod")
    img = screen(paint(d), dy=4)[820:1000, 520:1400]
    known = Track(93, 124, 52, 828)
    r = reeldesign.read(img, (d,), 1.0, (520, 820), known)
    assert r is not None and abs(r.fish_x - (X + 420 - 520)) <= 4 and abs(r.bar_left - (X + 250 - 520)) <= 6


def test_a_picture_without_the_reels_spot_is_no_reel():
    assert reeldesign.read(np.zeros((50, 60, 3), np.uint8), ALL[:2], 1.0) is None


# ------------------------------------------------------------------ the engine and calibration
def test_the_engine_reads_a_custom_reel_it_could_not_before():
    d = one("Darkheart")
    img = screen(paint(d))
    engine = LiveEngine()
    engine.configure({"rod": {"name": "Darkheart"}, "detection": {}})
    r, by_look = engine._read_reel(img, 1.0, (0, 0), None, lambda: None, region=[0, 0, 1920, 1080])
    assert r is not None and r.exact and not by_look and abs(r.fish_x - (X + 420)) <= 4


def test_the_usual_readers_still_judge_when_the_design_is_not_there():
    engine = LiveEngine()
    engine.configure({"rod": {"name": "Darkheart"}, "detection": {}})
    usual = vision.ReelReading(Track(909, 940, 572, 1348), 960.0, 800, 1100, 0.5)
    r, _ = engine._read_reel(np.full((1080, 1920, 3), SCENE, np.uint8), 1.0, (0, 0), None, lambda: usual,
                             region=[0, 0, 1920, 1080])
    assert r is usual


def test_calibration_labels_frames_with_the_design():
    d = one("Darkheart")
    f = reellook.label(screen(paint(d)), (0, 0), 1.0, designs=(d,))
    assert f.exact and abs(f.fish - (X + 420)) <= 4
    assert abs(f.bar[0] - (X + 250)) <= 6 and abs(f.bar[1] - (X + 620)) <= 6


def test_the_learner_is_told_the_rods_designs():
    d = one("Darkheart")
    learner = ReelLearner(designs=(d,))
    learner.start_reel()
    img = screen(paint(d))
    for _ in range(40):
        learner.record(img, (0, 0), Track(909, 940, 572, 1348), 1.0)
    assert learner.end_reel(1.0, 1080, force=True, wait=True)
    assert learner._pool[0].exact and abs(learner._pool[0].bar[0] + learner._pool[0].origin[0] - (X + 250)) <= 6


def test_once_a_skin_is_on_screen_only_it_is_read(monkeypatch):
    """Three Lemonade skins read on every frame took longer than a frame lasts."""
    skins = reeldesign.for_rod("Lemonade Serenade")
    shown = next(d for d in skins if d.skin == "Blueberry Serenade")
    img = screen(paint(shown, scene=(8, 8, 8)))
    first = reeldesign.read(img, skins)
    tried = []
    real = rd.Design.read_strip
    monkeypatch.setattr(rd.Design, "read_strip", lambda self, *a: tried.append(self.name) or real(self, *a))
    again = reeldesign.read(img, skins, last_fish=first.fish_x, last_bar=first.bar_center, width=first.bar_width)
    assert again == first and tried == [shown.name]


@pytest.mark.parametrize("other, want", [(500, 460), (None, 420), (800, 420)])
def test_two_fish_are_aimed_at_together_when_the_bar_can_hold_both(other, want):
    """D.R.E.D. hooks two fish at once: both in the bar fill it twice as fast. Too far apart for the
    bar, the white one counts."""
    d = one("D.R.E.D.")
    s = paint(d)
    if other:
        for (y0, y1), colors, w in zip(((88, 106), (106, 146), (146, 160)), d.fish2, d.fish2_weight):
            for i in np.flatnonzero(w > 0.3):
                s[y0:y1, other - rd.FISH_HALF + i] = colors[i]
    r = d.read_strip(s)
    assert r is not None and abs(r[0] - want) <= 4
    assert abs(r[1] - 250) <= 6 and abs(r[2] - 620) <= 6


@pytest.mark.parametrize("rod", ["Santa's Wishkeeper", "Cupid's Bow", "Evil Pitchfork", "Fangsplitter", "Hammyshork",
                                 "Liberty-Line", "Meteoric Rod", "Milk Rod", "Noiseform", "Luminescent Oath",
                                 "Dutchman's Rod", "D.R.E.D.", "Oppressor", "Part", "Pinion's Aria", "Random Rod",
                                 "Record Breaker", "Rod of the Singularity", "Sand Castle Caster",
                                 "Soulseamed Felina", "Stellarwave Melody", "Tiki Rod", "Xorcist"])
def test_the_rods_only_showcase_videos_show_have_designs(rod):
    assert reeldesign.for_rod(rod)


@pytest.mark.parametrize("up", [0, 60, 250, 420])
def test_floaties_rising_reel_is_followed(up):
    """The Floatie Rod's whole reel rises up the screen while the fish is in the bar."""
    d = one("Floatie Rod")
    img = screen(paint(d), dy=-up)
    top = rd.REST_TOP - up
    for known in (None, Track(top + 5, top + 36, 572, 1348)):        # first seen, or where it was a moment ago
        r = reeldesign.read(img, (d,), known=known)
        assert r is not None and abs(r.track.top - top) <= 1
        assert abs(r.fish_x - (X + 420)) <= 4 and abs(r.bar_left - (X + 250)) <= 6
    engine = LiveEngine()
    engine.configure({"rod": {"name": "Floatie Rod"}, "detection": {}})
    r, _ = engine._read_reel(img, 1.0, (0, 0), None, lambda: None, region=[0, 0, 1920, 1080])
    assert r is not None


def test_other_reels_are_not_looked_for_up_the_screen():
    d = one("Darkheart")
    assert reeldesign.read(screen(paint(d), dy=-250), (d,)) is None


def test_what_hides_the_fish_is_not_the_bars_end():
    """The Nutcracker Caster's doll stands on the fish, wider than its line, over the bar."""
    d = one("Nutcracker Caster (over the fish)")
    s = paint(d, fish=355)
    s[106:146, 326:386] = (60, 60, 190)
    s[112:146, 345 - 14:345 + 34] = (235, 235, 240)
    for (y0, y1), colors, w in zip(((88, 106), (106, 146), (146, 160)), d.fish, d.fish_weight):
        for i in np.flatnonzero(w > 0.3):
            s[y0:y1, 345 + i] = colors[i]
    r = d.read_strip(s)
    assert r is not None and abs(r[1] - 250) <= 6 and abs(r[2] - 620) <= 6


def test_a_bar_that_suddenly_reads_another_size_is_not_believed_right_after_the_design(monkeypatch):
    """Noiseform's symbol boxes hide the bar for a moment: the design finds none, and the usual reader took
    a box for the bar. The fish is kept, and the bar is carried on from where it was."""
    from fisch_macro.core import live_engine
    d = one("Darkheart")
    engine = LiveEngine()
    engine.configure({"rod": {"name": "Darkheart"}, "detection": {}})
    track, where = Track(909, 940, 572, 1348), {"region": [0, 0, 1920, 1080]}
    now = [100.0]
    monkeypatch.setattr(live_engine.time, "monotonic", lambda: now[0])
    r, _ = engine._read_reel(screen(paint(d)), 1.0, (0, 0), track, lambda: None, **where)
    assert r.bar_found
    bare = np.full((1080, 1920, 3), SCENE, np.uint8)
    seen = X + 420.0, X + 435.0

    def usual(left, right):
        reading = vision.ReelReading(track, X + 424.0, left, right, 0.5)
        return engine._read_reel(bare, 1.0, (0, 0), track, lambda: reading, *seen, **where)[0]
    now[0] += 0.1
    box = usual(X + 560, X + 620)
    assert box.fish_x == X + 424.0 and not box.bar_found and box.progress == 0.5
    assert usual(X + 255, X + 622).bar_found            # the size it was: believed
    now[0] += live_engine.DESIGN_BAR_S
    assert usual(X + 560, X + 620).bar_found            # still so after a while: the bar did change


# ------------------------------------------------------------------ the second group of showcase rods
def sized(d, strip):
    """The strip on a 1920x1080 screen at this design's own size and place."""
    img = np.full((1080, 1920, 3), SCENE, np.uint8)
    big = cv2.resize(strip, None, fx=d.size, fy=d.size, interpolation=cv2.INTER_LINEAR)
    y, x = int(round(d.rest - rd.PAD_TOP * d.size)), int(round(960 - rd.STRIP_W / 2 * d.size))
    x0, w = max(0, -x), min(1920, x + big.shape[1]) - max(0, x)
    h = min(1080 - y, big.shape[0])
    img[y:y + h, max(0, x):max(0, x) + w] = big[:h, x0:x0 + w]
    return img


def test_a_rods_bigger_reel_is_read_at_its_own_size_and_place():
    """Stellarwave Melody's reel is a quarter bigger than the usual one, and a little lower."""
    d = one("Stellarwave Melody")
    assert d.size > 1.2
    left, right = 120, 800
    img = sized(d, paint(d, fish=420, left=left, right=right))

    def x(v):
        return 960 + (v - rd.STRIP_W / 2) * d.size
    engine = LiveEngine()
    engine.configure({"rod": {"name": "Stellarwave Melody"}, "detection": {}})
    r, _ = engine._read_reel(img, 1.0, (0, 0), None, lambda: None, region=[0, 0, 1920, 1080])
    assert r is not None and abs(r.track.width - rd.TRACK_W * d.size) <= 3
    for known in (None, r.track):
        r = reeldesign.read(img, (d,), known=known)
        assert r is not None and abs(r.fish_x - x(420)) <= 5
        assert abs(r.bar_left - x(left)) <= 7 and abs(r.bar_right - x(right)) <= 7
        assert r.progress == pytest.approx(0.4, abs=0.04)


def test_a_bar_as_wide_as_the_track_is_read():
    """The Part's bar covers its whole track, so no end of it shows."""
    d = one("Part")
    r = reeldesign.read(screen(paint(d, left=rd.PAD_X, right=rd.PAD_X + rd.TRACK_W)), (d,))
    assert r is not None and abs(r.fish_x - (X + 420)) <= 4
    assert abs(r.bar_left - 572) <= 2 and abs(r.bar_right - 1348) <= 2


def test_when_an_effect_hides_the_bars_end_the_fish_is_still_the_designs():
    """The Oppressor's white brackets over the bar's end: the usual reader took a line of the art for the
    fish, far from the one this rod's design read for certain."""
    d = one("Oppressor")
    engine = LiveEngine()
    engine.configure({"rod": {"name": "Oppressor"}, "detection": {}})
    known = Track(909, 940, 572, 1348)
    s = paint(d, fish=420, left=250, right=580)
    r, _ = engine._read_reel(screen(s), 1.0, (0, 0), known, lambda: None, X + 420, X + 415, [0, 0, 1920, 1080])
    assert r is not None and r.bar_found
    s[104:148, 200:640] = (250, 40, 250)                         # nothing of the bar can be seen
    s[88:160, 410:431] = paint(d, fish=420, left=250, right=580)[88:160, 410:431]
    wrong = vision.ReelReading(known, X + 80.0, X + 60, X + 390, 0.4)
    r, _ = engine._read_reel(screen(s), 1.0, (0, 0), known, lambda: wrong, X + 420, X + 415, [0, 0, 1920, 1080])
    assert r is not None and abs(r.fish_x - (X + 420)) <= 4 and not r.bar_found


@pytest.mark.parametrize("fish", [300, 420, 700])
def test_a_sand_pile_is_read_by_its_color_whatever_lies_on_it(fish):
    """The Sand Castle Caster's bar has no straight ends, and a red bucket and a blue shovel on it."""
    d = one("Sand Castle Caster")
    s = paint(d, fish=fish, left=250, right=590)
    for i, x in enumerate(range(250, 270)):                       # the pile's sloping ends
        s[106:140 - i, x] = s[106:140 - i, 589 - x + 250] = np.uint8(rd._along(d.track, rd.TRACK_W)[100])
    s[104:122, 330:356] = (50, 50, 190)
    s[100:126, 560:580] = (190, 150, 90)
    r = d.read_strip(s)
    assert r is not None and abs(r[0] - fish) <= 4
    assert abs(r[1] - 250) <= 12 and abs(r[2] - 590) <= 12


@pytest.mark.parametrize("rod", ["Santa's Wishkeeper", "Milk Rod"])
@pytest.mark.parametrize("fill, gain", [(0.35, 0.0), (0.35, 0.1), (0.67, 0.0), (0.8, 0.15)])
def test_a_gain_drawn_in_color_counts_as_progress(rod, fill, gain):
    """These rods draw each gain in other colors at the end of the fill. Read with the design's own
    colors that came out as 3 to 12% (near full: the reel would be taken for a new one) or not at all."""
    img = screen(paint(one(rod)))
    x, w = 960 - 214, 428
    y = rd.REST_TOP + rd.TRACK_H + 33
    a, b = x + int(w * fill), x + int(w * (fill + gain))
    img[y:y + 8, x:x + w] = 32
    img[y:y + 8, x:a] = 252
    for i, color in enumerate(((160, 230, 170), (190, 120, 250), (245, 240, 90))):
        img[y:y + 8, a + i * (b - a) // 3:a + (i + 1) * (b - a) // 3] = color
    r = reeldesign.read(img, (one(rod),))
    assert r is not None and r.progress is not None and abs(r.progress - fill - gain) <= 0.02


@pytest.mark.parametrize("fish", [300, 420, 458, 700])
def test_the_halibut_fish_is_found_beside_and_on_the_gold_ornament(fish):
    """Its wiki picture has the fish on the frame's ornament, which stays in the middle in game: in a video the
    reader took the ornament for the fish, or read nothing at all."""
    d = one("Halibut Harpoon")
    s = paint(d, fish=fish, scene=(210, 205, 200)).astype(np.float32)
    s[96:106, 70:846] = s[146:154, 70:846] = (60, 160, 200)                  # the gold frame ...
    s[92:97, 446:471] = s[152:158, 446:471] = (90, 170, 205)                 # ... and its ornament
    s[90:150, fish - 10:fish + 11] = s[90:150, fish - 24:fish - 3]            # the line alone, thin and black
    s[90:150, fish - 2:fish + 3] = (10, 8, 8)
    soft = cv2.resize(cv2.resize(s, None, fx=0.4, fy=0.4, interpolation=cv2.INTER_AREA), (rd.STRIP_W, rd.STRIP_H))
    for img in (s, soft):                                                     # sharp, and as soft as a video
        r = d.read_strip(img.clip(0, 255).astype(np.uint8))
        assert r is not None and abs(r[0] - fish) <= 3
        assert abs(r[1] - 250) <= 6 and abs(r[2] - 620) <= 6


def test_a_nearly_full_progress_bar_over_snow_is_not_full():
    """The empty part lets the scene through. Too short to learn it from, it passed for filled from 85% on."""
    d = one("Halibut Harpoon")
    for fill in (0.3, 0.8, 0.88, 0.93, 1.0):
        s = paint(d, fill=fill)
        x0, x1, y0, y1 = d.box
        s[y0 - 1:y1 + 1, x0 + int((x1 - x0) * fill):x1] = (72, 74, 76)
        assert d.read_strip(s)[3] == pytest.approx(fill, abs=0.04)


def tinted(s):
    """The strip on the red screen of a player who died (colors of the Dec 24 clip)."""
    s = s.astype(np.float32)
    return np.stack([s[..., 0] * 0.87, s[..., 1] * 0.86, s[..., 2] * 0.9 + 22], axis=-1).clip(0, 255).astype(np.uint8)


def test_a_slash_over_the_halibut_fish_does_not_hide_it():
    d = one("Halibut Harpoon")
    s = paint(d, fish=458, left=308, right=610)
    cv2.line(s, (434, 162), (482, 86), (235, 235, 240), 3)
    r = d.read_strip(s, width=302, last_fish=458, last_bar=459)
    assert r is not None and abs(r[0] - 458) <= 3 and abs(r[1] - 308) <= 6 and abs(r[2] - 610) <= 6


def test_the_tinted_track_is_not_learned_as_the_bar():
    """Dec 24: the player died while calibrating. On the red screen the track beside the bar read as a bar that
    had lost the fish, and its color was learned as one of the bar's."""
    d = one("Halibut Harpoon")
    f = reellook.label(tinted(paint(d, fish=458, left=308, right=610)), (502, 799), 1.0,
                       known=Track(110, 141, 70, 846), designs=(d,), expected=0.4)
    assert f.bar is None or (abs(f.bar[0] - 308) <= 8 and abs(f.bar[1] - 610) <= 8)
    img = tinted(paint(d, fish=458, left=308, right=610))
    at = Track(110, 141, 70, 846)
    assert reellook._swapped(img, vision.ReelReading(at, 458, 78, 306, None, exact=True), (d,), 1.0)
    assert not reellook._swapped(img, vision.ReelReading(at, 458, 308, 610, None, exact=True), (d,), 1.0)
    outside = tinted(paint(d, fish=700, left=308, right=610))
    assert not reellook._swapped(outside, vision.ReelReading(at, 700, 308, 610, None, exact=True), (d,), 1.0)


def test_a_look_that_learned_the_track_as_the_bar_is_dropped_once():
    d = one("Halibut Harpoon")
    look = reellook.ReelLook(track=[572, 909, 1348, 940], widths=[0.39], bar=reellook.Palette([1], ["#5348A0"]),
                             bar_off=reellook.Palette([1], ["#3E2165"]))
    assert not look.took_track_for_bar((d,))                                  # learned with the check in place
    old = look.to_json()
    del old["labels"]                                                         # saved by an older version
    old = reellook.ReelLook.from_json(old)
    assert old.took_track_for_bar((d,)) and not old.took_track_for_bar(())
    old.bar_off = reellook.Palette([1], ["#5348A0"])
    assert not old.took_track_for_bar((d,))
