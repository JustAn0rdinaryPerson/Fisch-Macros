"""Detection, reel control and the input guard, tested on drawn pictures (no game, no real input)."""
from pathlib import Path

import cv2
import numpy as np
import pytest

import fakegame as fg
from fisch_macro.core import vision, win32
from fisch_macro.core.live_engine import reel_outcome
from fisch_macro.core.reel import Pwm, ReelController

SHAKE, FISH, TOL = "#3E445A", "#454958", 25


def test_hex_to_bgr():
    assert vision.hex_to_bgr("#454958") == (0x58, 0x49, 0x45)


def test_finds_shake_buttons_anywhere():
    img = fg.shake_button(fg.shake_button(fg.scene(), 1480, 460), 200, 900)
    found = sorted(b.center for b in vision.find_shake_buttons(img, SHAKE, TOL))
    assert len(found) == 2
    assert abs(found[0][0] - 200) <= 3 and abs(found[0][1] - 900) <= 3
    assert abs(found[1][0] - 1480) <= 3 and abs(found[1][1] - 460) <= 3


def test_shake_ignores_small_or_plain_dark_shapes():
    img = fg.scene()
    cv2.circle(img, (300, 300), 30, fg.SHAKE_FILL, -1)                  # too small (HUD icon size)
    cv2.circle(img, (700, 300), 62, fg.SHAKE_FILL, -1)                  # no white ring or text
    cv2.ellipse(img, (1200, 600), (70, 90), 0, 0, 360, fg.SHAKE_FILL, -1)   # too tall (the penguin pet)
    assert vision.find_shake_buttons(img, SHAKE, TOL) == []


def test_no_shake_buttons_on_empty_scene():
    assert vision.find_shake_buttons(fg.scene(), SHAKE, TOL) == []


def test_reel_fish_inside_white_bar():
    r = vision.find_reel(fg.reel(fg.scene(), 851, 960), FISH, TOL)
    assert r and r.bar_found
    assert (r.track.left, r.track.right) == (571, 1349)
    assert abs(r.fish_x - 960) <= 1
    assert abs(r.bar_left - 851) <= 2 and abs(r.bar_right - 1069) <= 2
    assert r.fish_inside
    assert abs(r.progress - 0.3) < 0.03


def test_reel_tinted_bar_and_fish_outside():
    r = vision.find_reel(fg.reel(fg.scene(), 700, 1200, bar_color=fg.BROWN), FISH, TOL)
    assert r and r.bar_found and not r.fish_inside
    assert r.error() > 300


def test_reel_bar_at_the_end_needs_the_known_track():
    first = vision.find_reel(fg.reel(fg.scene(), 851, 960), FISH, TOL)
    img = fg.reel(fg.scene(), 571, 700, bar_w=389)       # bar covers the left end of the track
    r = vision.find_reel(img, FISH, TOL, known=first.track)
    assert r and r.bar_found and abs(r.bar_left - 571) <= 2


def test_no_reel_without_the_fish_line():
    img = fg.scene()
    cv2.rectangle(img, (571, 909), (1348, 940), fg.TRACK, -1)      # a dark strip alone is not the reel
    assert vision.find_reel(img, FISH, TOL) is None
    assert vision.find_reel(fg.scene(), FISH, TOL) is None


def test_reel_scales_with_resolution():
    big = cv2.resize(fg.reel(fg.scene(), 851, 900), None, fx=4 / 3, fy=4 / 3, interpolation=cv2.INTER_NEAREST)
    r = vision.find_reel(big, FISH, TOL, scale=4 / 3)
    assert r and r.fish_inside


def test_full_progress_bar_reads_as_full():
    r = vision.find_reel(fg.reel(fg.scene(), 851, 960, progress=1.0), FISH, TOL)
    assert r.progress is None or r.progress > 0.95


def test_reel_outcome_from_progress():
    assert reel_outcome([(9.0, 0.7), (9.5, 0.9), (10.0, 1.0)], 10.0) == (True, 1.0)
    assert reel_outcome([(9.0, 0.3), (9.5, 0.2), (10.0, 0.1)], 10.0)[0] is False
    assert reel_outcome([(1.0, 0.95), (9.5, 0.2)], 10.0)[0] is False      # an old high reading does not count


