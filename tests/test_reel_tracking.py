"""Keeping hold of the fish and bar through bad frames, and never taking the hotbar for the reel."""
import cv2
import numpy as np

import fakegame as fg
from fisch_macro.core import reellook, vision
from fisch_macro.core.reellook import ReelLook
from fisch_macro.core.reeltrack import COAST_S, ReelTracker
from fisch_macro.core.tuning import LearningStore, RodTuner

DT = 1 / 60


def feed(tr, frames, t0=0.0):
    """frames: (fish, left, right) per frame, None for unread parts. Returns the estimates."""
    out = []
    for i, f in enumerate(frames):
        out.append(tr.update(t0 + i * DT, *f))
    return out


def steady(n, fish=0.5, left=0.35, right=0.65):
    return [(fish, left, right)] * n


def test_a_one_off_jump_is_ignored():
    tr = ReelTracker()
    feed(tr, steady(20))
    est = feed(tr, [(0.95, 0.35, 0.65)], 20 * DT)[0]      # a stripe in the scene read as the fish
    assert abs(est.fish - 0.5) < 0.02 and not est.fish_seen
    assert tr.rejected_total == 1


def test_a_jump_that_lasts_is_believed():
    tr = ReelTracker()
    feed(tr, steady(20))
    est = feed(tr, [(0.9, 0.35, 0.65)] * 20, 20 * DT)
    assert abs(est[-1].fish - 0.9) < 0.03                 # it really is there now


def test_a_bar_read_in_part_is_rebuilt_from_the_edge_that_fits():
    tr = ReelTracker()
    feed(tr, steady(20))
    # The fish line or an arrow split the bar: only its right part was read.
    est = feed(tr, [(0.5, 0.55, 0.65)], 20 * DT)[0]
    assert est.fixed and abs(est.bar_left - 0.35) < 0.02 and abs(est.bar_right - 0.65) < 0.02


def test_a_bar_that_really_changes_size_is_followed():
    tr = ReelTracker()
    feed(tr, steady(20))
    est = feed(tr, [(0.5, 0.42, 0.58)] * 15, 20 * DT)    # shrinks around its center (fish outside)
    assert abs((est[-1].bar_right - est[-1].bar_left) - 0.16) < 0.02


def test_moving_things_are_followed_and_carried_through_missed_frames():
    tr = ReelTracker()
    frames = [(0.3 + 0.4 * i / 60, 0.2 + 0.4 * i / 60, 0.5 + 0.4 * i / 60) for i in range(30)]
    feed(tr, frames)
    # Five frames with nothing read: the guess keeps moving the same way.
    est = feed(tr, [(None, None, None)] * 5, 30 * DT)
    assert all(e is not None and e.coasting for e in est)
    assert 0.3 + 0.4 * 31 / 60 < est[-1].fish < 0.3 + 0.4 * 36 / 60 + 0.02
    assert est[-1].bar_center > est[0].bar_center - 1e-6


def test_coasting_stops_after_a_short_while():
    tr = ReelTracker()
    feed(tr, steady(10))
    n = int(COAST_S / DT) + 3
    est = feed(tr, [(None, None, None)] * n, 10 * DT)
    assert est[0] is not None and est[-1] is None


def test_only_the_fish_read_still_steers_on_the_bar_it_had():
    tr = ReelTracker()
    feed(tr, steady(10))
    est = feed(tr, [(0.52, None, None)], 10 * DT)[0]
    assert est.fish_seen and not est.bar_seen and abs(est.bar_center - 0.5) < 0.02


# ---------------------------------------------------------------- the reel's place
def test_a_reel_is_only_where_a_reel_sits():
    win = (1920, 1080)
    assert vision.reel_in_place(vision.Track(909, 940, 572, 1348), (0, 0), win)
    # The hotbar (the learned look that sent every cast to the reel timeout), the progress bar,
    # and a reel still sliding up from the bottom.
    assert not vision.reel_in_place(vision.Track(945, 979, 576, 1267), (0, 0), win)
    assert not vision.reel_in_place(vision.Track(1010, 1041, 740, 1180), (0, 0), win)
    assert not vision.reel_in_place(vision.Track(961, 993, 572, 1348), (0, 0), win)
    # Inside a strip cut out of the window, and at another size.
    assert vision.reel_in_place(vision.Track(220, 251, 572, 1348), (0, 689), win)
    assert vision.reel_in_place(vision.Track(606, 627, 381, 899), (0, 0), (1280, 720), 720 / 1080)
    # A region picked by hand is not the window: only the length is checked.
    assert vision.reel_in_place(vision.Track(100, 131, 10, 786), (0, 0), (900, 300), placed=False)
    assert not vision.reel_in_place(vision.Track(100, 131, 10, 436), (0, 0), (900, 300), placed=False)
    # Castbound's reel is shorter than the others (it was ignored as out of place).
    assert vision.reel_in_place(vision.Track(909, 940, 682, 1237), (0, 0), win)


def test_a_look_learned_on_the_hotbar_is_dropped():
    good = ReelLook(track=[572, 909, 1348, 940], widths=[0.5])
    good.bar.colors = ["#FFFFFF"]
    assert ReelLook.from_json(good.to_json()) is not None
    hotbar = dict(good.to_json(), track=[576, 945, 1267, 979], widths=[1.0])
    assert ReelLook.from_json(hotbar) is None
    whole = dict(good.to_json(), widths=[1.0])               # the track read as the bar
    assert ReelLook.from_json(whole) is None
    assert not reellook.box_in_place([576, 945, 1267, 979])


