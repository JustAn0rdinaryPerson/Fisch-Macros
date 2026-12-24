"""The games some rods play on top of the reel (core/skills.py) and Tranquility's music game
(core/musicgame.py). Every scene is drawn here, at 1920x1080 size, with the places, sizes, colors and speeds
measured on showcase videos."""
import functools
import random
import time

import cv2
import numpy as np
import pytest

from fisch_macro.core import live_engine, musicgame, skills, win32
from fisch_macro.core.reel import BarModel, BellController, bell_rod
from fisch_macro.core.vision import Track

TRACK = Track(909, 940, 572, 1348)
WHITE, BLACK = (255, 255, 255), (0, 0, 0)


@functools.lru_cache(maxsize=None)
def _scene(color):
    img = np.full((1080, 1920, 3), color, np.uint8)
    y, x = np.mgrid[:1080, :1920]
    img[(x // 60 + y // 45) % 2 == 0] = tuple(int(c * 1.25) for c in color)
    img[909:940, 572:1348] = (22, 20, 20)
    return img


def scene(color=(70, 62, 66)):
    return _scene(color).copy()


def view(img, scale=1.0):
    if scale == 1.0:
        return skills.View(img, TRACK)
    big = cv2.resize(img, None, fx=scale, fy=scale, interpolation=cv2.INTER_AREA if scale < 1 else cv2.INTER_LINEAR)
    return skills.View(big, Track(*(int(round(v * scale)) for v in (909, 940, 572, 1348))), scale)


def px(share):
    return int(round(572 + 776 * share))


# ------------------------------------------------------------------ where the bar goes
def test_cover_keeps_both_when_it_can():
    assert skills.cover(0.5, 0.52, 0.15) == pytest.approx(0.52)
    c = skills.cover(0.8, 0.3, 0.1)                       # too far apart: the spot, from the fish's side
    assert 0.7 < c < 0.8
    assert skills.cover(0.02, 0.5, 0.1) >= 0.1            # the bar can't leave the track


def test_clear_of_goes_to_the_near_side():
    assert skills.clear_of([(0.45, 0.55)], 0.52, 0.1) == pytest.approx(0.65)
    assert skills.clear_of([(0.45, 0.55)], 0.2, 0.1) == pytest.approx(0.2)
    assert skills.clear_of([(0.05, 0.95)], 0.5, 0.1) is None


# ------------------------------------------------------------------ the parry
def brackets(img, x, width, lit=False, y=(898, 950)):
    a, b = int(x - width / 2), int(x + width / 2)
    if lit:
        img[y[0] + 4:y[1] - 4, a + 4:b - 4] = 190
    n = 14 if width < 80 else 20
    for cx, way in ((a, 1), (b - 4, -1)):
        for cy, down in ((y[0], 1), (y[1] - 4, -1)):
            x0, x1 = sorted((cx if way == 1 else cx + 4, (cx if way == 1 else cx + 4) + way * n))
            img[cy:cy + 4, x0:x1] = 250
            y0, y1 = sorted((cy if down == 1 else cy + 4, (cy if down == 1 else cy + 4) + down * 14))
            img[y0:y1, cx:cx + 4] = 250
    cv2.fillPoly(img, [np.array([[x, 904], [x + 20, 924], [x, 944], [x - 20, 924]], np.int32)], (12, 12, 12))
    img[914:928, int(x) - 1:int(x) + 2] = 250
    img[931:934, int(x) - 1:int(x) + 2] = 250
    return img


def parry_width(t):                          # closes in, slower and slower, then stays: lit from 0.8 s to 1.08 s
    return 54 + 66 * max(0.0, 1 - t / 0.75) ** 1.3


@pytest.mark.parametrize("scale", [1.0, 1.3333])
def test_brackets_are_found(scale):
    b = skills.find_brackets(view(brackets(scene(), 1230, 100), scale))
    assert b is not None and abs(b.x - 270) <= 3 and abs(b.width - 100) <= 5


@pytest.mark.parametrize("fps", [30, 60, 144])
def test_the_parry_is_pressed_while_lit(fps):
    sk = skills.Parry()
    pressed = []
    for i in range(int(1.4 * fps)):
        t = i / fps
        img = scene() if t > 1.08 else brackets(scene(), 1230, parry_width(t), lit=t >= 0.8)
        p = sk.look(view(img), t, 1 / fps)
        if t > 0.2:
            spot = sk.steer(t, 0.5, 0.75, 0.95, 0.5)
            if t < 1.08:
                assert abs(spot - (1230 - 572) / 776) < 0.1          # the bar goes over the landing spot
        if p:
            pressed.append(t + p.wait)
            assert p.key == "special"
    assert len(pressed) == 1 and 0.8 <= pressed[0] <= 0.95
    assert sk.shown == 1


def test_no_brackets_no_parry():
    sk = skills.Parry()
    assert all(sk.look(view(scene()), i / 60, 1 / 60) is None for i in range(5))
    assert sk.steer(0.1, 0.5, 0.4, 0.6, 0.5) == 0.5


# ------------------------------------------------------------------ the record
def dial(img, needle, sweet):
    c = (960, 367)
    cv2.circle(img, c, 140, (26, 16, 14), -1)
    cv2.circle(img, c, 34, (190, 150, 140), -1)
    cv2.ellipse(img, c, (125, 125), -90, sweet - 20, sweet + 20, (160, 55, 240), 16)
    cv2.ellipse(img, c, (125, 125), -90, sweet - 6, sweet + 6, (90, 225, 250), 16)
    a = np.radians(needle)
    p = [(int(960 + r * np.sin(a)), int(367 - r * np.cos(a))) for r in (98, 132)]
    cv2.line(img, *p, (245, 245, 245), 10)
    return img


@pytest.mark.parametrize("sweet", [70, 138, 200, 305])
@pytest.mark.parametrize("fps", [30, 60])
def test_the_record_is_pressed_on_the_yellow(sweet, fps):
    sk, hits = skills.RecordCheck(), []
    r = random.Random(sweet)
    for i in range(int(1.2 * fps)):
        t = i / fps + r.uniform(-0.002, 0.002)
        img = dial(scene(), 360 * t, sweet) if t < 1.0 else scene()
        p = sk.look(view(img), t, 1 / fps)
        if p:
            hits.append(360 * (t + p.wait + skills.PRESS_LEAD_S))
    assert len(hits) == 1 and abs(hits[0] - sweet) <= 6
    assert sk.shown == 1


# ------------------------------------------------------------------ static, ghost fish
def badge(img):
    x, y = 960 - 224, 909 - 44
    img[y:y + 21, x:x + 41] = (34, 40, 48)
    cv2.putText(img, "RMB", (x + 7, y + 15), cv2.FONT_HERSHEY_SIMPLEX, 0.38, WHITE, 2)
    return img


def test_static_is_spent_only_when_the_badge_shows():
    assert skills.static_ready(view(badge(scene((90, 130, 150)))))
    assert not skills.static_ready(view(scene((90, 130, 150))))
    assert not skills.static_ready(view(scene((20, 20, 20))))
    sk = skills.StaticCharge()
    out = [sk.look(view(badge(scene((90, 130, 150)))), i / 60, 1 / 60) for i in range(30)]
    assert [p.key for p in out if p] == ["right"]


def walls(img, share):
    w = int(776 * share)
    for y in range(830, 940):
        c = (np.array((110, 200, 80)) * (0.35 + 0.65 * (y - 830) / 110)).astype(int)
        img[y, 572:572 + w] = img[y, 1348 - w:1348] = c
    return img


def test_ghost_fish_stop_when_none_are_left():
    assert skills.wall_width(view(scene())) == 0
    assert abs(skills.wall_width(view(walls(scene(), 0.06))) - 0.06) < 0.01
    sk, sent, stored = skills.GhostFish(), 0, 3
    for i in range(60 * 12):
        img = walls(scene(), 0.03 * min(sent, stored)) if sent else scene()
        sent += sk.look(view(img), i / 60, 1 / 60) is not None
    assert sent == stored + skills.GhostFish.TRIES


# ------------------------------------------------------------------ the zodiac
def sign(i, size, thick):
    """Twelve made-up signs, all different."""
    img = np.zeros((60, 60), np.uint8)
    r = random.Random(100 + i)
    pts = [(r.randint(6, 54), r.randint(6, 54)) for _ in range(5)] + [(6, 30), (54, 28), (30, 6), (28, 54)]
    r.shuffle(pts)
    for a, b in zip(pts[:6], pts[1:6]):
        cv2.line(img, a, b, 255, thick)
    ys, xs = np.nonzero(img)
    img = img[ys.min():ys.max() + 1, xs.min():xs.max() + 1]
    k = min(size[0] / img.shape[1], size[1] / img.shape[0])
    return cv2.resize(img, None, fx=k, fy=k, interpolation=cv2.INTER_AREA)


def put(img, m, x, y, color, glow=None):
    h, w = m.shape
    full = np.zeros(img.shape[:2], np.float32)
    full[y - h // 2:y - h // 2 + h, x - w // 2:x - w // 2 + w] = m / 255.0
    if glow is not None:
        halo = np.clip(cv2.GaussianBlur(full, (0, 0), 4) * 1.6, 0, 1)[..., None] * 0.7
        img[:] = (img * (1 - halo) + np.array(glow) * halo).astype(np.uint8)
    img[:] = (img * (1 - full[..., None]) + np.array(color) * full[..., None]).astype(np.uint8)


def zodiac(order, lit):
    img = np.full((1080, 1920, 3), (20, 8, 16), np.uint8)
    track = np.linspace(0, 1, 870)[None, :, None]
    img[909:957, 480:1350] = (np.array((230, 200, 170)) * (1 - track) + np.array((160, 95, 110)) * track).astype(np.uint8)
    for i in range(12):
        x = int(round(960 - 365 + i * 66.4))
        put(img, sign(i, (33, 30), 6), x, 909 - 166, (240, 240, 240))
        star = np.array([[x, 769], [x + 7, 799], [x, 829], [x - 7, 799]], np.int32)
        cv2.fillPoly(img, [star], WHITE if i < lit else (90, 40, 60))
    for place, i in enumerate(order):
        if i >= lit:
            put(img, sign(i, (64, 48), 6), int(round(960 - 480 + place * 87.27)), 937, (165, 95, 130), (240, 200, 225))
    return img


def test_zodiac_signs_are_clicked_in_order():
    order = list(range(12))
    random.Random(4).shuffle(order)
    track = Track(909, 957, 480, 1440)
    sk, lit, t, clicks = skills.Zodiac(), 0, 0.0, []
    img = zodiac(order, lit)
    while t < 25 and lit < 12:
        p = sk.look(skills.View(img, track), t, 1 / 60)
        t += 1 / 60
        if p:
            place = int(round((p.at[0] - 480) / 87.27))
            clicks.append(order[place])
            assert p.key == "click" and abs(p.at[1] - 937) < 10
            if order[place] == lit:
                lit += 1
                img = zodiac(order, lit)
    assert lit == 12 and len(clicks) <= 16, clicks


def test_no_zodiac_row_no_click():
    sk = skills.Zodiac()
    assert all(sk.look(view(scene()), i / 60, 1 / 60) is None for i in range(20))


# ------------------------------------------------------------------ games the bar moves for
def rock(img, x, gold):
    cv2.circle(img, (x, 925), 27, (150, 175, 195), -1)
    img[870:880, x - 45:x + 45] = 25
    img[872:878, x - 43:x - 43 + int(86 * gold)] = (30, 170, 245)
    return img


def test_the_bar_leaves_the_rock_just_in_time():
    assert skills.find_rock(view(scene())) is None
    x, share = skills.find_rock(view(rock(scene((200, 150, 90)), 900, 0.5)))
    assert abs(x + 60) <= 3 and abs(share - 0.5) < 0.1
    sk, at = skills.Meteor(), {}
    for i in range(120):
        t = i / 60
        sk.look(view(rock(scene((200, 150, 90)), 960, min(1.0, t / 2))), t, 1 / 60)
        at[t] = sk.steer(t, 0.5, 0.35, 0.65, 0.5)
    assert at[0.5] == 0.5                                       # plenty of time: on the fish
    last = at[119 / 60]
    assert last - 0.15 >= 0.565 or last + 0.15 <= 0.435        # off the rock when it hits


def doll(img, x, solid):
    o = img.copy()
    o[905:1010, x - 95:x + 95] = (20, 10, 150)
    o[925:985, x - 20:x + 20] = 235
    img[:] = cv2.addWeighted(o, 1.0 if solid else 0.45, img, 0.0 if solid else 0.55, 0)
    return img


def test_the_bar_gets_off_the_fish_for_the_bite():
    x = px(0.6)
    assert skills.doll_solid(view(doll(scene((130, 90, 80)), x, True)), 0.6)
    assert not skills.doll_solid(view(doll(scene((130, 90, 80)), x, False)), 0.6)
    sk, at = skills.Nutcracker(), {}
    for i in range(60 * 4):
        t = i / 60
        sk.look(view(doll(scene((130, 90, 80)), x, 1.0 <= t < 2.55)), t, 1 / 60)
        at[i] = sk.steer(t, 0.6, 0.5, 0.7, 0.6)
    assert at[50] == 0.6 and at[215] == 0.6                      # before and after: on the fish
    assert abs(at[145] - 0.6) >= 0.1                            # as it bites: off it
    assert sk.bites == 1


SHAPE_XS = {"circle": 0.2, "square": 0.5, "triangle": 0.8}


def shape(img, kind, x, y, r, color):
    if kind == "circle":
        cv2.circle(img, (x, y), r, color, -1, cv2.LINE_AA)
    elif kind == "square":
        cv2.rectangle(img, (x - r, y - r), (x + r, y + r), color, -1)
    else:
        cv2.fillPoly(img, [np.array([[x, y - r], [x + r, y + r], [x - r, y + r]], np.int32)], color, cv2.LINE_AA)
    return img


def zones(img):
    for kind, at in SHAPE_XS.items():
        x = px(at)
        img[912:938, x - 46:x + 46] = {"circle": (70, 110, 20), "square": (90, 90, 90), "triangle": (10, 12, 8)}[kind]
        shape(img, kind, x, 925, 9, WHITE)
        img[921:927, x] = 205 if kind == "square" else 60
    return img


def sign_over(img, kind):
    o = shape(img.copy(), kind, 960, 570, 140, (4, 6, 4))
    return cv2.addWeighted(o, 0.7, img, 0.3, 0)


@pytest.mark.parametrize("kind", skills.SHAPES)
def test_the_bar_goes_to_the_zone_with_the_signs_shape(kind):
    back = scene((60, 130, 70))
    assert set(skills.find_zones(view(zones(back.copy())))) == set(skills.SHAPES)
    sk = skills.Shapes()
    signs = [(0.5, 0.7), (0.85, 1.05), (1.2, 1.4)]
    for i in range(200):
        t = i / 60
        img = sign_over(back, kind) if any(a <= t < b for a, b in signs) else back
        img = zones(img.copy()) if t >= 1.75 else img
        sk.look(view(img), t, 1 / 60)
        aim = sk.steer(t, 0.5, 0.4, 0.6, 0.5)
        if t < 1.7:
            assert aim == 0.5
    lo, hi = aim - 0.1, aim + 0.1
    for k, x in SHAPE_XS.items():
        touches = lo < x + 0.06 and hi > x - 0.06
        assert touches == (k == kind), (k, aim)


def test_without_a_sign_the_bar_stays_off_all_zones():
    sk = skills.Shapes()
    for i in range(110):
        sk.look(view(zones(scene((60, 130, 70)))), i / 60, 1 / 60)
        aim = sk.steer(i / 60, 0.5, 0.45, 0.55, 0.5)
    assert all(abs(aim - x) >= 0.05 + 0.06 for x in SHAPE_XS.values())


def marks(img, ats, red=(37, 30, 190)):
    img[909:940, 572:1348] = (70, 60, 215)
    for at in ats:
        x = px(at)
        cv2.rectangle(img, (x - 9, 897), (x + 9, 936), (17, 16, 100), -1)
        cv2.rectangle(img, (x - 4, 901), (x + 4, 922), red, -1)
        cv2.circle(img, (x, 929), 3, red, -1)
    return img


def test_the_bar_dodges_the_slashes():
    found = skills.find_marks(view(marks(scene(), (0.3, 0.5, 0.7))))
    assert [round(view(scene()).share(x), 2) for x in found] == [0.3, 0.5, 0.7]
    assert skills.find_marks(view(marks(scene(), ()))) == []
    sk = skills.Slashes()
    for i in range(5):
        sk.look(view(marks(scene(), (0.3, 0.5, 0.7))), i / 60, 1 / 60)
    aim = sk.steer(5 / 60, 0.5, 0.42, 0.58, 0.5)
    assert all(abs(aim - m) >= 0.08 for m in (0.3, 0.5, 0.7))


def spindle(img, marker):
    pts = [[720, 560], [780, 534], [960, 520], [1140, 534], [1200, 560], [1140, 586], [960, 600], [780, 586]]
    cv2.fillPoly(img, [np.array(pts, np.int32)], (75, 70, 238))
    gem = np.array([[960, 522], [980, 542], [980, 578], [960, 598], [940, 578], [940, 542]], np.int32)
    cv2.fillPoly(img, [gem], (25, 140, 250))
    cv2.polylines(img, [gem], True, WHITE, 3)
    x = int(960 + 240 * marker)
    cv2.rectangle(img, (x - 6, 510), (x + 6, 610), WHITE, -1)
    cv2.rectangle(img, (x - 1, 516), (x + 1, 604), (150, 150, 250), -1)
    return img


@pytest.mark.parametrize("fps", [30, 60])
def test_the_counterattack_is_pressed_on_the_middle(fps):
    sk, out = skills.Slashes(), []
    for i in range(int(0.9 * fps)):
        t = i / fps
        p = sk.look(view(spindle(scene(), -0.95 + 1.9 * t)), t, 1 / fps)
        if p:
            out.append(-0.95 + 1.9 * (t + p.wait + skills.PRESS_LEAD_S))
    assert len(out) == 1 and abs(out[0]) <= 0.06


def note(img, x, y):
    color = (250, 215, 215)
    for dx in (-14, 14):
        cv2.ellipse(img, (x + dx, y - 7), (10, 7), 0, 0, 360, color, -1)
    cv2.rectangle(img, (x - 8, y - 45), (x - 3, y - 7), color, -1)
    cv2.rectangle(img, (x + 19, y - 45), (x + 24, y - 7), color, -1)
    cv2.rectangle(img, (x - 8, y - 48), (x + 24, y - 38), color, -1)
    return img


def test_the_bar_catches_falling_notes():
    sk = skills.FallingNotes()
    for i in range(50):
        t = i / 60
        sk.look(view(note(scene((60, 50, 50)), px(0.8), int(720 + 220 * t))), t, 1 / 60)
        aim = sk.steer(t, 0.5, 0.4, 0.6, 0.5)
    assert abs(aim - 0.8) < 0.1                                  # under the note as it lands
    still = skills.FallingNotes()
    for i in range(30):
        still.look(view(note(scene((60, 50, 50)), px(0.8), 850)), i / 60, 1 / 60)
        assert still.steer(i / 60, 0.5, 0.4, 0.6, 0.5) == 0.5    # hanging still: not a falling note


# ------------------------------------------------------------------ the bell
@pytest.mark.parametrize("push,fall,half", [(2.2, 2.2, 0.15), (4.0, 3.0, 0.12)])
def test_the_bell_rings_in_time_and_the_fish_stays_in(push, fall, half):
    ctl, r = BellController(BarModel()), random.Random(3)
    x, v, fish, goal, held, changed, inside, turn = 0.5, 0.0, 0.5, 0.5, False, -9.0, 0, 0.0
    presses = []
    n = 60 * 15
    for i in range(n):
        t = i / 60
        if t >= turn:
            goal, turn = r.uniform(0.1, 0.9), t + r.uniform(0.6, 1.6)
        fish += max(-0.005, min(0.005, goal - fish))
        want = ctl.beat_step(t, fish, x - half, x + half, held, t - changed)
        if want != held:
            held, changed = want, t
            presses += [t] if held else []
        v += (push if held else -fall) / 60
        x += v / 60
        if not half <= x <= 1 - half:
            x, v = min(max(x, half), 1 - half), 0.0
        inside += abs(fish - x) <= half
    gaps = np.diff(presses)
    assert inside / n >= 0.9
    assert ((gaps >= 0.13) & (gaps <= 0.42)).mean() >= 0.9
    run = best = 0
    for g in gaps:
        run = run + 1 if 0.13 <= g <= 0.42 else 0
        best = max(best, run)
    assert best >= 9                                             # ten in a row: the bonus


def test_which_rods_have_a_game():
    for rod, kind in (("Oppressor", skills.Parry), ("Record Breaker", skills.RecordCheck), ("Xorcist", skills.StaticCharge),
                      ("Dutchman's Rod", skills.GhostFish), ("Stellarwave Melody", skills.Zodiac),
                      ("Meteoric Rod", skills.Meteor), ("Nutcracker Caster", skills.Nutcracker),
                      ("Pinion's Aria", skills.FallingNotes), ("Noiseform", skills.Shapes), ("MiguRod", skills.Slashes)):
        assert type(skills.for_rod(rod)) is kind
    assert type(skills.for_rod("Flimsy Rod", "my oppressor")) is skills.Parry
    assert skills.for_rod("Flimsy Rod", "Main") is None
    assert bell_rod("Jinglestar Rod") and not bell_rod("Requiem")


def test_the_rods_are_spelled_as_in_the_app():
    from fisch_macro.core import rods
    names = [n.lower() for n in rods.rod_names()] if hasattr(rods, "rod_names") else [r.name.lower() for r in rods.rods()]
    for key in (*skills.ROD_SKILLS, "jinglestar", "tranquility"):
        assert any(key in n for n in names), key


def test_every_key_can_be_pressed():
    for key in skills.SPECIAL_KEYS:
        assert key == "right click" or key in win32.SCAN
    for keys in ("DFJK", "asdf", "zx,.", "qwop", "1234"):
        assert all(k in win32.SCAN for k in musicgame.clean_keys(keys))
    assert musicgame.clean_keys("DF") == musicgame.clean_keys("aabb") == musicgame.clean_keys("← ↑") == "dfjk"


# ------------------------------------------------------------------ Tranquility
COLORS = [(255, 255, 90), (250, 90, 130), (150, 245, 255), (190, 100, 245)]


def lanes(notes, glow=(), fill=0.4):
    img = np.full((1080, 1920, 3), 22, np.uint8)
    for lane, c in enumerate(COLORS):
        x = 960 + musicgame.LANES[lane]
        cv2.rectangle(img, (x - 82, 150), (x + 82, 918), tuple(int(v * 0.12 + 15) for v in c), -1)
        cv2.circle(img, (x, 830), 47, tuple(int(v * 0.85) for v in c), 9)
        if lane in glow:
            cv2.circle(img, (x, 830), 62, c, 30)
    for lane, y in notes:
        x, c = 960 + musicgame.LANES[lane], COLORS[lane]
        if y > 90:
            cv2.circle(img, (x, int(y)), 47, tuple(int(v * 0.55) for v in c), -1)
            cv2.circle(img, (x, int(round(y))), 47, c, 9)
    img[:150] = 22
    cv2.rectangle(img, (671, 1020), (1250, 1032), (60, 60, 60), 1)
    img[1021:1031, 672:672 + int(578 * fill)] = 255
    return img


def chart(speed, gap, start=1.5, end=4.0, seed=1):
    r, t, due = random.Random(seed), start, []
    while t < end:
        due += [(t, lane) for lane in r.sample(range(4), r.choice((1, 1, 2)))]
        t += gap
    return due


def falling(due, now, speed):
    return ([(lane, 830 - (d - now) * speed) for d, lane in due if 0 < d - now < 1.2],
            {lane for d, lane in due if 0 <= now - d < 0.12})


@pytest.mark.parametrize("speed,gap,fps", [(750, 0.3, 60), (1100, 0.15, 60), (1500, 0.2, 60), (900, 0.25, 144)])
def test_every_note_is_played_on_its_ring(speed, gap, fps):
    due, p, out, r = chart(speed, gap), musicgame.Player(), [], random.Random(2)
    for i in range(int(4.3 * fps)):
        now = i / fps + r.uniform(-0.002, 0.002)
        for h in p.update(now, musicgame.cut(lanes(*falling(due, now, speed))), 1 / fps):
            out.append((now + h.wait + musicgame.LEAD_S, h.lane))
    assert len(out) == len(due)
    for d, lane in due:
        assert min(abs(t - d) for t, q in out if q == lane) <= 0.025


def test_frozen_notes_wait():
    """Some fish stop the notes for a moment: nothing is pressed until they go on."""
    p, out, y = musicgame.Player(), [], 200.0
    for i in range(180):
        now = i / 60
        speed = 0 if 0.6 <= now < 1.6 else 800
        hits = p.update(now, musicgame.cut(lanes([(1, y)] if y < 830 else [])), 1 / 60)
        out += [(now, y) for _h in hits]
        y += speed / 60
    assert len(out) == 1 and out[0][0] > 1.6 and out[0][1] > 740


def test_only_the_music_game_is_the_music_game():
    assert musicgame.is_open(musicgame.cut(lanes([])))
    assert musicgame.is_open(musicgame.cut(cv2.resize(lanes([]), None, fx=4 / 3, fy=4 / 3), 4 / 3))
    assert not musicgame.is_open(musicgame.cut(scene()))
    assert not musicgame.is_open(musicgame.cut(np.full((1080, 1920, 3), 255, np.uint8)))
    assert abs(musicgame.read_progress(musicgame.cut(lanes([], fill=0.62))) - 0.62) < 0.02


# ------------------------------------------------------------------ in the engine
def run_engine(monkeypatch, picture, rod, seconds, **settings):
    from PySide6.QtWidgets import QApplication

    from tests.test_live_engine import PROFILE, FakeInput
    app = QApplication.instance() or QApplication([])
    t0 = []

    class Grab:
        def __init__(self):
            t0.append(time.monotonic())

        def grab(self, region):
            a, b, w, h = region
            return picture(time.monotonic() - t0[0])[b:b + h, a:a + w].copy()

        def close(self):
            pass
    monkeypatch.setattr(win32, "foreground_roblox", lambda: 1)
    monkeypatch.setattr(live_engine, "Grabber", Grab)
    eng = live_engine.LiveEngine()
    eng.input = FakeInput(eng._may_send)
    taps, done = [], []
    eng.input.tap_key = lambda name, press_ms=30: taps.append((name, time.monotonic() - t0[0])) or True
    eng.input.tap_right = lambda press_ms=30: taps.append(("right click", time.monotonic() - t0[0])) or True
    eng.catch_finished.connect(lambda rec: done.append(rec))
    eng.configure(dict(PROFILE, rod={"name": rod}, reel=dict(PROFILE["reel"], timeout_s=20), skills=settings))
    eng.start()
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        app.processEvents()
        time.sleep(0.01)
    eng.stop()
    app.processEvents()
    assert eng.input.mouse_held is False
    return taps, done


def test_the_engine_plays_the_music_game(monkeypatch):
    due = chart(800, 0.3, start=2.0, end=4.0)
    cache = {}

    def picture(t):
        if t < 0.3 or t > 4.6:
            return cache.setdefault("empty", scene())
        i = int(t * 60)
        if i not in cache:
            cache[i] = lanes(*falling(due, i / 60, 800), fill=min(1.0, t / 4.4))
        return cache[i]
    for i in range(18, 277):                       # drawn before the clock runs
        picture(i / 60 + 0.001)
    taps, done = run_engine(monkeypatch, picture, "Flimsy Rod", 6.5, music_keys="ASKL")
    keys = [(t, "askl".index(k)) for k, t in taps if k in "askl"]
    assert len(keys) == len(due), (keys, due)
    for d, lane in due:
        assert min(abs(t + musicgame.LEAD_S - d) for t, q in keys if q == lane) <= 0.05
    assert done and done[0].ok


def reel_with_record(t):
    from tests.fakegame import styled_reel
    img = styled_reel(scene(), (235, 235, 235), bar_left=800, bar_w=300, fish_x=950)
    return dial(img, 360 * (t - 1.5), 200) if 1.5 <= t < 2.5 else img


@pytest.mark.parametrize("on", [True, False])
def test_the_engine_presses_on_the_record(monkeypatch, on):
    cache = {i: reel_with_record(i / 60) for i in range(200)}
    taps, _ = run_engine(monkeypatch, lambda t: cache[min(199, int(t * 60))], "Record Breaker", 3.0,
                         play=on, special_key="shift")
    shifts = [t for k, t in taps if k == "shift"]
    if not on:
        assert not shifts
        return
    assert len(shifts) == 1
    assert abs(360 * (shifts[0] + skills.PRESS_LEAD_S - 1.5) - 200) <= 20