def test_annotate_keeps_size():
    img = fg.reel(fg.scene(), 851, 960)
    out = vision.annotate(img, [vision.Box(1, 1, 50, 50)], vision.find_reel(img, FISH, TOL))
    assert out.shape == img.shape


def test_read_image_file_refuses_non_images(tmp_path):
    bad = tmp_path / "x.png"
    bad.write_bytes(b"not a picture")
    try:
        vision.read_image_file(str(bad))
    except ValueError:
        pass
    else:
        raise AssertionError("expected a ValueError")
    good = tmp_path / "ok.png"
    good.write_bytes(cv2.imencode(".png", np.zeros((10, 20, 3), np.uint8))[1].tobytes())
    assert vision.read_image_file(str(good)).shape == (10, 20, 3)


def test_controllers_push_toward_the_fish():
    for kind in ("simple", "proportional", "pd"):
        c = ReelController(kind, 0.5, 0.2, 8)
        assert c.update(200, 200, 1 / 60, 400) > 0.5      # fish right: hold more
        c.reset()
        assert c.update(-200, 200, 1 / 60, 400) < 0.5     # fish left: hold less
        c.reset()
        assert c.update(3, 200, 1 / 60, 400) == 0.5       # inside the dead zone: hover


def test_pwm_duty():
    p = Pwm()
    held = sum(p.step(0.3) for _ in range(100))
    assert 28 <= held <= 32
    assert p.step(1.0) and not p.step(0.0)


def test_input_sends_nothing_when_guard_fails():
    inp = win32.Input(lambda: False)
    assert inp.mouse_down() is False
    assert not inp.mouse_held
    assert inp.click_at(10, 10) is False
    assert inp.tap_key("enter") is False


def test_no_roblox_window_off_windows():
    if not win32.IS_WINDOWS:
        assert win32.foreground_roblox() is None
        assert win32.client_rect(None) is None


def test_reel_over_a_dark_scene_with_a_wide_bar():
    img = fg.dark_reel(fg.dark_scene(), bar_left=571, fish_x=1096)
    r = vision.find_reel(img, "#454958", 25)
    assert r is not None
    assert (r.track.left, r.track.right) == (571, 1349)
    assert abs(r.fish_x - 1096) <= 2


def test_shake_button_over_a_dark_scene():
    img = fg.dark_shake_button(fg.dark_scene(), 645, 206)
    found = vision.find_shake_buttons(img, "#3E445A", 25)
    assert len(found) == 1 and abs(found[0].center[0] - 645) <= 4


def test_no_reel_or_shake_in_a_plain_dark_scene():
    img = fg.dark_scene()
    assert vision.find_reel(img, "#454958", 25) is None
    assert vision.find_shake_buttons(img, "#3E445A", 25) == []
    assert vision.find_power_bar(img) is None


def test_power_bar_filling_is_not_perfect_yet():
    bar = vision.find_power_bar(fg.power_bar(fg.dark_scene(), 0.6))
    assert bar is not None and not bar.perfect
    assert 0.5 <= bar.fill <= 0.7


def test_power_bar_at_the_green_zone_is_perfect():
    assert vision.find_power_bar(fg.power_bar(fg.dark_scene(), 0.96)).perfect
    assert vision.find_power_bar(fg.power_bar(fg.scene(), 1.0, full_green=True)).perfect


def test_green_meter_left_of_the_character_is_not_the_power_bar():
    # Hades' Soul Scythe's passive meter: a full green outlined bar left of the middle.
    img = fg.power_bar(fg.scene(), 1.0, x=795, top=478, length=244, full_green=True)
    assert vision.find_power_bar(img) is None
    bar = vision.find_power_bar(fg.power_bar(img, 0.4))
    assert bar is not None and bar.x > 1000 and not bar.perfect


