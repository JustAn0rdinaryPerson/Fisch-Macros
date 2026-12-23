"""Rod power: reading the bar, what is kept per rod, and refilling only with plain relics, step by step."""
import numpy as np
import pytest

import fakegame as fg
from fisch_macro.core import invui, live_engine, power, refill, win32

WINDOW = (0, 0, 1920, 1080)
P = 68.9


def power_bar(img, level, scale=1.0):
    """The purple bar above the hotbar, drawn from scratch: blue-violet to pink-violet, then nearly black."""
    h, w = img.shape[:2]
    x0, y0 = w / 2 - 241 * scale, h - 98 * scale
    y1, wide = y0 + 11 * scale, 481 * scale
    for x in range(round(x0), round(x0 + wide)):
        at = (x - x0) / wide
        color = (252, 104 + 20 * at, 110 + 87 * at) if at < level / 100 else (25, 30, 40)
        img[round(y0):round(y1), x] = color
    # The outline goes all round, also where the bar is empty.
    line = max(1, round(scale))
    for x in range(round(x0), round(x0 + wide)):
        at = (x - x0) / wide
        color = (252, 104 + 20 * at, 110 + 87 * at)
        img[round(y0):round(y0) + line, x] = img[round(y1) - line:round(y1), x] = color
    img[round(y0):round(y1), round(x0 + wide):round(x0 + wide) + line] = (252, 124, 197)
    img[round(y0 + 2):round(y1 - 2), round(x0 + wide * 0.42):round(x0 + wide * 0.58)][:, ::3] = 245   # writing
    return img


def bar_picture(level, window=WINDOW, base=fg.scene):
    img = power_bar(base(window[2], window[3]), level, window[3] / 1080)
    x, y, w, h = invui.area("power", window)
    return img[y:y + h, x:x + w]


# ------------------------------------------------------------ the bar
@pytest.mark.parametrize("level", [100, 99.1, 96.7, 88, 80, 65, 35, 12, 0])
@pytest.mark.parametrize("base", [fg.scene, fg.dark_scene])
def test_bar_length_is_the_power(level, base):
    assert abs(100 * power.fill(bar_picture(level, base=base)) - level) < 1.2


def test_bar_scales_with_the_window():
    for window in ((0, 0, 1280, 720), (0, 0, 2560, 1440), (0, 0, 3440, 1440)):
        assert abs(100 * power.fill(bar_picture(72, window), window[3] / 1080) - 72) < 1.5


def test_no_bar_on_other_screens():
    x, y, w, h = invui.area("power", WINDOW)
    purple = np.full((1080, 1920, 3), (252, 114, 150), np.uint8)
    reel = fg.reel(fg.scene(), 851, 960, progress=0.6)
    for img in (fg.scene(), fg.dark_scene(), purple, reel, fg.framed_reel(fg.scene(), 700, 900, progress=1.0)):
        assert power.fill(img[y:y + h, x:x + w]) is None


def test_writing_is_only_trusted_when_the_bar_agrees():
    assert power.combine(0.965, "96.7% Power") == power.Reading(96.7, True)
    assert power.combine(0.965, "36.7% Power") == power.Reading(96.5, True)     # a digit misread
    assert power.combine(0.965, "nonsense") == power.Reading(96.5, False)
    assert power.combine(None, "96.7% Power") is None
    assert power.combine(0.40, "47,5% Power").power == 47.5                      # the writing hides the end


def watcher(levels, texts):
    levels, texts = iter(levels), iter(texts)
    return power.Watcher(lambda rect: bar_picture(next(levels)), lambda img: next(texts), lambda: WINDOW)


def test_first_reading_and_jumps_need_the_word_power_or_a_second_look():
    w = watcher([90, 90, 89.6, 60, 60], ["", "90% Power", "", "", "60% Power"])
    assert w.read() is None                      # purple, but no word: look again first
    assert w.read().power == 90
    assert abs(w.read().power - 89.6) < 1        # a small drop is fine without it
    assert w.read() is None
    assert w.read().power == 60


def test_without_a_text_reader_the_same_bar_twice_will_do():
    for text in (None, "garbled"):
        w = watcher([90, 90], [text, text])
        assert w.read() is None and not w.read().named


def test_relics_never_waste_part_of_one():
    assert [power.relics_for(p) for p in (99, 95, 92, 90, 80, 3)] == [1, 1, 1, 2, 4, 19]


