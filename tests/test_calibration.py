"""Per-rod reel calibration: learning a rod's reel look, reading with it, reference shots, clean up."""
import json
import os
import time

import numpy as np
import pytest

from fisch_macro.core import reellook, shots
from tests.reelbench import STYLES, simulate

STYLE = {s.name: s for s in STYLES}


def _frames(style, scene, reels=(0, 1, 2), n=50):
    frames, truth = [], []
    for seed in reels:
        for img, box, fish in simulate(style, scene, n, seed):
            f = reellook.label(img, (0, 0), 1.0)
            f.reel = seed
            frames.append(f)
            truth.append((box, fish))
    return frames, truth


def _accuracy(look, frames, truth):
    ok = 0
    for f, (box, fish) in zip(frames, truth):
        r = look.read(f.img, look.track_at(1.0), 1.0)
        if (r is not None and r.bar_found and abs(r.bar_left - box[0]) <= 8 and abs(r.bar_right - box[1]) <= 8
                and abs(r.fish_x - fish) <= 6):
            ok += 1
    return ok / len(frames)


@pytest.fixture(scope="module")
def yarn():
    """A cat-themed rod: pale track, pastel gradient bar with a paw, pink fish line with a cat head."""
    train, _ = _frames(STYLE["yarn"], "water")
    look = reellook.learn(train, 1.0, screen_h=1080)
    assert look is not None and look.ready
    return look


@pytest.mark.parametrize("name,scene,need", [("white_red", "cave", 0.9), ("rainbow", "water", 0.9),
                                             ("shrinking", "snow", 0.9),
                                             # gradient shades the scene shares: ends found by edge
                                             ("yarn", "lava", 0.75)])
def test_learned_look_reads_new_reels(name, scene, need):
    train, _ = _frames(STYLE[name], scene)
    look = reellook.learn(train, 1.0, screen_h=1080)
    assert look is not None and look.ready
    test, truth = _frames(STYLE[name], scene, reels=(9,))
    assert _accuracy(look, test, truth) >= need


def test_yarn_rod_learns_all_five_parts(yarn):
    # Gabriel's checklist: track, bar + border, fish colors, symbol on the bar, symbol with the fish.
    assert len(yarn.track) == 4 and yarn.track[2] - yarn.track[0] > 700
    assert yarn.widths and yarn.bar and yarn.fish
    assert yarn.bar_symbol is not None
    assert yarn.fish_symbol is not None
    test, truth = _frames(STYLE["yarn"], "water", reels=(9,))
    assert _accuracy(yarn, test, truth) >= 0.9
    assert "bar symbol" in yarn.summary() and "fish symbol" in yarn.summary()


def test_look_round_trips_and_rejects_garbage(yarn):
    back = reellook.ReelLook.from_json(json.loads(json.dumps(yarn.to_json())))
    assert back is not None and back.ready
    assert back.track == yarn.track and back.widths == pytest.approx(yarn.widths, abs=1e-4)
    assert np.array_equal(back.bar.bins, yarn.bar.bins)
    assert back.bar_symbol is not None and back.bar_symbol.patch.shape == yarn.bar_symbol.patch.shape
    sym = yarn.bar_symbol.to_json()
    for k, v in (("w", 999), ("px", [300] * len(sym["px"])), ("dx", float("nan")), ("px", "x")):
        assert reellook.Symbol.from_json({**sym, k: v}) is None
    for bad in (None, 5, "x", [], {"track": "no"}, {"track": [1, 2, 3, 4], "widths": [9]},
                {"version": reellook.VERSION, "track": [1, 2, 3, 4], "widths": [0.3]},
                {"version": reellook.VERSION, "track": [0, 0, 10, 10], "widths": [0.3]},
                {"version": reellook.VERSION, "track": [500, 900, 1300, 930], "widths": ["x"], "bar": 3}):
        look = reellook.ReelLook.from_json(bad)
        assert look is None or not look.ready


