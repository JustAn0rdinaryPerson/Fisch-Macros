"""Rod power: reading the bar, what is kept per rod, and refilling only with plain relics, step by step."""
import time
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest

import fakegame as fg
from fisch_macro.core import invui, live_engine, power, refill, relics, win32

WINDOW = (0, 0, 1920, 1080)
P = 68.9
FONT = Path(live_engine.__file__).parent.parent / "assets" / "fonts" / "Inter.ttf"


def power_bar(img, level, scale=1.0, writing=True):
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
    if writing:
        img[round(y0 + 2):round(y1 - 2), round(x0 + wide * 0.42):round(x0 + wide * 0.58)][:, ::3] = 245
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


def test_a_misread_number_is_read_again_from_a_cleaned_picture():
    texts = iter(("9150/0 Power", "96.7% Power"))
    w = power.Watcher(lambda _r: bar_picture(96.7), lambda img: next(texts), lambda: WINDOW)
    assert w.read() == power.Reading(96.7, True)


def test_the_end_of_the_bar_under_the_writing_is_found(qapp):
    x, y, w, h = invui.AREAS["power"][0]
    for level in (39.5, 45, 47.5, 51, 56, 60, 64):
        img = power_bar(fg.dark_scene(), level, writing=False)
        img = painted(1920, 1080, [(f"{level:g}% Power", 959, 987, 14)], img)
        assert -10 <= 100 * power.fill(img[y:y + h, x:x + w]) - level <= 2


def watcher(levels, texts):
    frames, now = iter(zip(levels, texts)), [None]

    def grab(_rect):
        level, now[0] = next(frames)
        return bar_picture(level)
    return power.Watcher(grab, lambda img: now[0], lambda: WINDOW)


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
                 kind="Enchant", gain=5, hotbar=None, starred=False, cooldown=0, prompt=""):
        self.prompt, self.altar = prompt, False      # "early"/"late": the recharging box comes instead of the question / after Confirm
        self.clock, self.cooldown, self.ready, self.silent = 0.0, cooldown, 0.0, 0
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
        if self.open and self.altar:
            words += [("The", 857, 796, 28, 16), ("Altar", 890, 796, 38, 16), ("is", 932, 796, 12, 16), ("still", 948, 796, 28, 16),
                      ("recharging...", 980, 796, 84, 16), ("Okay", 942, 840, 37, 18)]
        elif self.open and self.box:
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
        if self.altar:
            self.altar = not (930 <= x <= 990 and 835 <= y <= 862)
        elif self.box:
            self.box = False
            self.altar = self.prompt == "late" and 1000 <= x <= 1070 and self.clock < self.ready
            if 1000 <= x <= 1070 and self.hand == "relic" and self.clock < self.ready:
                self.silent += 1                         # still cooling down: nothing happens
            elif 1000 <= x <= 1070 and self.hand == "relic":
                self.ready = self.clock + self.cooldown
                self.relics -= 1
                self.used += 1
                if self.answer:
                    self.level, self.message = min(100, self.level + self.gain), 6
                if not self.relics:
                    self.hand = "none"
        elif 850 <= x <= 890 and 620 <= y <= 660:
            self.altar = self.prompt == "early" and self.clock < self.ready
            self.box = not self.altar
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
    assert (out.used, out.gained, out.problem, out.rejected, out.unsure) == (4, 20.0, "", False, 0) and game.level == 100 and game.used == 4 and game.wrong == 0


def test_only_the_plain_tile_counts():
    game = Game()
    game.open, game.search = True, "enchant relic"
    tiles = {(t.col, t.row): t for t, _at in refill.Refiller(game.inventory(), 1).tiles()}
    assert [at for at, t in tiles.items() if t.usable()] == [(7, 2)] and tiles[(7, 2)].count == 50
    tiles[(7, 2)].starred = True
    assert not tiles[(7, 2)].usable()


def test_a_misread_count_is_still_a_count():
    def words(*extra):
        return refill.Tile(4, 0, [*extra, ("Enchant", 0.41), ("Relic", 0.62), ("2lKg", 0.85)])
    assert words(("xli01", 0.12)).usable() and words(("xli01", 0.12)).count == 1101
    assert not words(("Noxious", 0.12)).usable() and not words(("Big", 0.12)).usable()
    assert not words(("xli01", 0.2), ("Lucky", 0.12)).usable()