def test_book_learns_the_cost_and_survives_a_restart(tmp_path):
    path = tmp_path / "power.json"
    book = power.PowerBook(path)
    book.record("Rod A", 100)
    for left in (99, 98):
        book.record("Rod A", left, 5)
    book.record("Rod A", 100, 1)                 # refilled by hand: no cost learned from that
    again = power.PowerBook(path)
    assert again.get("Rod A")["power"] == 100 and again.per_catch("Rod A") == pytest.approx(0.2)
    assert again.catches_left("Rod A") == 500 and again.per_catch("Rod B") is None
    path.write_text("{broken")
    assert power.PowerBook(path).rods == {}


# ------------------------------------------------------------ refilling
RELICS = ("Enchant Relic", "Exalted Relic")


def tile(col, row, *lines, count="", kg="21Kg"):
    """The words of one inventory tile, laid out like the game: the lines centered, count and weight in corners."""
    x, y = 651.5 + col * P, 716 + row * P
    out = []
    n = sum(len(line.split()) if line in RELICS else 1 for line in lines)
    top = {2: 21, 3: 13, 4: 6}.get(n, 21) + 0.0
    k = 0
    for line in lines:
        for part in (line.split() if line in RELICS else [line]):
            out.append((part, x + 12, y + top + 15 * k, 44, 13))
            k += 1
    if count:
        out.append((count, x + 48, y + 2, 18, 9))
    return out + [(kg, x + 44, y + 54, 24, 10)]


class Game:
    """A fake Fisch with an inventory search, relic tiles, the Enchant Rod box and a power bar."""

    slot = "1"                  # the hotbar key the rod is on

    def __init__(self, level=80.0, relics=50, answer=True, plain=True, typing=True, gamepass=True, title=None,
                 kind="Enchant", gain=5, hotbar=None, starred=False):
        self.level, self.relics, self.answer, self.typing, self.gamepass = level, relics, answer, typing, gamepass
        self.plain, self.title, self.relic, self.gain = plain, title, f"{kind} Relic", gain
        self.hotbar, self.starred = hotbar, starred         # {slot: the lines on it}, a star on them
        self.open = self.box = self.focus = False
        self.hand, self.search, self.message = "rod", "", 0
        self.taps, self.clicks, self.used, self.wrong = [], [], 0, 0

    def grid(self):
        if self.search != self.relic.lower():
            return tile(0, 0, "Carrot", "Minnow")
        words = tile(0, 0, "Big Gravitas", self.relic, count="x17") + tile(1, 0, "Merry", self.relic, count="x3")
        words += tile(2, 0, "", self.relic, count="x99")        # a dark mutation name the reader missed
        if self.plain and self.relics:
            words += tile(7, 2, self.relic, count=f"x{self.relics}")
        return words

    def screen(self):
        words = []
        if self.message:
            self.message -= 1
            words += [(t, 600 + 70 * i, 534, 60, 18) for i, t in enumerate(
                f"Successfully refilled the Power Level for Olympian Godbreaker by {self.gain}%!".split())]
        if not self.open:
            for slot, lines in (self.hotbar or {}).items():
                words += [(t, x, y - 716 + 1010, w, h) for t, x, y, w, h in tile(slot - 1, 0, *lines, count="x9")]
        if self.hand == "relic":
            title = self.title or self.relic
            words += [(t, 850 + 130 * i, 594, 110, 24) for i, t in enumerate(title.split())]
        if self.open and self.box:
            words += [("Enchant", 803, 796, 60, 16), ("your", 870, 796, 30, 16), ("Rod?", 905, 796, 30, 16),
                      ("holding", 990, 796, 50, 16),
                      ("Relic)", 1070, 796, 40, 16), ("Cancel", 862, 840, 50, 18), ("Confirm", 1005, 840, 55, 18)]
        elif self.open:
            words += [("Appraise", 655, 632, 50, 18), ("Sell", 965, 632, 25, 18)]
            if self.gamepass:
                words += [("Enchant", 805, 632, 50, 18), ("Rod", 860, 632, 25, 18)]
            words += [(t, 970 + 60 * i, 680, 55, 16) for i, t in enumerate(self.search.split() or ["Search"])]
            words += self.grid()
        return words

    def grab(self, rect):
        img = fg.dark_scene()
        if self.hand == "rod" and not self.open:
            power_bar(img, self.level)
        if self.starred:
            for slot in self.hotbar:
                cx = round(651.5 + (slot - 0.5) * P)
                img[1011:1018, cx - 4:cx + 5] = (150, 240, 250)
        x, y, w, h = rect
        self.rect = rect
        return img[y:y + h, x:x + w]

    def read(self, img):
        if self.rect == invui.area("power", WINDOW):
            return [(f"{self.level:g}%", 0, 0, 9, 9), ("Power", 9, 0, 9, 9)]
        x0, y0, w0, h0 = self.rect
        return [(t, x - x0, y - y0, w, h) for t, x, y, w, h in self.screen()
                if t and x0 <= x + w / 2 < x0 + w0 and y0 <= y + h / 2 < y0 + h0]

    def tap(self, key):
        self.taps.append(key)
        if key == "enter":
            self.focus = False
        elif self.focus:
            self.search = self.search[:-1] if key == "backspace" else self.search + {"space": " "}.get(key, key)
        elif key == "grave":
            self.open, self.search = not self.open, ""
        elif key == self.slot:
            self.hand = "none" if self.hand == "rod" else "rod"
        elif self.hotbar and key.isdigit() and int(key) in self.hotbar:
            self.hand = "relic"
        else:
            self.wrong += 1                              # typed at the game instead of the search box
        return True

    def click(self, x, y):
        self.clicks.append((x, y))
        self.focus = False
        if not self.open:
            return True
        if self.box:
            self.box = False
            if 1000 <= x <= 1070 and self.hand == "relic":
                self.relics -= 1
                self.used += 1
                if self.answer:
                    self.level, self.message = min(100, self.level + self.gain), 6
                if not self.relics:
                    self.hand = "none"
        elif 850 <= x <= 890 and 620 <= y <= 660:
            self.box = True
        elif 960 <= x <= 1040 and 670 <= y <= 705:
            self.focus = self.typing
        elif x > 651 + 7 * P and x < 651 + 8 * P and y > 716 + 2 * P:
            self.hand = "relic"
        return True

    def inventory(self):
        return invui.Inventory(self.grab, self.read, lambda: WINDOW, self.tap, self.click, sleep=lambda s: None)