def test_a_bar_taken_together_with_the_dark_track_is_not_learned(yarn):
    """Gabriel's Requiem (Dec 24): calibration learned 75% of the track as a second size of a 42% bar, with the
    dark track's colors as bar colors, and the bar was steered around the wrong middle from then on."""
    assert reellook._width_modes([0.42] * 20 + [0.75] * 12, 0.42) == [0.42]
    assert reellook._width_modes([0.42] * 20 + [0.75] * 12) == [0.42, 0.75]          # the stats aren't known
    assert reellook._width_modes([0.75] * 20, 0.42) == [0.75]                        # wrong rod picked: as seen
    saved = json.loads(json.dumps(yarn.to_json()))
    assert reellook.ReelLook.from_json({**saved, "widths": [0.42, 0.55], "expected": 0.42}) is not None
    assert reellook.ReelLook.from_json({**saved, "widths": [0.42, 0.75], "expected": 0.0}) is not None
    assert reellook.ReelLook.from_json({**saved, "widths": [0.42, 0.75], "expected": 0.42}) is None


def test_centered_share():
    assert reellook.centered_share(50, 0, 100) == pytest.approx(1.0)
    assert reellook.centered_share(75, 0, 100) == pytest.approx(0.5)
    assert reellook.centered_share(0, 0, 100) == 0.0
    assert reellook.centered_share(150, 0, 100) == 0.0


# ----------------------------------------------------------------- reference shots
def test_reference_shots_save_load_and_relearn(tmp_path, yarn):
    frames, _ = _frames(STYLE["yarn"], "water", reels=(3,), n=30)
    labeled = [reellook.Frame(f.img, f.origin, yarn.track_at(1.0), *(lambda r: ((r.bar_left, r.bar_right), r.fish_x))(
        yarn.read(f.img, yarn.track_at(1.0), 1.0)), f.reel) for f in frames]
    folder = shots.rod_folder("Main", "Nico's Yarncaster|", tmp_path)
    assert folder.parent.parent == tmp_path and ".." not in folder.name
    n = shots.save_refs(folder, labeled, 1.0, "Main", "Nico's Yarncaster|")
    assert 4 <= n <= shots.MAX_REFS
    back, scale = shots.load_refs(folder)
    assert len(back) == n and scale == 1.0
    assert back[0].img.shape == labeled[0].img.shape

    # A tampered index can't point outside the folder or feed bad values.
    doc = json.loads((folder / shots.INDEX).read_text())
    doc["shots"][0]["file"] = "../secret.png"
    doc["shots"][1]["bar"] = "nope"
    (folder / shots.INDEX).write_text(json.dumps(doc))
    back, _ = shots.load_refs(folder)
    assert len(back) == n - 2
    (folder / shots.INDEX).write_text("{not json")
    assert shots.load_refs(folder) == ([], 1.0)


def test_clean_up_keeps_rod_reference_shots(tmp_path):
    now = time.time()
    for i in range(6):
        p = tmp_path / f"shot{i}.png"
        p.write_bytes(b"x" * 400_000)
        os.utime(p, (now - i * 86400, now - i * 86400))
    keep = tmp_path / shots.ROD_DIR / "Main-rod-aaaa1111"
    gone = tmp_path / shots.ROD_DIR / "Old-rod-bbbb2222"
    for d in (keep, gone):
        d.mkdir(parents=True)
        (d / "ref-1.png").write_bytes(b"y" * 1000)
        (d / shots.INDEX).write_text("{}")
    (tmp_path / "notes.txt").write_text("not a picture")
    u = shots.usage(tmp_path)
    assert (u.loose, u.rods, u.ref_files) == (6, 2, 2)

    # Older than 3 days goes, then oldest until it fits in 1 MB; only kept rods stay.
    n, freed = shots.clean_up(3, 1, {keep.name}, tmp_path, now)
    left = sorted(p.name for p in tmp_path.glob("*.png"))
    assert left == ["shot0.png", "shot1.png"]
    assert (keep / "ref-1.png").exists() and not gone.exists()
    assert (tmp_path / "notes.txt").exists()
    assert n == 4 + 2 and freed > 0
    assert shots.clean_up(0, 0, None, tmp_path, now) == (0, 0)
    assert shots.human_size(512) == "512 bytes" and shots.human_size(3 * 1024 * 1024) == "3.0 MB"


# ----------------------------------------------------------------- the learner
class FakeTuner:
    calibrating = True
    learning = True

    def __init__(self):
        self.saved = None

    def reel_look(self):
        return None

    def save_look(self, look):
        self.saved = look

    def save_bar_scan(self, colors, frac):
        self.scan = (colors, frac)

    def sample(self, what, value):
        self.samples = getattr(self, "samples", []) + [(what, value)]


