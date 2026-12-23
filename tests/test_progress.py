"""Progress section: the wiki lists, the player's ticks, and the Bestiary scan against a drawn fake book."""
import json

import numpy as np
import pytest

from fisch_macro.core import bookscan as B
from fisch_macro.core import progress as P


# ---------------------------------------------------------------- data
def test_lists_from_the_wiki():
    pages = {p.name: p for p in P.bestiary()}
    assert "Moosewood" in pages and not pages["Moosewood"].limited
    moose = {f.name: f for f in pages["Moosewood"].fish}
    assert moose["Anchovy"].counts
    assert not moose["Cataclysm Carp"].counts             # Divine Secret doesn't count
    assert "Kraken Lair" not in pages and "Atlantis" in pages
    assert any(f.name == "The Kraken" for f in pages["Atlantis"].fish)   # sub-areas sit under Atlantis
    assert pages["Fischmas 3"].limited                     # an event page
    assert "Admin-Exclusive" not in pages and "Second Sea" not in pages
    assert pages["Moosewood"].reward.startswith("Rubber Ducky Bobber")
    rods = {r.name: (p.name, r) for p in P.journal() for r in p.rods}
    assert rods["Flimsy Rod"][0] == "Moosewood" and rods["Flimsy Rod"][1].mastery
    assert rods["Haunted Rod"][0] == "Limited"
    m = P.mastery("Midas Rod")
    assert m.level == 30 and len(m.quests) == 2 and m.quests[0].name == "Touch of Gold"
    assert len(P.masteries()) == 59
    assert all(q.task and q.reward for m in P.masteries() for q in m.quests)
    assert not any("&rarr;" in q.reward or "{{" in q.task for m in P.masteries() for q in m.quests)
    # Every mastery rod is in the Rod Journal.
    assert {m.rod for m in P.masteries()} <= set(rods)


# ---------------------------------------------------------------- ticks
def test_book_saves_and_counts(tmp_path):
    path = tmp_path / "progress.json"
    book = P.ProgressBook(path)
    moose = next(p for p in P.bestiary() if p.name == "Moosewood")
    have, total = book.page_count(moose)
    assert have == 0 and total == sum(f.counts for f in moose.fish)
    book.set_fish("Anchovy", True)
    book.set_fish("Cataclysm Carp", True)       # doesn't count
    book.set_rod("Flimsy Rod", True)
    book.set_quest("Midas Rod", "Touch of Gold", True)
    again = P.ProgressBook(path)
    assert again.caught("Anchovy") and again.owned("Flimsy Rod")
    assert again.page_count(moose)[0] == 1
    assert again.quest_done("Midas Rod", "Touch of Gold")
    assert again.mastery_count(P.mastery("Midas Rod")) == (1, 2)
    h, t = again.bestiary_total()
    assert h == 1 and t > 900
    again.reset("bestiary")
    assert not P.ProgressBook(path).caught("Anchovy")