def spread(*lines, starred=False, missed=()):
    """A tile with several words to a line, laid out like the game's; `missed` words the reader didn't see."""
    words, top = [("x2", 0.13, 0.85, 0.12), ("25.2Kg", 0.85, 0.75, 0.35)], 0.485 - 0.19 * (len(lines) - 1) / 2
    for i, line in enumerate(lines):
        parts, at = line.split(), 0.0
        wide = [0.075 * len(p) for p in parts]
        at = 0.5 - (sum(wide) + 0.04 * (len(parts) - 1)) / 2
        for part, w in zip(parts, wide):
            if part not in missed:
                words.append((part, top + 0.19 * i, at + w / 2, w))
            at += w + 0.04
    return refill.Tile(4, 0, words, starred)


USUAL, ANY = relics.Rule(), relics.Rule(every=True)


def test_glitched_relics_are_used_and_other_mutations_only_when_allowed():
    glitched = [("Glitched Big", "Exalted Relic"), ("Glitched", "Exalted Relic"), ("Big Exalted", "Relic"), ("Exalted", "Relic")]
    others = [("Glitched", "Shiny Big", "Sovereign", "Exalted Relic"), ("Sparkling Big", "Exalted Relic"),
              ("Big Gravitas", "Exalted Relic"), ("Noxious", "Exalted", "Relic")]
    for lines in glitched:
        assert spread(*lines).usable("exalted", USUAL) and not spread(*lines).usable("enchant", ANY), lines
    for lines in others:
        assert not spread(*lines).usable("exalted", USUAL) and spread(*lines).usable("exalted", ANY), lines
    rule = relics.Rule.from_settings("any", ["sovereign", "Noxious"])
    assert [spread(*lines).usable("exalted", rule) for lines in others] == [False, True, True, False]
    no_glitched = relics.Rule.from_settings("usual", ["Glitched"])
    assert not spread(*glitched[0]).usable("exalted", no_glitched) and spread(*glitched[3]).usable("exalted", no_glitched)


def test_starred_relics_are_never_used_whatever_is_set():
    for rule in (USUAL, ANY, relics.Rule.from_settings("any", ["Shiny"])):
        assert not spread("Exalted", "Relic", starred=True).usable("exalted", rule)
        assert not spread("Glitched Big", "Exalted Relic", starred=True).usable("exalted", rule)
    img = np.full((69, 69, 3), 20, np.uint8)
    img[2:8, 31:38] = (255, 200, 0)                        # Fisch has a blue star too
    assert refill.star(img)


def test_a_mutation_the_reader_missed_is_noticed():
    careful = relics.Rule.from_settings("any", ["Noxious"])
    for rule in (USUAL, careful):
        for lines, word in ((("Noxious", "Exalted", "Relic"), "Noxious"), (("Big Noxious", "Exalted Relic"), "Noxious"),
                            (("Glitched", "Noxious", "Exalted Relic"), "Noxious"), (("Noxious", "Exalted Relic"), "Noxious")):
            assert not spread(*lines, missed=(word,)).usable("exalted", rule), lines
    assert not spread("Nqxiqus", "Exalted Relic").usable("exalted", careful)       # misread, but close enough
    assert not spread("Wqzzkf", "Exalted Relic").usable("exalted", careful)        # not readable: kept to be safe


def test_a_starred_relic_in_the_hotbar_slot_is_left_alone(monkeypatch, qapp):
    game = Game(level=80, hotbar={5: ("Enchant Relic",)}, starred=True)
    eng, _sent = engine(monkeypatch, game, relic_slot=5, relics="any")
    eng._refill_if_low(Screen(game), eng._read_power(Screen(game)))
    assert "5" not in game.taps


def test_a_glitched_stack_in_the_hotbar_slot_is_used_up_then_the_next(monkeypatch, qapp):
    game = Game(level=60, hotbar={5: ("Glitched", "Enchant Relic")}, title="Glitched Enchant Relic")
    eng, sent = engine(monkeypatch, game, relic_slot=5)
    eng._refill_if_low(Screen(game), eng._read_power(Screen(game)))
    assert game.level == 100 and game.used == 8 and "5" in game.taps and game.hand == "rod"
    game = Game(level=60)
    game.relics = 3                                        # the stack ends part way: the next search finds another

    def refilled_stack():
        if not game.relics:
            game.relics = 30
        return Game.grid(game)
    game.grid = refilled_stack
    eng, sent = engine(monkeypatch, game)
    eng._refill_if_low(Screen(game), eng._read_power(Screen(game)))
    assert game.level == 100 and game.used == 8 and not any("problem" in i for i in sent)