def test_learner_records_reels_learns_and_keeps_refs(home):
    from fisch_macro import paths
    from fisch_macro.core.calibration import ReelLearner
    tuner = FakeTuner()
    changes = []
    learner = ReelLearner(tuner, on_change=changes.append)
    assert learner.wanted
    for seed in range(3):
        learner.start_reel()
        for img, _box, _fish in simulate(STYLE["white_red"], "water", 80, seed):
            # a picture of the whole game window, like the engine hands over
            learner.record(img, (0, 0), None, 1.0)
        learner.end_reel(1.0, 1080, "Main", "Steady Rod|", force=True, wait=True)
    assert tuner.saved is not None and tuner.saved.ready
    assert learner.look is tuner.saved and learner.reels_learned >= 1
    assert changes and changes[-1]["learning"] is False and changes[-1]["score"] > 0.8
    folder = shots.rod_folder("Main", "Steady Rod|")
    assert folder.is_relative_to(paths.debug_dir())
    refs, _ = shots.load_refs(folder)
    assert refs

    # A new learner with no look can learn again from the reference shots alone.
    again = ReelLearner(FakeTuner())
    assert again.learn_from_refs(folder, wait=True)
    assert again.look is not None and again.look.ready


def test_learner_adapts_mid_reel_and_fills_the_profile(home):
    """It learns while the first reel is still going, not only after it, and copies what it
    learned into the rod's profile (bar colors and size, fish line color)."""
    from fisch_macro.core.calibration import ReelLearner
    tuner = FakeTuner()
    learner = ReelLearner(tuner)
    learner.start_reel()
    started = 0
    for img, _box, _fish in simulate(STYLE["yarn"], "water", 150, 0):
        learner.record(img, (0, 0), None, 1.0)
        started += learner.learn_now(1.0, 1080, "Main", "Nico's Yarncaster|")
        learner.wait()
    assert started >= 2
    assert learner.look is not None and learner.look.ready          # before the reel ended
    assert tuner.scan[0] and 0.3 < tuner.scan[1] < 0.5
    assert tuner.samples[-1][0] == "detection.fish_line_color"
    # Not again until enough new frames came in.
    assert not learner.learn_now(1.0, 1080)


def test_short_reel_is_not_learned_from(home):
    from fisch_macro.core.calibration import ReelLearner
    tuner = FakeTuner()
    learner = ReelLearner(tuner)
    learner.start_reel()
    for img, _box, _fish in simulate(STYLE["white_red"], "water", 6, 0):
        learner.record(img, (0, 0), None, 1.0)
    assert not learner.end_reel(1.0, 1080, "Main", "x", force=True, wait=True)
    assert tuner.saved is None


# ----------------------------------------------------------------- capture and pages
def test_debug_shots_keep_only_the_roblox_window(monkeypatch):
    from fisch_macro.core import win32
    from fisch_macro.ui import snapshot
    monkeypatch.setattr(win32, "find_roblox", lambda: 1)
    monkeypatch.setattr(win32, "client_rect", lambda hwnd: (0, 0, 1920, 1080))
    # Two monitors side by side, picture starts at the left one.
    assert snapshot.game_area((0, 0), (1202, 3840, 3)) == (0, 0, 1920, 1080)
    # Roblox windowed on the right-hand monitor.
    monkeypatch.setattr(win32, "client_rect", lambda hwnd: (2000, 100, 1280, 720))
    assert snapshot.game_area((0, 0), (1202, 3840, 3)) == (2000, 100, 1280, 720)


def test_screenshots_page_counts_and_cleans(home, qapp):
    from fisch_macro import paths
    from fisch_macro.ui.context import AppContext
    from fisch_macro.ui.pages.screenshots import screenshots_page
    d = paths.debug_dir()
    d.mkdir(parents=True, exist_ok=True)
    old = time.time() - 30 * 86400
    for i in range(3):
        p = d / f"fail-{i}.png"
        p.write_bytes(b"z" * 2048)
        os.utime(p, (old, old))
    ctx = AppContext()
    page = screenshots_page(ctx)
    assert page.usage_cells["loose"].text().startswith("3 files")
    page.clean_button.click()
    assert "Deleted 3" in page.clean_result.text()
    assert page.usage_cells["loose"].text().startswith("0 files")


