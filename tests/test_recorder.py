"""Recordings of casts and reels: what is flagged, what is kept, and what goes in a report."""
import itertools
import json
import os
import time
import zipfile
from pathlib import Path

import cv2
import numpy as np
import pytest

from fisch_macro.core import clips, recorder, replay, report, shots, vision

TRACK = vision.Track(150, 180, 100, 876, False)
W = 330                                             # the bar, in pixels


@pytest.fixture
def home(tmp_path, monkeypatch):
    monkeypatch.setenv("FISCH_MACRO_HOME", str(tmp_path))
    return tmp_path


def scene(fish: float, bar: float):
    """A reel strip with the bar's left edge and the fish at these x positions."""
    img = np.full((300, 980, 3), 120, np.uint8)
    img[150:180, 100:877] = 25
    x = int(bar)
    img[146:184, x:x + W] = (150, 190, 60)
    img[140:190, int(fish) - 3:int(fish) + 4] = 60
    img[205:211, 280:700] = 20
    return img


def reading(fish, left, right, progress=0.5):
    return vision.ReelReading(TRACK, fish, int(left), int(right), progress)


def info(**kw):
    return lambda: {"rod": "Requiem Rod", "bar_share": 0.425, **kw}


class Clock:
    def __init__(self):
        self.t = 5000.0

    def __call__(self):
        return self.t


@pytest.fixture
def rec(home, monkeypatch):
    clock = Clock()

    class Time:                                     # only the recorder's own clock is made up
        monotonic = clock
        time = staticmethod(time.time)
    monkeypatch.setattr(recorder, "time", Time)
    r = recorder.Recorder()
    r.on = True
    r.clock = clock
    return r


def play(rec, frames, held=lambda i: i % 8 < 4, step=0.05, beat=None, ok=True, reason="", extra=None, **facts):
    """frames: (fish, true bar left, (read left, read right) or None for nothing read, progress)."""
    for i, (fish, bar, read, progress) in enumerate(frames):
        rec.clock.t += step
        rec.grabbed()
        rec.note(aim=0.5, reversed=False, beat=beat, done=False)
        r = None if read is None else reading(fish, *read, progress)
        rec.reel_frame(scene(fish, bar), [r], [held(i)], [r], 0.0, extra or info())
        while rec._writer is not None and rec._writer._waiting > 4:
            time.sleep(0.001)
    rec.end_reel(ok, reason, **facts)


def steady(n=60, off=0):
    out = []
    for i in range(n):
        bar = 300 + 60 * np.sin(i / 9)
        out.append((bar + W / 2 + off, bar, (bar, bar + W), 0.2 + 0.01 * i))
    return out


def saved():
    assert recorder.writer().join()
    f = clips.folder()
    return sorted(p for p in f.iterdir() if p.is_dir()) if f.is_dir() else []


def problems(folder: Path) -> dict:
    doc = json.loads((folder / "frames.json").read_text(encoding="utf-8"))
    return {p["name"]: p["text"] for p in doc["problems"]}


def test_a_reel_that_went_fine_is_only_counted(rec):
    rec.cast_made()
    play(rec, steady())
    rec.stop()
    assert saved() == []
    assert clips.load()["rods"]["Requiem Rod"] == {"cast": 0, "reel": 1, "problems": {}}


def test_a_bar_read_in_the_wrong_place_is_found_afterwards(rec):
    frames = steady()
    for i in range(20, 30):                         # as in Gabriel's log: read much too wide to the right
        fish, bar, (left, right), p = frames[i]
        frames[i] = (fish, bar, (left, right + 200), p)
    rec.cast_made()
    play(rec, frames)
    rec.stop()
    [folder] = saved()
    assert folder.name.endswith("reel-bar-misread")
    assert "10 of 60 frames" in problems(folder)["bar misread"]
    assert cv2.imread(str(folder / "overview.jpg")) is not None
    video = cv2.VideoCapture(str(folder / "clip.avi"))
    n = 0
    while video.read()[0]:
        n += 1
    assert n == 60                                  # every frame, playable


def test_a_fish_outside_the_bar_and_a_push_the_wrong_way(rec):
    frames = steady(20) + [(700.0, 200.0, (200, 200 + W), 0.4)] * 15 + steady(20)
    rec.cast_made()
    play(rec, frames, held=lambda i: not 20 <= i < 35)   # the fish is to the right: letting go is wrong
    rec.stop()
    [folder] = saved()
    found = problems(folder)
    assert "fish outside the bar" in found and "wrong way" in found


