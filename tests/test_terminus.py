"""The Terminus challenge: only reeling, which boss is on, and the bosses that hide the reel."""
import time

import cv2
import fakegame as fg
import numpy as np
import pytest

from fisch_macro.core import live_engine, terminus, win32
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
    run.boss = terminus.CHARYBDIS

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
    run.boss = terminus.CHARYBDIS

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


@pytest.mark.parametrize("width", [0.42, 0.42 * terminus.HALF_BAR])
@pytest.mark.parametrize("thick", [0.4, 0.75])
def test_sand_over_the_reel(width, thick):
    run = learned()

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
    run = learned()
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