def test_calibration_dialog_shows_streak(home, qapp):
    from fisch_macro.ui.calibration import CalibrationDialog
    from fisch_macro.ui.context import AppContext
    ctx = AppContext()
    dlg = CalibrationDialog(ctx)
    assert dlg.goal == 10
    dlg._progress({"phase": "macro", "streak": 4, "best": 6, "goal": 10, "reels": 9})
    assert dlg.progress.value() == 4 and dlg.progress.maximum() == 10
    assert "4 in a row" in dlg.detail.text()
    from fisch_macro.ui.calibration import parts_text
    look = reellook.ReelLook(track=[572, 909, 1348, 940], widths=[0.4])
    text = parts_text(look)
    assert "✓ Track" in text and "○ Bar colors" in text and "(none seen)" in text
    dlg.close()


def test_each_cast_reports_what_is_new():
    """After every cast the window lists what it learned: colors, a gradient, symbols circled."""
    from fisch_macro.core.learnreport import LearnReport
    yarn_frames, _ = _frames(STYLE["yarn"], "water")
    look = reellook.learn(yarn_frames, 1.0, screen_h=1080)
    report = LearnReport()
    notes = report.notes(look, yarn_frames, 1.0)
    titles = " / ".join(n.title for n in notes)
    assert notes[0].title.startswith("Cast 1: ")
    assert "Reel bar colors learned" in titles and "Bar size learned" in titles
    symbols = [n for n in notes if "symbol" in n.title]
    assert len(symbols) == 2 and all(n.picture is not None for n in symbols)   # paw on the bar, cat head
    # The next cast with nothing new still gets a line.
    again = report.notes(look, yarn_frames, 1.0)
    assert len(again) == 1 and again[0].title.startswith("Cast 2: nothing new")
    # A gradient bar is named as one, with the colors along it.
    rainbow, _ = _frames(STYLE["rainbow"], "water")
    notes = LearnReport().notes(reellook.learn(rainbow, 1.0, screen_h=1080), rainbow, 1.0)
    grad = [n for n in notes if "gradient" in n.title]
    assert grad and len(grad[0].colors) == 5


def test_calibration_dialog_lists_each_cast(home, qapp):
    from fisch_macro.core.learnreport import LearnNote
    from fisch_macro.ui.calibration import CalibrationDialog
    from fisch_macro.ui.context import AppContext
    dlg = CalibrationDialog(AppContext())
    pic = np.zeros((60, 200, 3), np.uint8)
    dlg._progress({"notes": (1, [LearnNote("Cast 1: New symbol detected on the reel bar", "x", picture=pic),
                                 LearnNote("Reel bar colors learned", "#FFFFFF", ["#FFFFFF"])])})
    dlg._progress({"notes": (1, [LearnNote("duplicate")])})           # the same batch again: ignored
    assert dlg.notes.count() == 4                                    # placeholder, 2 notes, stretch
    assert "Cast 1" in dlg.notes.itemAt(1).widget().findChildren(type(dlg.title))[0].text()


def test_castbound_calibration_learns_bar_on_and_off_the_fish_and_the_sword():
    """Gabriel's Dec 18 calibration learned Castbound's track purple as the bar and no sword. With
    the reader fixed, the look keeps the bar's colors on and off the fish apart and the sword as
    the fish's symbol, and none of the bar colors is the track's."""
    from fisch_macro.core import learnreport, vision
    from tests import fakegame as fg
    frames = []
    for i in range(48):
        on = i % 2 == 0
        bar = 600 + (i * 37) % 450
        fish = bar + 100 if on else (bar + 330 if bar < 900 else bar - 120)
        img = fg.castbound_see_through_scene(glow_right=700 if i % 3 else 0)
        fg.castbound_see_through_reel(img, bar, fish, bar_w=225 if on else 175, on_fish=on)
        frames.append(reellook.label(img, (0, 0), 1.0, style="castbound"))
    assert sum(f.bar is not None for f in frames) >= 40
    look = reellook.learn(frames, 1.0)
    assert look is not None and look.bar_on and look.bar_off
    assert not any(vision.castbound_track_color(c) for c in look.bar.colors)
    assert look.fish_symbol is not None
    titles = " | ".join(n.title for n in learnreport.LearnReport().notes(look, frames, 1.0))
    assert "inside it" in titles and "outside it" in titles
    again = reellook.ReelLook.from_json(look.to_json())
    assert again.bar_on.colors == look.bar_on.colors and again.bar_off.colors == look.bar_off.colors