def test_slow_rhythm_clicks(rec):
    rec.cast_made()
    play(rec, steady(100), held=lambda i: i % 24 < 12, beat=0.28)     # a change every 0.6 s
    rec.stop()
    [folder] = saved()
    found = problems(folder)
    assert "every 0.60 s on average, meant to be 0.28 s" in found["clicks too slow"]
    assert "clicks off the fish" not in found       # the fish was in the bar for every one


def test_a_reel_clicked_in_rhythm_on_the_fish_is_fine(rec):
    rec.cast_made()                                 # Gabriel's Dec 24 test: 27 good Requiem reels were all flagged
    play(rec, steady(100), held=lambda i: i % 12 < 6, beat=0.28)
    rec.stop()
    assert saved() == []


def test_rhythm_clicks_off_the_fish_do_not_set_off_the_passive(rec):
    frames = steady(30) + [(700.0, 200.0, (200, 200 + W), 0.4)] * 70
    rec.cast_made()
    play(rec, frames, held=lambda i: i % 12 < 6, beat=0.28)
    rec.stop()
    [folder] = saved()
    assert "with the fish in the bar" in problems(folder)["clicks off the fish"]


def test_a_reel_without_a_cast_marks_the_clicks_that_cast(rec):
    rec.cast_made()
    full = [(f, b, r, 0.99) for f, b, r, _p in steady(20)]
    play(rec, steady(30) + full)
    play(rec, steady())                             # a new fish is on, and the macro never cast
    rec.cast_made()
    play(rec, steady())                             # this one it did cast for
    rec.stop()
    [folder] = saved()
    assert folder.name.endswith("instant-cast-after-a-catch")
    assert "more after this reel was full" in problems(folder)["instant cast after a catch"]


def test_after_a_pause_you_may_cast_yourself(rec):
    rec.cast_made()
    play(rec, steady())
    rec.stop()
    play(rec, steady())
    rec.stop()
    assert saved() == []


def cast(rec, fills, after, perfect, trigger="green"):
    rec.cast_made()
    rec.begin_cast(info())
    img = np.full((600, 900, 3), 90, np.uint8)
    for f in fills:
        rec.clock.t += 0.02
        rec.cast_frame(img, (0, 0), vision.PowerBar(400, 200, 400, f, False))
    rec.let_go(trigger)
    for f in after:
        rec.clock.t += 0.02
        rec.cast_frame(img, (0, 0), vision.PowerBar(400, 200, 400, f, False), after=True)
    rec.end_cast(perfect, True)


def test_a_missed_perfect_cast_says_where_the_fill_was(rec):
    cast(rec, [0.2, 0.5, 0.8, 0.96], [0.9, 0.88], False)
    cast(rec, [0.2, 0.5, 0.8, 0.96], [1.0, 1.0], True)
    [folder] = saved()
    text = problems(folder)["not perfect"]
    assert "the fill read 96%" in text and "stopped at 88%" in text
    assert clips.load()["rods"]["Requiem Rod"]["cast"] == 2


def test_text_over_the_bar_does_not_change_where_the_fill_stopped(rec):
    cast(rec, [0.2, 0.5, 0.8, 0.96], [0.97, 0.24, 0.09, 0.19, 0.22], False)     # a catch message, Dec 24
    [folder] = saved()
    assert "stopped at 97%" in problems(folder)["not perfect"]
    assert clips.load()["clips"][0]["clear"] < 0.6              # so it isn't kept as the clearest miss


def test_after_letting_go_the_picture_stays_on_the_bar(rec):
    rec.cast_made()
    rec.begin_cast(info())
    img = np.full((600, 900, 3), 90, np.uint8)
    for x, after in ((400, False),) * 4 + ((150, True), (400, True)):       # 150: a green rod read as a bar
        rec.clock.t += 0.02
        rec.cast_frame(img, (0, 0), vision.PowerBar(x, 200, 400, 0.9, False), after=after)
        if not after:
            rec.let_go("timing")
    assert rec.take.info["bar_at"] == [400, 200, 400]
    rec.end_cast(False, True)
    assert len(saved()) == 1


def test_clips_with_a_retired_label_are_cleaned_up(rec):
    f = clips.folder() / "20261224-130318-reel-passive-rarely-set-off"
    f.mkdir(parents=True)
    (f / "clip.avi").write_bytes(b"x")
    clips.add(f.name, "Requiem", "passive rarely set off", "", 0.5)
    clips.clean(0, None)
    assert not f.exists() and clips.load()["clips"] == []


def test_nothing_is_recorded_when_switched_off(rec):
    rec.on = False
    cast(rec, [0.2, 0.5], [0.9], False)
    play(rec, steady())
    rec.stop()
    assert rec._writer is None and not clips.folder().exists()