def test_a_favourites_star_is_seen():
    img = np.full((69, 69, 3), 20, np.uint8)
    assert not refill.star(img)
    img[2:8, 31:38] = (120, 235, 250)
    assert refill.star(img)


def test_stops_without_using_anything_when_a_step_looks_wrong():
    for game, why in ((Game(plain=False), "no Enchant Relic that may be used"), (Game(typing=False), "typing"), (Game(gamepass=False), "gamepass"),
                      (Game(title="Noxious Relic"), "wasn't an Enchant Relic")):
        out = run(game)
        assert why in out.problem and out.used == 0 and game.used == 0
    game = Game(typing=False)
    run(game)
    assert game.taps == ["grave", *"relic"]              # no walking or jumping keys went to the game


def test_stops_when_the_game_does_not_confirm_or_relics_run_out():
    game = Game(answer=False)
    out = run(game)
    assert out.used == 0 and out.unsure == 1 == game.used and out.rejected
    out = run(Game(relics=2))
    assert out.used == 2 and out.empty and not out.problem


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
        assert f"no {picked.capitalize()} Relic that may be used" in out.problem and game.used == 0
        game = Game(kind=picked.capitalize(), title=f"{other} Relic")          # picked up the other kind
        out = run(game, kind=picked)
        assert "that may be used" in out.problem and game.used == 0 and not game.box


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


def timed(monkeypatch, eng, game):
    """Sleeping moves the fake game's clock on, and time.monotonic follows it."""
    class Clock:
        def __getattr__(self, name):
            return getattr(time, name)

        def monotonic(self):
            return 1000 + game.clock

    def sleep(s):
        game.clock += max(0.0, s)
    monkeypatch.setattr(live_engine, "time", Clock())
    monkeypatch.setattr(refill, "time", Clock())
    eng._sleep = sleep


@pytest.mark.parametrize("cooldown", (6, 30))
def test_waits_out_a_cooldown_it_does_not_know(monkeypatch, qapp, cooldown):
    game = Game(level=60, cooldown=cooldown)
    eng, sent = engine(monkeypatch, game)
    timed(monkeypatch, eng, game)
    eng._refill_if_low(Screen(game), eng._read_power(Screen(game)))
    assert game.level == 100 and game.used == 8 == eng._relics_used and game.hand == "rod" and not game.open
    assert cooldown <= eng._enchant_gap <= cooldown + 40 and not any("problem" in i for i in sent)
    refused = game.silent
    game.level = 80                                        # the next refill knows the cooldown already
    eng._refill_if_low(Screen(game), eng._read_power(Screen(game)))
    assert game.level == 100 and game.silent == refused


@pytest.mark.parametrize("prompt", ("early", "late"))
def test_presses_okay_and_waits_while_the_altar_recharges(monkeypatch, qapp, prompt):
    game = Game(level=80, cooldown=40, prompt=prompt)
    eng, sent = engine(monkeypatch, game)
    timed(monkeypatch, eng, game)
    eng._refill_if_low(Screen(game), eng._read_power(Screen(game)))
    assert game.level == 100 and game.used == 4 == eng._relics_used
    assert game.hand == "rod" and not game.open and not game.altar and not any("problem" in i for i in sent)
    assert 40 <= eng._enchant_gap <= 55 and game.clock < 200


@pytest.mark.parametrize("prompt", ("early", "late"))
def test_an_altar_that_takes_too_long_is_not_a_failure(monkeypatch, qapp, prompt):
    game = Game(level=80, prompt=prompt)
    game.ready = 3000                                      # you enchanted something yourself just before
    eng, sent = engine(monkeypatch, game)
    timed(monkeypatch, eng, game)
    for _ in range(4):
        eng._refill_if_low(Screen(game), eng._read_power(Screen(game)))
        assert game.hand == "rod" and not game.open and not game.altar
        game.clock += live_engine.REFILL_AGAIN_S + 1
    assert game.used == 0 == eng._relics_used and not eng._refill_off and not any("problem" in i for i in sent)
    game.clock = 3000
    eng._refill_if_low(Screen(game), eng._read_power(Screen(game)))
    assert game.level == 100