def test_masterline_quests_follow_the_others(tmp_path):
    book = P.ProgressBook(tmp_path / "p.json")
    others = [(m.rod, q.name) for m in P.masteries() if m.rod != P.MASTERLINE for q in m.quests]
    ml = P.mastery(P.MASTERLINE)
    assert book.mastery_count(ml) == (0, 3)
    for rod, q in others[: len(others) // 3 + 1]:
        book.set_quest(rod, q, True, save=False)
    assert book.mastery_count(ml) == (1, 3)
    for rod, q in others:
        book.set_quest(rod, q, True, save=False)
    assert book.mastery_count(ml) == (3, 3)


def test_bad_file_is_kept_aside(tmp_path):
    path = tmp_path / "progress.json"
    path.write_text("{not json", encoding="utf-8")
    book = P.ProgressBook(path)
    assert not book.fish
    assert (tmp_path / "progress.json.bad").exists()


def test_scan_results_tick_and_untick(tmp_path):
    book = P.ProgressBook(tmp_path / "p.json")
    book.set_fish("Bream", True)
    changed = book.apply_scan("bestiary", {"Anchovy": True, "Bream": False}, {"Moosewood": 50.0})
    assert changed == 2 and book.caught("Anchovy") and not book.caught("Bream")
    assert book.page_percent["Moosewood"] == 50.0 and "bestiary" in book.scanned


# ---------------------------------------------------------------- reading the screen
def test_phrases_and_matching():
    words = [B.Word("Sockeye", 340, 264, 56, 16), B.Word("Salmon", 402, 264, 48, 16), B.Word("Trout", 505, 264, 40, 16)]
    ph = B.phrases(words)
    assert [p.text for p in ph] == ["Sockeye Salmon", "Trout"]
    assert B.best_match("Sockeye Salrnon", ["Sockeye Salmon", "Salmon"]) == "Sockeye Salmon"
    assert B.best_match("Eel", ["Eel", "Ice Eel"]) == "Eel"
    assert B.page_match("Moosewood Island", ["Moosewood", "Ocean"]) == "Moosewood"
    assert B.title_page("Bestiary [Moosewood Island]") == "Moosewood Island"
    assert B.title_page("Rod Journal Moosewood Island") == "Moosewood Island"
    assert B.footer_percent("100% Completed [Moosewood Island]") == 100
    assert B.footer_percent("43.8% Shiny") is None


def test_found_look():
    img = np.full((200, 200, 3), 4, np.uint8)
    img[20:80, 20:120] = (60, 70, 80)          # a dull grey fish, like the Eel
    assert B.found_look(img, (10, 10, 120, 80))[0]
    img2 = np.full((200, 200, 3), 4, np.uint8)
    img2[20:80, 20:120] = (1, 1, 2)             # a black silhouette
    img2[30, 30] = (255, 255, 255)              # a sparkle
    assert not B.found_look(img2, (10, 10, 120, 80))[0]


class FakeBook:
    """A drawn stand-in for Fisch's Bestiary window at 1920 x 1080, read through fake OCR."""

    LIST_X, LIST_Y, LIST_STEP, LIST_SHOWN = 30, 140, 60, 8
    COLS = (380, 522, 663, 805)
    ROW = 141
    GRID_TOP, GRID_BOTTOM = 110, 555

    def __init__(self, pages: dict[str, list[str]], caught: set[str], rods: dict[str, list[str]], owned: set[str]):
        self.books = {"fish": pages, "rods": rods}
        self.have = {"fish": caught, "rods": owned}
        self.open = False
        self.tab = "fish"
        self.page = None
        self.list_top = 0
        self.grid_top = 0
        self.clicks = []
        self.keys = []

    # what's on screen
    def names(self):
        return ["All"] + list(self.books[self.tab])

    def words(self):
        out = []

        def put(text, x, y, h=16):
            for part in text.split():
                w = 5 * len(part)
                out.append((part, x, y, w, h))
                x += w + 6
        if not self.open:
            put("Fish caught 12", 1500, 900)
            return out
        put("Permanent Fish", 320, 20, 22)
        put("Limited Fish", 520, 20, 22)
        put("Fish", 975, 20, 22)
        put("Rods", 1110, 20, 22)
        head = "Bestiary" if self.tab == "fish" else "Rod Journal"
        put(f"{head} [{self.page or 'All'}]", 306, 66, 26)
        names = self.names()[self.list_top:self.list_top + self.LIST_SHOWN]
        for i, n in enumerate(names):
            put(n, self.LIST_X, self.LIST_Y + i * self.LIST_STEP, 26)
        put("Search", 336, 108, 12)
        if self.page:
            for name, (cx, ly) in self.cells():
                if self.GRID_TOP < ly < self.GRID_BOTTOM:
                    put(name, cx - 3 * len(name), ly)
            items = self.books[self.tab][self.page]
            pct = 100 * sum(n in self.have[self.tab] for n in items) / len(items)
            put(f"{pct:.0f}% Completed [{self.page}]", 318, 563)
            put("Location: here" if self.tab == "fish" else "From: here", 925, 470)
        return out

    def cells(self):
        items = self.books[self.tab][self.page]
        for i, name in enumerate(items):
            r, c = divmod(i, 4)
            ly = self.GRID_TOP + 150 + r * self.ROW - self.grid_top
            yield name, (self.COLS[c], ly)

    def picture(self):
        img = np.full((1080, 1920, 3), 4, np.uint8)
        if self.open and self.page:
            for name, (cx, ly) in self.cells():
                top, bottom = ly - 85, ly - 20
                if bottom < self.GRID_TOP or top > self.GRID_BOTTOM:
                    continue
                color = (70, 110, 150) if name in self.have[self.tab] else (1, 1, 1)
                img[max(self.GRID_TOP, top):min(self.GRID_BOTTOM, bottom), cx - 45:cx + 45] = color
        return img

    # input
    def grab(self):
        return self.picture(), (0, 0, 1920, 1080)

    def read(self, img):
        return self.words()

    def tap(self, key):
        self.keys.append(key)
        if key == "h":
            self.open = not self.open
            self.page = None
        return True

    def click(self, x, y):
        self.clicks.append((x, y))
        if y < 50:
            text = next((t for t, wx, wy, w, h in self.words() if wx <= x <= wx + w and wy <= y <= wy + h), "")
            if text in ("Fish", "Rods"):
                self.tab = text.lower()
                self.page = None
                self.list_top = 0
            return True
        if x < 290:
            i = (y - self.LIST_Y) // self.LIST_STEP + self.list_top
            names = self.names()
            if 0 <= i < len(names) and names[i] != "All":
                self.page = names[i]
                self.grid_top = 0
        return True

    def point(self, x, y):
        self.cursor = (x, y)
        return True

    def scroll(self, notches):
        x, y = self.cursor
        if x < 290:
            most = max(0, len(self.names()) - self.LIST_SHOWN)
            self.list_top = max(0, min(most, self.list_top - notches))
        elif self.page:
            rows = (len(self.books[self.tab][self.page]) + 3) // 4
            most = max(0, rows * self.ROW - 300)
            self.grid_top = max(0, min(most, self.grid_top - notches * 60))
        return True


def _scan(fake, kind, pages):
    ui = B.BookUI(fake.grab, fake.read, fake.tap, fake.click, fake.point, fake.scroll, sleep=lambda s: None)
    done = {}
    s = B.BookScanner(ui, kind, on_done=lambda reason, results: done.update(reason=reason, results=results))
    s.pages = {name: None for name in pages}                 # the fake book's own pages
    s.entries = {name: list(items) for name, items in pages.items()}
    s.counted = dict(s.entries)
    s.all_names = sorted({n for v in pages.values() for n in v})
    s._run_safely()
    return done


def _fake_pages():
    fish_pages = {}
    for p in P.bestiary():
        if not p.limited and (len(fish_pages) < 10 or p.name == "Ocean"):
            fish_pages[p.name] = [f.name for f in p.fish]
    return fish_pages


def test_scan_reads_every_page_and_picture():
    pages = _fake_pages()
    every = [n for v in pages.values() for n in v]
    caught = set(every[::3]) | set(pages["Ocean"][:5])
    fake = FakeBook(pages, caught, {"Moosewood": ["Flimsy Rod"]}, set())
    done = _scan(fake, "bestiary", pages)
    assert done["reason"].startswith("done"), done["reason"]
    seen = done["results"]["seen"]
    assert set(done["results"]["pages"]) == set(pages)       # needed the page list to scroll
    assert set(seen) == set(every)                            # needed the grid to scroll on big pages
    assert {n for n, on in seen.items() if on} == caught
    assert not fake.open                                      # closed the book again


def test_scan_rods_tab():
    rods = {"Moosewood": ["Carbon Rod", "Fast Rod", "Flimsy Rod", "Training Rod"], "Ocean": ["Midas Rod", "Destiny Rod"]}
    fake = FakeBook({"Moosewood": ["Anchovy"]}, set(), rods, {"Fast Rod", "Midas Rod"})
    done = _scan(fake, "rods", rods)
    assert done["reason"].startswith("done"), done["reason"]
    seen = done["results"]["seen"]
    assert {n for n, on in seen.items() if on} == {"Fast Rod", "Midas Rod"}
    assert set(seen) == {n for v in rods.values() for n in v}


def test_scan_does_nothing_when_the_book_never_opens():
    pages = _fake_pages()
    fake = FakeBook(pages, set(), {}, set())
    fake.tap = lambda key: True                                # the key does nothing
    done = _scan(fake, "bestiary", pages)
    assert "didn't open" in done["reason"]
    assert fake.clicks == []


def test_scan_stops_when_roblox_loses_focus():
    pages = _fake_pages()
    fake = FakeBook(pages, set(), {}, set())
    ui = B.BookUI(fake.grab, fake.read, fake.tap, fake.click, fake.point, fake.scroll, sleep=lambda s: None)
    calls = {"n": 0}

    def focused():
        calls["n"] += 1
        return calls["n"] < 4
    done = {}
    s = B.BookScanner(ui, "bestiary", focused=focused, on_done=lambda r, res: done.update(reason=r))
    s._run_safely()
    assert "focused" in done["reason"]


class MovedBook(FakeBook):
    """The real book may draw its title elsewhere and the page has no name in it, with a catch message on screen."""

    def words(self):
        out = []
        for text, x, y, w, h in super().words():
            if y == 66:                       # the title: centred over the grid, no page name
                if text in ("Bestiary", "Rod", "Journal"):
                    out.append((text, x + 400, 40, w, h))
                continue
            out.append((text, x, y, w, h))
        if self.open:
            x = 700
            for part in "Bestiary: New Highest Weight! Anchovy".split():
                out.append((part, x, 1000, 5 * len(part), 16))
                x += 5 * len(part) + 6
        return out


def test_scan_finds_the_list_wherever_the_title_is():
    pages = _fake_pages()
    every = [n for v in pages.values() for n in v]
    caught = set(every[::4])
    fake = MovedBook(pages, caught, {}, set())
    done = _scan(fake, "bestiary", pages)
    assert done["reason"].startswith("done"), done["reason"]
    assert set(done["results"]["pages"]) == set(pages)
    assert {n for n, on in done["results"]["seen"].items() if on} == caught


def test_no_pages_says_so_and_saves_a_picture():
    pages = _fake_pages()
    fake = FakeBook(pages, set(), {}, set())
    fake.names = lambda: ["All"]                # a list the scan can't read
    shots = []
    ui = B.BookUI(fake.grab, fake.read, fake.tap, fake.click, fake.point, fake.scroll, sleep=lambda s: None)
    done = {}
    s = B.BookScanner(ui, "bestiary", on_done=lambda r, res: done.update(reason=r),
                      on_page_shot=lambda name, img: shots.append(name))
    s._run_safely()
    assert "no Bestiary pages" in done["reason"]
    assert shots == ["no pages found"]
    assert not fake.open


def test_catch_message_is_not_the_title():
    words = [B.Word("Bestiary:", 700, 1000, 60, 16), B.Word("New", 766, 1000, 30, 16),
             B.Word("Bestiary", 306, 66, 90, 26), B.Word("[Ocean]", 402, 66, 70, 26)]
    screen = B.Screen(np.zeros((1080, 1920, 3), np.uint8), words)
    assert B.find_title(screen).text == "Bestiary [Ocean]"