def run(game, relics=4, kind="enchant"):
    return refill.Refiller(game.inventory(), relics, kind).run()


def test_refills_with_the_plain_stack():
    game = Game()
    out = run(game)
    assert out == refill.Outcome(4, 20.0, "") and game.level == 100 and game.used == 4 and game.wrong == 0


def test_only_the_plain_tile_counts():
    game = Game()
    game.open, game.search = True, "enchant relic"
    tiles = {(t.col, t.row): t for t, _at in refill.Refiller(game.inventory(), 1).tiles()}
    assert [at for at, t in tiles.items() if t.plain()] == [(7, 2)] and tiles[(7, 2)].count == 50
    tiles[(7, 2)].starred = True
    assert not tiles[(7, 2)].plain()


def test_a_favourites_star_is_seen():
    img = np.full((69, 69, 3), 20, np.uint8)
    assert not refill.star(img)
    img[2:8, 31:38] = (120, 235, 250)
    assert refill.star(img)


def test_stops_without_using_anything_when_a_step_looks_wrong():
    for game, why in ((Game(plain=False), "no plain"), (Game(typing=False), "typing"), (Game(gamepass=False), "gamepass"),
                      (Game(title="Noxious Enchant Relic"), "wasn't a plain")):
        out = run(game)
        assert why in out.problem and out.used == 0 and game.used == 0
    game = Game(typing=False)
    run(game)
    assert game.taps == ["grave", *"relic"]              # no walking or jumping keys went to the game


def test_stops_when_the_game_does_not_confirm_or_relics_run_out():
    game = Game(answer=False)
    out = run(game)
    assert out.used == 1 == game.used and "didn't say" in out.problem
    out = run(Game(relics=2))
    assert out.used == 2 and "no longer in hand" in out.problem


def test_other_boxes_are_never_confirmed():
    game = Game()
    screen = game.screen
    game.screen = lambda: [w for w in screen() if w[0] != "Relic)"]     # e.g. an offer to buy a gamepass
    out = run(game)
    assert "asking about a relic" in out.problem and game.used == 0 and not game.box


# ------------------------------------------------------------ in the engine
class Reader:
    available = True

    def __init__(self, game):
        self.game = game

    def words(self, img):
        return self.game.read(img)