def test_a_very_long_cooldown_goes_back_to_fishing_and_tries_later(monkeypatch, qapp):
    game = Game(level=80, cooldown=400)
    eng, sent = engine(monkeypatch, game)
    timed(monkeypatch, eng, game)
    eng._refill_if_low(Screen(game), eng._read_power(Screen(game)))
    assert game.used == 1 == eng._relics_used and game.level == 85 and game.hand == "rod" and not game.open
    game.level, taps = 80, len(game.taps)
    eng._refill_if_low(Screen(game), eng._read_power(Screen(game)))
    assert len(game.taps) == taps                          # not straight away
    game.clock += 400
    eng._refill_if_low(Screen(game), eng._read_power(Screen(game)))
    assert game.used == 2 and not eng._refill_off


def test_the_bar_tells_when_the_answer_was_not_read(monkeypatch, qapp):
    game = Game(level=80, answer=False)
    click = game.click

    def quiet(x, y):                                       # the relic counts, but the message can't be read
        before = game.used
        ok = click(x, y)
        game.level += 5 * (game.used - before)
        return ok
    game.click = quiet
    eng, _sent = engine(monkeypatch, game)
    timed(monkeypatch, eng, game)
    eng._refill_if_low(Screen(game), eng._read_power(Screen(game)))
    assert game.used == 4 == eng._relics_used and game.level == 100


def test_a_failed_refill_is_tried_again_later_then_stops(monkeypatch, qapp):
    game = Game(level=80, plain=False)
    eng, sent = engine(monkeypatch, game)
    timed(monkeypatch, eng, game)
    for _ in range(3):
        assert not any("problem" in i for i in sent)
        eng._refill_if_low(Screen(game), eng._read_power(Screen(game)))
        game.clock += live_engine.REFILL_AGAIN_S + 1
    assert "no Enchant Relic that may be used" in sent[-1]["problem"] and game.hand == "rod" and not game.open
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
def test_the_tab_says_starred_relics_are_kept_and_saves_what_to_avoid(home, qapp):
    from PySide6.QtWidgets import QLabel

    from fisch_macro.ui.context import AppContext
    from fisch_macro.ui.mutation_picker import MutationDialog
    from fisch_macro.ui.pages.power import power_page
    ctx = AppContext()
    page = power_page(ctx)
    assert sum("Starred relics are never used" in w.text() for w in page.findChildren(QLabel)) >= 2
    row = page.block.rows["power.avoid"]
    dlg = MutationDialog(["Glitched"], kind="relic_mutations")
    dlg.search.setText("noxious")
    dlg._tick_only_match()
    row.mutations.changed.emit(dlg.picked())
    assert ctx.get("power.avoid") == ["Glitched", "Noxious"] and ctx.get("power.relics") == "usual"
    ctx.shutdown()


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


# ------------------------------------------------------------ with the real Windows text reader
def painted(w, h, lines, back):
    """White writing with a dark outline, the way the game draws it. lines: (text, middle x, middle y, size)."""
    from PySide6.QtCore import QPointF
    from PySide6.QtGui import QColor, QFont, QFontDatabase, QFontMetricsF, QImage, QPainter, QPainterPath, QPen
    family = QFontDatabase.applicationFontFamilies(QFontDatabase.addApplicationFont(str(FONT)))[0]
    pic = QImage(back.tobytes(), w, h, 3 * w, QImage.Format_BGR888).copy()
    p = QPainter(pic)
    p.setRenderHint(QPainter.Antialiasing)
    for text, x, y, size in lines:
        font = QFont(family)
        font.setPixelSize(size)
        font.setWeight(QFont.DemiBold)
        m, path = QFontMetricsF(font), QPainterPath()
        path.addText(QPointF(x - m.horizontalAdvance(text) / 2, y + m.capHeight() / 2), font, text)
        p.strokePath(path, QPen(QColor(20, 10, 40), 3))
        p.fillPath(path, QColor(235, 225, 255))
    p.end()
    return np.frombuffer(pic.constBits(), np.uint8).reshape(h, pic.bytesPerLine())[:, :3 * w].reshape(h, w, 3).copy()