def _scenes():
    bright = np.full((1080, 1920, 3), 235, np.uint8)
    return {"water": fg.scene(), "cave": fg.dark_scene(), "snow": bright}


@pytest.mark.parametrize("style", ["two_tone", "dark_purple", "gradient", "stripes", "glass",
                                   (241, 241, 241), (55, 63, 94), (50, 50, 200), (160, 60, 140)])
def test_bar_found_whatever_its_color_or_style(style):
    for name, scene in _scenes().items():
        r = vision.find_reel(fg.styled_reel(scene, style), FISH, TOL)
        assert r is not None and r.bar_found, (style, name)
        assert abs(r.bar_left - 700) <= 8 and abs(r.bar_right - 960) <= 8, (style, name, r)


def test_bar_shadow_on_the_track_is_not_the_bar():
    img = fg.styled_reel(fg.scene(), (241, 241, 241), bar_left=760, bar_w=300)
    img[915:937, 720:760] = (img[915:937, 720:760] * 0.6).astype(np.uint8)    # soft shadow left of it
    r = vision.find_reel(img, FISH, TOL)
    assert abs(r.bar_left - 760) <= 8


def _night_scene():
    rng = np.random.default_rng(3)
    img = np.full((1080, 1920, 3), (34, 28, 30), np.uint8)
    return cv2.add(img, rng.integers(0, 12, img.shape, dtype=np.uint8))


@pytest.mark.parametrize("bar_left,fish_x", [(704, 958), (580, 640), (830, 1290)])
def test_solid_framed_reel_is_found(bar_left, fish_x):
    # Astraeus Serenade: the track is solid, not see-through, so it is not darker than a dark scene.
    img = fg.framed_reel(_night_scene(), bar_left, fish_x, progress=0.15)
    r = vision.find_reel(img, "#454958", 25)
    assert r is not None
    assert abs(r.track.left - 570) <= 3 and abs(r.track.right - 1350) <= 3
    assert abs(r.fish_x - fish_x) <= 2
    assert r.bar_found and abs(r.bar_left - bar_left) <= 6 and abs(r.bar_right - (bar_left + 510)) <= 6
    assert r.progress is not None and abs(r.progress - 0.15) <= 0.03


def test_solid_framed_reel_progress_grows():
    for p in (0.0, 0.5, 0.9):
        r = vision.find_reel(fg.framed_reel(_night_scene(), 704, 958, progress=p), "#454958", 25)
        assert r is not None and abs(r.progress - p) <= 0.03, (p, r.progress)


@pytest.mark.parametrize("p", [0.97, 1.0])
def test_full_framed_progress_reads_as_full_not_empty(p):
    # Gabriel's 2026-12-18 log: the Serenade's full bar (frame lines and fill as one light block)
    # read as 0% over a dark scene, so the macro never saw a catch finish and kept pressing.
    r = vision.find_reel(fg.framed_reel(_night_scene(), 704, 958, progress=p), "#454958", 25)
    assert r is not None and r.progress is None, r.progress


def test_full_framed_progress_with_a_shaded_fill_reads_as_full():
    img = fg.framed_reel(_night_scene(), 704, 958, progress=1.0)
    y0, y1 = 909 + 32 + 30, 909 + 32 + 38                 # inside the frame, as drawn by fakegame
    for i, x in enumerate(range(746, 1173)):             # gold to purple, like the real fill
        k = i / 426
        img[y0:y1, x] = (int(98 + 155 * k), int(195 - 103 * k), int(215 - 56 * k))
    r = vision.find_reel(img, "#454958", 25)
    assert r is not None and r.progress is None, r.progress


def test_solid_framed_reel_keeps_being_found_once_known():
    img = fg.framed_reel(_night_scene(), 704, 958)
    first = vision.find_reel(img, "#454958", 25)
    again = vision.find_reel(fg.framed_reel(_night_scene(), 720, 990, top=905), "#454958", 25, known=first.track)
    assert again is not None and abs(again.fish_x - 990) <= 2


def test_no_reel_in_a_plain_night_scene():
    assert vision.find_reel(_night_scene(), "#454958", 25) is None