def engine(monkeypatch, game, **settings):
    monkeypatch.setattr(win32, "foreground_roblox", lambda: 1)
    monkeypatch.setattr(win32, "client_rect", lambda hwnd: WINDOW)
    eng = live_engine.LiveEngine()
    eng.configure({"power": {"refill": True, "refill_below": 85, "max_relics": 20, **settings}, "casting": {}})
    eng._msg_reader = Reader(game)
    eng.input.tap_key, eng.input.click_at = game.tap, game.click
    eng._sleep = lambda s: None
    sent = []
    eng.power_read.connect(sent.append)
    return eng, sent


class Screen:
    def __init__(self, game):
        self.grab = game.grab


def test_engine_refills_and_takes_the_rod_out_again(monkeypatch, qapp):
    game = Game(level=80)
    eng, sent = engine(monkeypatch, game)
    eng._refill_if_low(Screen(game), eng._read_power(Screen(game)))
    assert game.level == 100 and game.hand == "rod" and not game.open and not eng._refilling
    assert sent[0]["power"] == 80 and sent[-1] == {"power": 100, "catches": None, "relics": 4}


def test_exalted_relics_add_ten_percent_each(monkeypatch, qapp):
    game = Game(level=75, kind="Exalted", gain=10)
    eng, sent = engine(monkeypatch, game, relic="exalted")
    eng._refill_if_low(Screen(game), eng._read_power(Screen(game)))
    assert game.level == 95 and game.used == 2 and game.hand == "rod" and not game.open
    assert sent[-1]["relics"] == 2
    game = Game(level=92, kind="Exalted", gain=10)         # a refill now would waste part of one
    eng, _sent = engine(monkeypatch, game, relic="exalted", refill_below=95)
    eng._refill_if_low(Screen(game), eng._read_power(Screen(game)))
    assert not game.taps and not game.clicks


def test_only_the_picked_relic_is_ever_used():
    for picked, other in (("enchant", "Exalted"), ("exalted", "Enchant")):
        game = Game(kind=other)
        game.search = f"{picked} relic"
        game.grid = lambda g=game: tile(7, 2, g.relic, count="x50")          # the search shows the other kind
        out = run(game, kind=picked)
        assert f"no plain {picked.capitalize()} Relic" in out.problem and game.used == 0
        game = Game(kind=picked.capitalize(), title=f"{other} Relic")          # picked up the other kind
        out = run(game, kind=picked)
        assert "wasn't a plain" in out.problem and game.used == 0 and not game.box


def test_names_floating_in_the_world_are_not_the_held_item():
    game = Game()
    screen = game.screen
    game.screen = lambda: screen() + [("[Holiday", 690, 566, 280, 50), ("Relic]", 985, 566, 170, 50), ("[AFK]", 905, 600, 112, 24)]
    assert run(game).used == 4 and game.level == 100


def test_another_box_over_relic_tiles_is_not_confirmed():
    game = Game()
    screen = game.screen
    game.screen = lambda: [w for w in screen() if w[0] != "holding"] + tile(3, 1, "Enchant Relic")
    out = run(game)
    assert "asking about a relic" in out.problem and game.used == 0 and not game.box


def test_a_plain_relic_on_the_hotbar_is_used_without_searching(monkeypatch, qapp):
    game = Game(level=80, hotbar={5: ["Enchant Relic"], 2: ["Stable", "Biter"]})
    eng, _sent = engine(monkeypatch, game, relic_slot=5)
    eng._refill_if_low(Screen(game), eng._read_power(Screen(game)))
    assert game.level == 100 and game.used == 4 and game.hand == "rod" and not game.open
    assert "5" in game.taps and "backspace" not in game.taps


@pytest.mark.parametrize("hotbar, starred", [({5: ["Big Gravitas", "Enchant Relic"]}, False), ({5: ["Enchant Relic"]}, True),
                                             ({5: ["Exalted Relic"]}, False), ({4: ["Enchant Relic"]}, False)])
def test_a_hotbar_relic_gets_the_same_checks(monkeypatch, qapp, hotbar, starred):
    game = Game(level=80, hotbar=hotbar, starred=starred)
    eng, _sent = engine(monkeypatch, game, relic_slot=5)
    eng._refill_if_low(Screen(game), eng._read_power(Screen(game)))
    assert "5" not in game.taps and game.used == 4 and game.level == 100     # the plain stack in the inventory instead