@pytest.fixture
def windows_reader():
    from fisch_macro.core import catchinfo
    reader = catchinfo.Reader()
    if not reader.available:
        pytest.skip("needs the text reader built into Windows")
    return reader


@pytest.mark.parametrize("level", (100, 99.8, 88, 47.5, 19.6))
def test_windows_reads_the_word_power(qapp, windows_reader, level):
    img = fg.dark_scene()
    img[960:1010, ::7] = img[960:1010, 1::7] = 225        # bright snow or petals behind it
    power_bar(img, level, writing=False)
    img = painted(1920, 1080, [(f"{level:g}% Power", 959, 987, 14)], img)
    x, y, w, h = invui.area("power", WINDOW)
    part, read = img[y:y + h, x:x + w], []

    def text(pic):
        read.append(" ".join(t[0] for t in windows_reader.words(pic)))
        return read[-1]
    r = power.Watcher(lambda _r: part, text, lambda: WINDOW).read()
    assert r is not None and r.named and abs(r.power - level) <= 2.5, (r, read)


def test_the_held_relics_own_words_are_not_a_mutation_above_it():
    """Windows read "Relic" a pixel higher than "Enchant" beside it."""
    def holding(*more):
        words = [invui.Word("Enchant", 882, 597, 95, 18), invui.Word("Relic", 984, 596, 52, 19), *more]
        screen = SimpleNamespace(window=lambda: WINDOW, words=lambda area: words)
        return refill.Refiller(screen, 1, slot=5)._holding()

    assert holding()
    assert holding(invui.Word("Glitched", 900, 570, 100, 18))
    assert not holding(invui.Word("Noxious", 900, 570, 100, 18))


def test_big_is_known_when_a_letter_is_misread():
    usual, no_big = relics.Rule(), relics.Rule(True, ("Big",))
    for text in ("Big", "Biq", "8ig", "Blg"):
        assert usual.allows(text), text
        assert not no_big.allows(text), text


def test_windows_reads_the_enchant_box_and_a_hotbar_relic(qapp, windows_reader):
    img = painted(1920, 1080, [("Enchant your Rod? (Must be holding a Relic)", 960, 804, 16), ("Cancel", 886, 848, 17),
                               ("Confirm", 1034, 848, 17), ("Enchant", 960, 1038, 13), ("Relic", 960, 1053, 13),
                               ("x1101", 977, 1020, 11), ("21Kg", 980, 1069, 11),
                               ("Glitched Big", 1029, 1038, 12), ("Enchant Relic", 1029, 1051, 12), ("x2", 1053, 1020, 11), ("Enchant Relic", 960, 606, 24)],
                  np.full((1080, 1920, 3), 25, np.uint8))
    altar = painted(1920, 1080, [("The Altar is still recharging...", 960, 804, 16), ("Okay", 960, 848, 17)],
                    np.full((1080, 1920, 3), 25, np.uint8))
    pressed = []
    box = invui.Inventory(lambda r: altar[r[1]:r[1] + r[3], r[0]:r[0] + r[2]], windows_reader.words, lambda: WINDOW,
                          lambda key: True, lambda x, y: pressed.append((x, y)) or True, sleep=lambda s: None)
    asks = [w.text for w in box.words("confirm")]
    assert refill.recharging(asks) and refill.dismiss(box) and abs(pressed[0][0] - 960) < 25, asks
    clicks = []
    inv = invui.Inventory(lambda r: img[r[1]:r[1] + r[3], r[0]:r[0] + r[2]], windows_reader.words, lambda: WINDOW,
                          lambda key: True, lambda x, y: clicks.append((x, y)) or True, sleep=lambda s: None)
    asks = [w.text for w in inv.words("confirm")]
    assert all(any(refill.like(t, word) for t in asks) for word in ("enchant", "holding", "relic")), asks
    assert inv.press("confirm", "Confirm") and abs(clicks[0][0] - 1034) < 25 and abs(clicks[0][1] - 848) < 12
    job = refill.Refiller(inv, 1, slot=5)
    tiles = job.tiles("hotbar", refill.HOTBAR_Y, 1)
    assert [t.col for t, _at in tiles if t.usable()] == [4, 5] and job._holding(), (tiles, inv.words("holding"))