@pytest.mark.parametrize("bar_left,fish_x", [(850, 860), (580, 1300), (704, 900)])
def test_solid_reel_follows_the_fish_not_the_bars_sparkle(bar_left, fish_x):
    # The Serenade's bar has a bright glint at its center that sticks out like a fish line does.
    r = vision.find_reel(fg.framed_reel(_night_scene(), bar_left, fish_x), "#454958", 25)
    assert r is not None and abs(r.fish_x - fish_x) <= 2, r


def test_framed_track_wins_over_a_dark_patch_under_its_glow():
    img = _night_scene()
    img[945:1000, 520:1400] = (14, 12, 12)            # darker floor under the reel's glow
    img[880:945, 520:1400] = (60, 55, 62)
    r = vision.find_reel(fg.framed_reel(img, 704, 900), "#454958", 25)
    assert r is not None and r.track.solid and abs(r.track.top - 909) <= 3


def test_bellona_waraxe_two_reels_and_outlined_progress():
    for scn in (fg.scene, fg.dark_scene):
        for fill in (0.0, 0.3, 0.75):
            img = scn()
            fg.waraxe_reels(img, (100, 700), (300, 150), (fill, fill))
            left, right = vision.find_dual_reels(img, "#454958", 25)
            assert left and right
            assert abs(left.track.left - 142) <= 3 and abs(left.track.right - 920) <= 3
            assert abs(right.track.left - 1000) <= 3 and abs(right.track.right - 1778) <= 3
            assert abs(left.bar_left - 242) <= 3 and abs(left.fish_x - 842) <= 3
            assert abs(right.bar_left - 1300) <= 3 and abs(right.fish_x - 1150) <= 3
            assert abs(left.progress - fill) <= 0.02 and abs(right.progress - fill) <= 0.02
    img = fg.scene()
    fg.waraxe_reels(img, progress=(1.0, 1.0))
    assert vision.find_dual_reels(img, "#454958", 25)[0].progress is None   # full turns solid


def test_waraxe_reels_ignore_look_alikes():
    # Live (Dec 18): the right reel, still sliding in sideways, was read 845 px long with its end
    # marker taken for the fish; and a note box was read as a reel and played until stopped.
    img = fg.dark_scene()
    fg.waraxe_reels(img, (100, 700), (300, 150), (0.05, 0.05), sides=(True, False))
    fg.waraxe_reels(img[:, 52:], (100, 700), (300, 150), (0.05, 0.05), sides=(False, True))   # 52 px short
    left, right = vision.find_dual_reels(img, "#454958", 25)
    assert left and abs(left.track.left - 142) <= 3 and right is None
    img = fg.dark_scene()
    cv2.rectangle(img, (288, 927), (512, 951), (40, 30, 20), -1)
    cv2.rectangle(img, (288, 927), (512, 951), (220, 200, 90), 2)
    cv2.putText(img, "+20% Lure", (296, 945), cv2.FONT_HERSHEY_SIMPLEX, 0.5, (240, 240, 240), 1)
    assert vision.find_dual_reels(img, "#454958", 25) == (None, None)


def test_waraxe_reels_found_in_the_reel_strip_from_where_they_were():
    # The reel strip is cut around where the reels first showed (low down, sliding up). Once in
    # place they sit high up in it, too high to be taken for a reel from scratch: they are found
    # from where they were a moment ago (the right one from the left one's spot, mirrored).
    img = fg.scene()
    fg.waraxe_reels(img, (100, 700), (300, 150), (0.4, 0.4))
    strip = img[795:1080]
    assert vision.find_dual_reels(strip, "#454958", 25, rows=(795, 1080)) == (None, None)
    k = vision.Track(935 - 795, 966 - 795, 142, 920, False)
    left, right = vision.find_dual_reels(strip, "#454958", 25, 1.0, (k, vision.mirror_track(k, 1920)),
                                         rows=(795, 1080))
    assert left and right and abs(left.track.top - 113) <= 3 and abs(right.track.left - 1000) <= 3
    assert abs(left.progress - 0.4) <= 0.02 and abs(right.fish_x - 1150) <= 3