def test_a_busy_helper_skips_frames_instead_of_waiting(rec, monkeypatch):
    monkeypatch.setattr(recorder, "_pack", lambda *a: time.sleep(0.05))
    rec.cast_made()
    began = time.perf_counter()
    for i in range(100):
        rec.clock.t += 0.05
        rec.grabbed()
        rec.reel_frame(scene(400, 300), [reading(400, 300, 630)], [True], [], 0.0, info())
    assert time.perf_counter() - began < 1.0        # (packing all of them would take 5 s)
    assert rec.take.skipped >= 100 - recorder.MAX_WAITING - 25
    rec.stop()
    assert recorder.writer().join()


# ------------------------------------------------------------------ what is kept
def make(i: int, problem: str, clear=0.5, size=1000, rod="Rod", at=None):
    name = f"20261224-{100000 + i}-reel-{problem.replace(' ', '-')}"
    (clips.folder() / name).mkdir(parents=True)
    (clips.folder() / name / "clip.avi").write_bytes(b"x" * size)
    clips.add(name, rod, problem, "text", clear)
    return name


def test_the_newest_and_the_clearest_clips_stay(home):
    names = [make(i, "wrong way", c) for i, c in enumerate([0.9, 0.2, 0.8, 0.3, 0.1])]
    kept = {p.name for p in clips.folder().iterdir() if p.is_dir()}
    assert kept == {names[0], names[2], names[4]}
    make(9, "wrong way", 0.1, rod="Other rod")
    assert clips.usage()[0] == 4                    # each rod has its own


def test_no_clip_is_written_when_there_are_enough_good_ones(rec, monkeypatch):
    for _ in range(6):
        cast(rec, [0.2, 0.5, 0.96], [0.88], False)
        rec.clock.t += 5
        assert recorder.writer().join()
        time.sleep(1.01)                            # (folders are named by the second)
    assert len(saved()) == 3 and clips.summary()[0]["count"] == 6
    assert not clips.wanted("Requiem Rod", "not perfect", 0.62)
    assert clips.wanted("Requiem Rod", "not perfect", 0.9)
    monkeypatch.setattr(clips, "FRESH_S", 0.0)
    assert clips.wanted("Requiem Rod", "not perfect", 0.62)


def test_every_problem_gets_an_equal_share_of_the_space(home):
    big = [make(i, "not perfect", size=4000) for i in range(3)]
    small = make(5, "wrong way", size=1000)
    n, freed = clips.clean(0, 6000)
    kept = {p.name for p in clips.folder().iterdir() if p.is_dir()}
    assert kept == {big[2], small} and (n, freed) == (2, 8000)


def test_clean_up_only_touches_clip_folders(home):
    make(1, "wrong way")
    mine = clips.folder() / "my own folder"
    mine.mkdir()
    (mine / "keep.txt").write_text("x")
    doc = json.loads((clips.folder() / clips.INDEX).read_text())
    doc["clips"].append(dict(doc["clips"][0], folder="../../settings"))      # an index edited by hand
    (clips.folder() / clips.INDEX).write_text(json.dumps(doc))
    clips.clean(0, 0)
    assert (mine / "keep.txt").exists() and home.exists()
    assert clips.usage() == (0, 0)


def test_counts_start_over_with_a_new_version(home, monkeypatch):
    clips.count("reel", "Rod", ["wrong way"])
    clips.count("reel", "Rod", [])
    assert clips.summary()[0]["count"] == 1 and clips.summary()[0]["of"] == 2
    monkeypatch.setattr(clips, "__version__", "99.0.0")
    assert clips.summary() == []


def test_only_a_few_single_screenshots_of_the_same_problem_stay(home):
    root = home / "debug_screenshots"
    root.mkdir()
    for i in range(8):
        for kind in ("reel-start", "frozen"):
            p = root / f"20261224-10000{i}-{kind}.png"
            p.write_bytes(b"x")
            os.utime(p, (1e9 + i, 1e9 + i))
    shots.clean_up(0, 0, None, root)
    left = sorted(p.name for p in root.glob("*.png"))
    assert len([n for n in left if "frozen" in n]) == 8      # those you took yourself
    assert [n for n in left if "reel-start" in n] == [f"20261224-10000{i}-reel-start.png" for i in (5, 6, 7)]