def test_the_rod_and_the_relic_cannot_share_a_slot(monkeypatch, qapp):
    game = Game(level=80, hotbar={5: ["Enchant Relic"]})
    eng, sent = engine(monkeypatch, game, relic_slot=5)
    eng.profile["casting"]["rod_slot"] = 5
    eng._refill_if_low(Screen(game), eng._read_power(Screen(game)))
    assert not game.taps and "both 5" in sent[-1]["problem"]


def test_engine_uses_the_chosen_hotbar_key(monkeypatch, qapp):
    game = Game(level=80)
    game.slot = "4"
    eng, _sent = engine(monkeypatch, game)
    eng.profile["casting"]["rod_slot"] = 4
    eng._refill_if_low(Screen(game), eng._read_power(Screen(game)))
    assert game.level == 100 and game.hand == "rod" and "4" in game.taps and "1" not in game.taps


def test_engine_leaves_the_rod_alone_when_it_should(monkeypatch, qapp):
    for level, settings in ((90, {}), (80, {"refill": False})):
        game = Game(level=level)
        eng, _sent = engine(monkeypatch, game, **settings)
        eng._refill_if_low(Screen(game), eng._read_power(Screen(game)))
        assert not game.taps and not game.clicks
    game = Game(level=80)                                  # no power bar: maybe not a Sovereign enchant
    game.hand = "other rod"
    eng, sent = engine(monkeypatch, game)
    eng._refill_if_low(Screen(game), eng._read_power(Screen(game)))
    eng._refill_if_low(Screen(game), power.Reading(50, False))
    assert not game.taps and not game.clicks and not sent


def test_engine_keeps_to_the_relic_limit(monkeypatch, qapp):
    game = Game(level=50)
    eng, sent = engine(monkeypatch, game, max_relics=3)
    for _ in range(3):
        eng._refill_if_low(Screen(game), eng._read_power(Screen(game)))
    assert game.used == 3 and game.level == 65 and any("limit" in i.get("problem", "") for i in sent)


def test_a_failed_refill_is_not_tried_again(monkeypatch, qapp):
    game = Game(level=80, plain=False)
    eng, sent = engine(monkeypatch, game)
    eng._refill_if_low(Screen(game), eng._read_power(Screen(game)))
    assert "no plain" in sent[-1]["problem"] and game.hand == "rod" and not game.open
    taps = len(game.taps)
    eng._refill_if_low(Screen(game), eng._read_power(Screen(game)))
    assert len(game.taps) == taps


def test_a_pause_part_way_is_put_right_before_the_next_cast(monkeypatch, qapp):
    game = Game(level=80)
    eng, _sent = engine(monkeypatch, game)
    r = eng._read_power(Screen(game))
    calls = []

    def sleep(s):
        calls.append(s)
        if game.box:
            raise live_engine._Interrupted
    eng._sleep = eng._inv.sleep = sleep
    with pytest.raises(live_engine._Interrupted):
        eng._refill_if_low(Screen(game), r)
    assert eng._refilling and game.box and game.hand == "relic"
    eng._sleep = eng._inv.sleep = lambda s: None
    eng._rod_back(Screen(game))
    assert not eng._refilling and not game.box and not game.open and game.hand == "rod" and game.used == 0


# ------------------------------------------------------------ in the app
def test_app_shows_and_warns(home, qapp):
    from fisch_macro.ui.context import AppContext
    from fisch_macro.ui.pages.power import PowerCard, power_page
    ctx = AppContext()
    posts = []
    ctx.discord._post = lambda channel, text: posts.append((channel, text))
    card, page = PowerCard(ctx), power_page(ctx)
    slot = page.block.rows["casting.rod_slot"]               # the rod's hotbar key can be set here too
    slot._emit(4, update_controls=True)
    assert ctx.get("casting.rod_slot") == 4
    ctx.set("casting.rod_slot", 7)                           # changed under Fishing setup: shown here
    assert slot.spin.value() == 7
    assert card.isHidden()                                   # the default rod has no power bar
    rod = ctx.get("rod.name")
    ctx.controller.profile = {"rod": {"name": rod}, "power": {"warn_below": 50}}
    for level in (96.7, 49, 48):
        ctx.controller.power_read.emit({"power": level, "catches": 1})
    assert not card.isHidden() and card.level.text() == "48%" and list(page.levels.rows) == [rod]
    assert len(posts) == 1 and posts[0][0] == "status" and "Low power" in posts[0][1]
    ctx.controller.power_read.emit({"power": 48, "catches": None, "problem": "no plain Enchant Relic was found"})
    assert "refills stopped" in posts[-1][1]
    ctx.shutdown()