def test_castbound_reel_ignores_decorations():
    for failing, bar, width, fish in ((False, 700, 405, 950), (True, 624, 180, 1180)):
        for fill in (0.0, 0.14, 0.6, 1.0):
            img = fg.castbound_scene()
            fg.castbound_reel(img, bar, fish, bar_w=width, failing=failing, progress=fill)
            r = vision.find_reel(img, "#454958", 25, style="castbound")
            assert r and (r.track.left, r.track.right) == (572, 1348)
            assert abs(r.fish_x - fish) <= 2
            assert abs(r.bar_left - bar) <= 6 and abs(r.bar_right - (bar + width)) <= 6
            assert abs(r.progress - fill) <= 0.02
            assert r.fish_inside == (not failing)
    img = fg.scene()
    fg.reel(img, 851, 960)
    assert vision.find_reel(img, "#454958", 25, style="castbound") is None   # no sword: not Castbound


def test_castbound_track_ignores_a_dark_band_below_and_bars_at_the_ends():
    # Live, the usual track finder locked onto a dark band under the reel (the hotbar).
    for bar, fish in ((572, 700), (943, 1200), (700, 950)):
        img = fg.castbound_scene()
        img[1010:1038, 730:1190] = (20, 18, 22)
        fg.castbound_reel(img, bar, fish, progress=0.3)
        r = vision.find_reel(img, "#454958", 25, style="castbound")
        assert r and (r.track.top, r.track.bottom) == (909, 940)
        assert abs(r.track.left - 572) <= 2 and abs(r.track.right - 1348) <= 2
        assert abs(r.bar_left - bar) <= 6 and abs(r.fish_x - fish) <= 2


def _wood_scene():
    rng = np.random.default_rng(5)
    img = np.full((1080, 1920, 3), (70, 85, 105), np.uint8)       # a lit wooden dock
    return cv2.add(img, rng.integers(0, 30, img.shape, dtype=np.uint8))


def test_solid_reel_over_a_bright_dock_is_read_whole_with_the_rods_style():
    # Over a bright scene the frame line does not stand out and the track passes for a see-through
    # one; the Serenade's style reads it as solid, so the bar comes out right.
    img = fg.framed_reel(_wood_scene(), 704, 950)
    r = vision.find_reel(img, "#454958", 25, style="solid")
    assert r is not None and r.track.solid
    assert abs(r.fish_x - 950) <= 2
    assert abs(r.bar_left - 704) <= 6 and abs(r.bar_right - 1214) <= 12


def test_a_hand_drawn_reel_area_shorter_than_the_track_grows_to_the_whole_track():
    img = fg.framed_reel(_night_scene(), 704, 1290)                 # the fish far to the right
    narrow = vision.Track(905, 946, 618, 1124)                      # a Reel bar area drawn too short
    r = vision.find_reel(img, "#454958", 25, known=narrow, style="solid")
    assert r is not None
    assert abs(r.track.left - 570) <= 4 and abs(r.track.right - 1350) <= 4
    assert abs(r.fish_x - 1290) <= 2


def test_castbound_see_through_track_over_bright_scenery():
    """Dec 18: Castbound's track went bluer over blue water and olive over a yellow glow, so the old
    reader lost it and calibration learned the track's purple as the bar. The bar is cut to its
    frame lines, and an olive stretch of track beside it is not part of it."""
    for glow in (0, 700, 900):
        for bar, fish, on in ((572, 1150, False), (590, 700, True), (880, 1200, False), (1100, 1180, True)):
            img = fg.castbound_see_through_scene(glow_right=glow)
            fg.castbound_see_through_reel(img, bar, fish, bar_w=225 if on else 175, on_fish=on)
            r = vision.find_reel(img, "#454958", 25, style="castbound")
            assert r is not None, (glow, bar)
            assert (r.track.left, r.track.right) == (572, 1348) and abs(r.track.top - 909) <= 2
            assert abs(r.fish_x - fish) <= 6, (glow, bar, r.fish_x)
            w = 225 if on else 175
            assert abs(r.bar_left - bar) <= 6 and abs(r.bar_right - (bar + w)) <= 6, (glow, bar, r.bar_left, r.bar_right)