# ------------------------------------------------------------------ the report
def test_report_leaves_out_what_is_private(rec, home, monkeypatch):
    monkeypatch.setenv("USERNAME", "somebody")
    (home / "logs").mkdir(exist_ok=True)
    (home / "logs" / "fisch_macro.log").write_text("\n".join([
        "2026-12-24 09:00:00,000 INFO Perfect cast (held 421 ms)",
        "2026-12-24 09:00:01,000 DEBUG Event banner read: PlayerOne caught",
        "PlayerTwo: hello",
        "2026-12-24 09:00:02,000 INFO Session started with profile \"My name\"",
        "2026-12-24 09:00:03,000 WARNING Discord: could not post",
        "2026-12-24 09:00:04,000 ERROR The fishing loop hit an error and stopped",
        "Traceback (most recent call last):",
        "  File \"C:\\Users\\somebody\\app\\x.py\", line 1, in run",
        "ValueError: bad",
        "2026-12-24 09:00:05,000 INFO Reel complete, fish caught (6.1 s)"]), encoding="utf-8")
    cast(rec, [0.2, 0.5, 0.8], [0.7], False)
    rec.cast_made()                                 # a cast whose power bar is never found: whole window
    rec.begin_cast(info())
    for _ in range(5):
        rec.clock.t += 0.3
        rec.cast_frame(np.zeros((1080, 1920, 3), np.uint8), (0, 0), None)
    rec.let_go("")
    rec.end_cast(None, False)
    folders = saved()
    assert len(folders) == 2
    path = report.make({"rod": {"name": "Requiem Rod"}, "secret": {"x": "hidden"}})
    with zipfile.ZipFile(path) as z:
        names = z.namelist()
        text = z.read("log.txt").decode()
        everything = b"".join(z.read(n) for n in names if not n.endswith((".avi", ".jpg"))).decode()
    assert "Perfect cast" in text and "Reel complete" in text and "ValueError: bad" in text
    for word in ("PlayerOne", "PlayerTwo", "My name", "Discord: could", "somebody", "hidden"):
        assert word not in everything
    whole = next(f.name for f in folders if "not-found" in f.name)
    perfect = next(f.name for f in folders if "not-perfect" in f.name)
    assert f"clips/{whole}/clip.avi" not in names and f"clips/{whole}/overview.jpg" not in names
    assert f"clips/{perfect}/clip.avi" in names


def test_report_stays_small_enough_to_send_and_only_a_few_are_kept(home, monkeypatch):
    for i, problem in enumerate(["not perfect", "wrong way", "bar misread"]):
        name = make(i, problem, size=4_000_000)
        for f in ("overview.jpg", "frames.json"):
            (clips.folder() / name / f).write_bytes(b"{}")
        clips.count("reel", "Rod", [problem])
    stamps = itertools.count(100000)

    class Time:                                     # only the report's own clock
        strftime = staticmethod(lambda *_a: f"20261224-{next(stamps)}")
    monkeypatch.setattr(report, "time", Time)
    for _ in range(4):
        path = report.make({})
        assert path.stat().st_size < 10_000_000
        with zipfile.ZipFile(path) as z:
            assert len([n for n in z.namelist() if n.endswith(".avi")]) == 2
    assert len(list(path.parent.glob("*.zip"))) == 3


def test_problems_are_listed_with_a_report_button(home, qapp, monkeypatch):
    from fisch_macro.ui.context import AppContext
    from fisch_macro.ui.pages import screenshots
    from PySide6.QtWidgets import QLabel, QPushButton
    opened = []
    monkeypatch.setattr(screenshots, "open_folder", opened.append)
    make(1, "wrong way")
    clips.count("reel", "Rod", ["wrong way"])
    page = screenshots.screenshots_page(AppContext())
    texts = [w.text() for w in page.problems.findChildren(QLabel)]
    assert "Wrong way: 1 of 1 reels (Rod)" in texts
    next(b for b in page.problems.findChildren(QPushButton) if b.text() == "Open clip").click()
    assert opened[-1].name.endswith("wrong-way")
    page.problems.button.click()
    assert opened[-1].name == "problem_reports" and "Saved parallax-report" in page.problems.result.text()


def test_look_again_says_nothing_about_a_bar_it_cannot_read():
    """A bar that keeps changing size: no guesses."""
    rows, frames = [], []
    for i in range(40):
        w = 100 + 12 * i
        r = {"track": [100, 876, 150, 180], "fish": 400, "bar": [200, 200 + w], "progress": 0.5}
        rows.append({"t": i * 0.05, "held": [True], "read": [r]})
        frames.append(cv2.imencode(".jpg", scene(400, 200))[1].tobytes())
    steps = replay.look_again(frames, rows)
    with pytest.raises(StopIteration) as end:
        while True:
            next(steps)
    assert end.value.value is None