def test_a_bar_scan_of_the_whole_track_is_not_kept(tmp_path):
    t = RodTuner(LearningStore(tmp_path / "l.json"), "Main", {"rod": {"name": "Rapid Rod"}})
    t.save_bar_scan(["#574B42"], 1.0)
    assert t.bar_colors() == []
    t.save_bar_scan(["#F1F1F1"], 0.4)
    assert t.bar_colors() == ["#F1F1F1"]


# ---------------------------------------------------------------- reading the bar
def test_a_bar_taller_than_the_track_is_read_whole_over_a_busy_scene():
    """A green bar sticking out a little above and below the track, partly in front of grass of
    nearly its color: the overhang reader only sees the part over the plain ground."""
    rng = np.random.default_rng(3)
    img = (np.full((1080, 1920, 3), (222, 214, 226), np.int32) + rng.integers(-6, 6, (1080, 1920, 3)))
    img = img.clip(0, 255).astype(np.uint8)
    for x in range(1080, 1500, 90):
        cv2.line(img, (x, 860), (x + 70, 906), (150, 70, 120), 7)
    img[942:960, 560:1360] = (img[942:960, 560:1360] * 0.55).astype(np.uint8)     # the track's shadow
    roi = img[909:941, 571:1349].astype(np.float32)
    img[909:941, 571:1349] = (roi * 0.15 + 4).astype(np.uint8)                      # see-through track
    img[905:945, 905:1291] = (70, 96, 81)                                           # the bar
    img[888:905, 1114:1300] = (72, 98, 83)                                          # grass behind it
    cv2.rectangle(img, (686, 895), (694, 954), fg.FISH_LINE, -1)
    img[978:986, 747:1173] = (30, 30, 30)
    img[978:986, 747:1100] = (250, 250, 250)
    r = vision.find_reel(img, "#454958", 25)
    assert r is not None and r.bar_found and abs(r.fish_x - 690) <= 2
    assert abs(r.bar_left - 905) <= 4 and abs(r.bar_right - 1291) <= 4


def _grass_reel():
    img = fg.scene()
    fg.reel(img, 608, 1043, bar_w=430, bar_color=(47, 58, 81))
    return img


def test_mid_reel_the_track_is_read_where_it_was_when_the_search_misses_it(monkeypatch):
    """On a busy scene (grass) the track search found the reel on the whole screen but not in the
    strip around it that reeling watches, so every reel was 'lost' after one frame."""
    img = _grass_reel()
    first = vision.find_reel(img, "#454958", 25)
    top = first.track.top - 220
    strip = img[top:first.track.bottom + 140]
    known = vision.Track(first.track.top - top, first.track.bottom - top, first.track.left, first.track.right)
    monkeypatch.setattr(vision, "_track_candidates", lambda *a, **k: [])
    r = vision.find_reel(strip, "#454958", 25, 1.0, known)
    assert r is not None and r.bar_found and abs(r.fish_x - 1043) <= 2
    # Gone for real (only the scene there now): still seen as gone.
    assert vision.find_reel(fg.scene()[top:first.track.bottom + 140], "#454958", 25, 1.0, known) is None


def test_calibration_labels_frames_where_the_reel_was_seen(monkeypatch):
    img = _grass_reel()
    crop = img[799:1020, 502:1418].copy()
    known = vision.Track(110, 142, 69, 847)
    monkeypatch.setattr(vision, "_track_candidates", lambda *a, **k: [])
    assert reellook.label(crop, (502, 799), 1.0).track is None
    f = reellook.label(crop, (502, 799), 1.0, known=known)
    assert f.track is not None and f.bar is not None and abs(f.fish + 502 - 1043) <= 2


def _plank_over_pale_reel():
    """Nico's Yarncaster on a wooden floor: a pale track with a dark plank band right above it."""
    import hardscenes as hs
    scene = hs.SCENES["night"](0)
    noise = np.random.default_rng(3).integers(0, 12, (108, 1920, 3))
    scene[800:908] = (np.array([40, 50, 85]) + noise).astype(np.uint8)   # dark planks up to the track
    return hs.yarn_reel(scene, bar_left=700, fish_x=760, progress=0.2)


def test_the_reel_is_the_band_with_straight_edges_not_a_dark_plank():
    img = _plank_over_pale_reel()
    r = vision.find_reel(img, "#454958", 25)
    assert r is not None and 905 <= r.track.top <= 912, r
    assert abs(r.bar_left - 700) <= 8 and abs(r.bar_right - 1016) <= 8, r
    plank = vision.Track(868, 900, 571, 1349)
    assert vision.track_edges(img, plank) < vision.EDGE_POOR
    assert vision.track_edges(img, r.track) >= vision.EDGE_GOOD
    # Mid-reel, with the plank's place passed as the known track, the real one still wins.
    again = vision.find_reel(img, "#454958", 25, known=plank)
    assert again is not None and 905 <= again.track.top <= 912, again


def test_a_learned_look_reads_nothing_where_there_is_no_track():
    import hardscenes as hs
    img = _plank_over_pale_reel()
    r = vision.find_reel(img, "#454958", 25)
    look = ReelLook(track=[r.track.left, r.track.top, r.track.right, r.track.bottom], solid=False)
    empty = hs.SCENES["night"](0)
    assert vision.track_edges(empty, r.track) < vision.EDGE_POOR
    assert look.read(empty, look.track_at(1.0), 1.0) is None