def test_castbound_track_color_spots_a_look_learned_on_the_track():
    assert vision.castbound_track_color("#56456B") and vision.castbound_track_color("#5E4363")
    assert not vision.castbound_track_color("#323430") and not vision.castbound_track_color("#FFFFFF")


def test_fish_line_found_with_a_list_of_colors():
    """A profile left with another rod's fish color (purple) found no fish on the Exalted One's dark
    track once the bar slid off it; the rod's own learned color comes next in the list."""
    import cv2
    import numpy as np
    from fisch_macro.core import vision
    img = np.full((1080, 1920, 3), (14, 17, 6), np.uint8)
    cv2.rectangle(img, (572, 909), (1347, 940), (4, 5, 2), -1)
    cv2.rectangle(img, (1136, 895), (1144, 954), (91, 75, 67), -1)      # #434B5B
    track = vision.Track(909, 941, 572, 1348)
    assert vision.find_fish(img, track, "#7147A7", 25) is None
    assert abs(vision.find_fish(img, track, ["#7147A7", "#434B5B"], 25) - 1140) <= 2


# Real reels from Gabriel's Fischmas session (Toxinburst Rod, Dec 19), cut to the reel strip. Each
# read as ~0% (or 14%) before, so the reel was called over and the fish "escaped" mid-reel.
FISCHMAS_REELS = {
    "boss_purple_fill_snow": 0.60,      # boss fish: purple fill, red bar under it, snow around
    "boss_pink_fill_red_glow": 0.52,    # boss fish: pink-to-purple fill, the red bar lights the empty part
    "sparkle_on_fill": 0.71,            # a purple sparkle on the left end of a white fill
    "see_through_over_snow": 0.06,      # the empty part is see-through (~80 over snow), not near black
    "sprite_over_fill": 0.13,           # a dark fish sprite drawn over the start of the fill
}


@pytest.mark.parametrize("name", sorted(FISCHMAS_REELS))
def test_fischmas_progress_bars_read_right(name):
    img = cv2.imread(str(Path(__file__).parent / "fixtures" / "fischmas_reels" / f"{name}.png"))
    track = vision.Track(10, 41, 12, 788, False)
    got = vision.find_progress(img, track, 1.0)
    assert got is not None and abs(got - FISCHMAS_REELS[name]) <= 0.04, (name, got)


def test_requiem_progress_bar_is_read():
    # The wiki's picture of its reel: a dim green fill, darkest at the top, with a sharp right end.
    column = [(6, 5, 5), (26, 32, 13), (47, 58, 22), (70, 87, 31), (96, 120, 41), (114, 142, 48),
              (126, 157, 53), (136, 170, 57)]
    for scene in (fg.scene(), fg.dark_scene()):
        for share in (0.2, 0.55, 0.9, 1.0):
            img = fg.reel(scene.copy(), 793, 960, bar_w=334, bar_color=(130, 160, 55), progress=0)
            cv2.rectangle(img, (750, 976), (1170, 985), (95, 117, 41), -1)          # outline
            cv2.rectangle(img, (751, 977), (1169, 984), (6, 5, 5), -1)              # unfilled
            for i, c in enumerate(column):
                img[977 + i, 750:750 + int(420 * share)] = c
            r = vision.find_reel(img, "#454958", 25, style="requiem")
            assert r is not None and r.bar_found and abs(r.progress - share) <= 0.02, (share, r)
            # The passive's orange slash on its way along the fill: read as 0% at first (Dec 24).
            for x in (749, 752, 790):
                hit = img.copy()
                for i in range(8):
                    cv2.line(hit, (x + 12 - i, 977 + i), (x + 20 - i, 977 + i), (55, 92, 212), 1)
                r = vision.find_reel(hit, "#454958", 25, style="requiem")
                assert abs(r.progress - share) <= 0.02, (share, x, r)
