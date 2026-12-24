"""Progress section: the wiki lists, the player's ticks, and the Bestiary scan against a drawn fake book."""

import numpy as np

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


class FakeBook:
    """A drawn stand-in for Fisch's Bestiary as it looked live on Dec 23 2026 (1920 x 1080): title
    "Bestiary [All]" with [Base Fish]/[Limited Fish], Fish/Rods/Companions tabs, a page list under
    "Search Locations..", and a 4-column grid under "Search Fish.." where things not found show "???"."""

    COLS = (747, 863, 980, 1097)
    ROW = 116
    GRID_TOP, GRID_BOTTOM = 335, 745
    NOTCH = 40

    def __init__(self, fish: list[str], caught: set[str], rods: list[str], owned: set[str]):
        self.books = {"fish": sorted(fish, key=str.casefold), "rods": sorted(rods, key=str.casefold)}
        self.have = {"fish": caught, "rods": owned}
        self.open = False
        self.tab = "fish"
        self.page = "Moosewood"
        self.base = False
        self.list_top = 0
        self.all_readable = False   # the All banner's white letters on a picture: the reader misses them
        self.title_page_readable = True   # the Rod Journal's yellow "[All]" wasn't read at all live
        self.wheel_works = True
        self.grid_top = 0
        self.clicks, self.cursor = [], (0, 0)
        self.title_clicks = 0
        self.wheel = 0                                       # notches that reached the game but not a list
        self.catch_message = True
        self.footer_override = None

    def pages(self):
        return ["All", "Current Location", "Regionless", "Above the Clouds", "Ancient Isle", "Ancient Archives",
                "Atlantis", "Ethereal Abyss", "Moosewood"]

    def words(self):
        out = []

        def put(text, x, y, h=16):
            for part in text.split():
                w = 6 * len(part)
                out.append((part, x, y, w, h))
                x += w + 6
        put("Bestiary", 1140, 1045)                          # the hotbar slot's label
        if self.catch_message:
            put("Bestiary: New Highest Weight! Anchovy", 700, 980)
        if not self.open:
            return out
        title = "Bestiary" if self.tab == "fish" else "Rod Journal"
        put(title, 462, 255, 30)
        if self.title_page_readable:
            put(f"[{self.page}]", 462 + 6 * len(title) + 24, 259, 22)     # yellow, beside the title
        kind = "Fish" if self.tab == "fish" else "Rods"
        put(f"[Base {kind}]", 666, 258)
        put(f"[Limited {kind}]", 785, 258)
        put("Fish", 1177, 258)
        put("Rods", 1257, 258)
        put("Companions", 1337, 258)
        put("Search Locations..", 473, 304)
        put(f"Search {kind}..", 702, 304)
        for i, name in enumerate(self.pages()[self.list_top:self.list_top + 11]):
            if name == "All" and not self.all_readable:
                continue
            put(name, 500, 343 + i * 37, 18)
        if self.page == "All":
            for name, (cx, ly) in self.cells():
                if self.GRID_TOP < ly < self.GRID_BOTTOM - 20:
                    # The game shrinks long names to fit their cell, as with "Communication Circuit".
                    shown = name if name in self.have[self.tab] else "???"
                    char = min(6.0, 100 / len(shown))
                    x = cx - int(char * len(shown) / 2)
                    for part in shown.split():
                        w = int(char * len(part))
                        out.append((part, x, ly, w, 12))
                        x += w + 4
        items = self.books[self.tab]
        pct = 100 * sum(n in self.have[self.tab] for n in items) / len(items)
        if self.footer_override is not None:
            pct = self.footer_override
        put(f"{pct:.1f}% Completed [{self.page}]", 693, 719)
        return out

    def cells(self):
        for i, name in enumerate(self.books[self.tab]):
            r, c = divmod(i, 4)
            yield name, (self.COLS[c], 426 + r * self.ROW - self.grid_top)

    def grab(self):
        img = np.full((1080, 1920, 3), 40, np.uint8)
        if self.open and self.page == "All":
            # Something that moves with the grid, so a scroll changes the picture.
            for _name, (cx, ly) in self.cells():
                if self.GRID_TOP < ly - 60 < self.GRID_BOTTOM:
                    img[max(self.GRID_TOP, ly - 80):min(self.GRID_BOTTOM, ly - 20), cx - 45:cx + 45] = (90, 120, 160)
        return img, (0, 0, 1920, 1080)

    def read(self, img):
        return self.words()

    def tap(self, key):
        if key == "h":
            self.open = not self.open
        return True

    def click(self, x, y):
        self.clicks.append((x, y))
        if 250 <= y < 290 and 660 <= x <= 770:
            self.base = True                                # the [Base ...] button
            return True
        if 250 <= y < 290 and x < 660:
            self.title_clicks += 1                          # the title or its yellow [page]: does nothing
            return True
        if x < 680 and 335 <= y < 750:                        # a banner in the page list (picture and all)
            i = (y - 335) // 37 + self.list_top
            if 0 <= i < len(self.pages()):
                self.page = self.pages()[i]
                self.grid_top = 0
            return True
        hit = [t for t, wx, wy, w, h in self.words() if wx <= x <= wx + w and wy <= y <= wy + h]
        if hit and y < 290 and hit[0] in ("Fish", "Rods"):
            self.tab = hit[0].lower()
        return True

    def point(self, x, y):
        self.cursor = (x, y)
        return True

    def scroll(self, notches):
        x, y = self.cursor
        if not self.wheel_works:
            self.wheel += notches                            # zooms the camera instead
            return True
        if x < 680:
            self.list_top = max(0, min(len(self.pages()) - 5, self.list_top - notches))
        elif self.page == "All":
            rows = (len(self.books[self.tab]) + 3) // 4
            most = max(0, rows * self.ROW - (self.GRID_BOTTOM - self.GRID_TOP) + 60)
            self.grid_top = max(0, min(most, self.grid_top - notches * self.NOTCH))
        return True


def _scan(fake, kind, **kw):
    ui = B.BookUI(fake.grab, fake.read, fake.tap, fake.click, fake.point, fake.scroll, sleep=lambda s: None)
    done = {}
    s = B.BookScanner(ui, kind, on_done=lambda reason, results: done.update(reason=reason, results=results), **kw)
    s._run_safely()
    return done


def _rods():
    return sorted({r.name for p in P.journal() if not p.limited for r in p.rods if any(c.isalpha() for c in r.name)})


def _fish():
    # Names the text reader can read (a few wiki names are only an emoji).
    return sorted({f.name for p in P.bestiary() if not p.limited for f in p.fish if any(c.isalpha() for c in f.name)})


def test_scan_reads_the_all_page():
    fish = _fish()
    caught = set(fish[::3]) | {"Anchovy"}
    fake = FakeBook(fish, caught, ["Flimsy Rod"], set())
    done = _scan(fake, "bestiary")
    assert done["reason"].startswith("done"), done["reason"]
    seen = done["results"]["seen"]
    assert set(seen) == caught and all(seen.values())
    assert fake.page == "All" and fake.base
    assert fake.title_clicks == 0                             # never the yellow [All] beside the title
    assert not fake.open                                      # closed the book again
    assert done["results"]["percents"]["All"] > 0


def test_scan_rods_tab():
    rods = sorted({r.name for p in P.journal() for r in p.rods})
    owned = {"Fast Rod", "Midas Rod", "Flimsy Rod"}
    fake = FakeBook(_fish()[:20], set(), rods, owned)
    done = _scan(fake, "rods")
    assert done["reason"].startswith("done"), done["reason"]
    assert set(done["results"]["seen"]) == owned
    assert fake.tab == "rods"


def test_scan_slows_down_if_it_scrolls_past_rows():
    fish = _fish()
    fake = FakeBook(fish, set(fish), [], set())
    fake.NOTCH = 160                                           # one notch jumps more than a whole screen
    done = _scan(fake, "bestiary")
    assert set(done["results"]["seen"]) == set(fish)


def test_scan_does_nothing_when_the_book_never_opens():
    fake = FakeBook(_fish(), set(), [], set())
    fake.catch_message = False
    fake.tap = lambda key: True                                # the key does nothing
    done = _scan(fake, "bestiary")
    assert "didn't open" in done["reason"]
    assert fake.clicks == []


def test_scan_stops_and_turns_the_wheel_back_if_scrolling_does_nothing():
    fish = _fish()
    fake = FakeBook(fish, set(fish), [], set())
    fake.wheel_works = False
    shots = []
    done = _scan(fake, "bestiary", on_page_shot=lambda name, img: shots.append(name))
    assert "didn't move" in done["reason"]
    assert fake.wheel == 0                                    # the camera zoom was undone
    assert "scroll did nothing" in shots
    assert done["results"]["seen"]                            # the first screen still counts


def test_scan_starts_on_all_when_the_book_is_already_there():
    fish = _fish()
    fake = FakeBook(fish, set(fish[:50]), [], set())
    fake.page = "All"
    done = _scan(fake, "bestiary")
    assert done["reason"].startswith("done"), done["reason"]
    assert fake.title_clicks == 0 and set(done["results"]["seen"]) == set(fish[:50])


def test_rods_scan_reads_the_page_from_the_footer():
    # Dec 23 live: "Rod Journal" was read without its "[All]", only the footer said "Completed [All]".
    fake = FakeBook(_fish(), set(), _rods(), set(_rods()[:30]))
    fake.title_page_readable = False
    fake.tab, fake.page = "rods", "All"
    shots = []
    done = _scan(fake, "rods", on_page_shot=lambda name, img: shots.append(name))
    assert done["reason"].startswith("done"), done["reason"]
    assert set(done["results"]["seen"]) == set(_rods()[:30])
    assert fake.title_clicks == 0
    assert any(n.startswith("step ") for n in shots)


def test_scan_says_when_the_game_percent_is_far_off():
    fish = _fish()
    fake = FakeBook(fish, set(fish[:200]), [], set())
    fake.footer_override = 90.0
    done = _scan(fake, "bestiary")
    assert "The game says 90%" in done["reason"], done["reason"]


def test_read_names_joins_pieces():
    words = [B.Word("Apollo's", 697, 539, 45, 14), B.Word("Sunshot", 748, 539, 44, 14),
             B.Word("Abyssal Specter", 814, 426, 75, 14), B.Word("Rod", 893, 425, 18, 14)]
    screen = B.Screen(np.zeros((1080, 1920, 3), np.uint8), words)
    s = B.BookScanner(B.BookUI(None, None, None, None, None, None), "rods")
    assert s._read_names(screen, (690, 330, 480, 380)) >= {"Apollo's Sunshot", "Abyssal Specter Rod"}


def test_nothing_read_says_so_and_saves_a_picture():
    fake = FakeBook(_fish(), set(), [], set())
    fake.pages = lambda: ["Moosewood"]                         # no All in the list
    shots = []
    done = _scan(fake, "bestiary", on_page_shot=lambda name, img: shots.append(name))
    assert "nothing could be read" in done["reason"]
    assert shots == ["nothing read"]
    assert not fake.open


def test_scan_stops_when_roblox_loses_focus():
    fake = FakeBook(_fish(), set(), [], set())
    calls = {"n": 0}

    def focused():
        calls["n"] += 1
        return calls["n"] < 6
    done = _scan(fake, "bestiary", focused=focused)
    assert "focused" in done["reason"]


def test_catch_message_is_not_the_title():
    words = [B.Word("Bestiary:", 700, 1000, 60, 16), B.Word("New", 766, 1000, 30, 16),
             B.Word("Bestiary", 1140, 1045, 48, 16),
             B.Word("Bestiary", 462, 255, 120, 30), B.Word("[All]", 590, 255, 40, 30)]
    screen = B.Screen(np.zeros((1080, 1920, 3), np.uint8), words)
    assert B.find_title(screen).text == "Bestiary [All]"


# ---------------------------------------------------------------- what to do next
def test_fish_guide(tmp_path):
    from fisch_macro.core import guide as G
    assert "night" in " ".join(G.fish_steps("The Kraken")).lower()
    assert "Shark Head" in G.fish_hint("The Kraken")
    assert G.ease("Anchovy") > G.ease("The Kraken")
    book = P.ProgressBook(tmp_path / "p.json")
    starts = G.bestiary_start(book)
    assert starts and all(s.missing for s in starts)
    assert all(not next(p for p in P.bestiary() if p.name == s.page).limited for s in starts)
    # Ticking every fish of the top page takes it off the list.
    for name in starts[0].missing:
        book.set_fish(name, True, save=False)
    assert starts[0].page not in [s.page for s in G.bestiary_start(book)]


def test_rod_guide(tmp_path):
    from fisch_macro.core import guide as G
    counted = {r.name for p in P.journal() if not p.limited for r in p.rods}
    # Nearly every rod that counts has a guide (a rod new to the journal may wait for the next wiki read,
    # and then shows "See the wiki").
    assert len(counted & set(G.rod_guides())) >= 0.9 * len(counted)
    assert G.rod_hint("No Such Rod") == "See the wiki"
    assert G.rod_hint("Midas Rod") == "Buy · 55,000 C$"
    assert any("Travelling Merchant" in line for line in G.rod_steps("Midas Rod", "Ocean"))
    assert "Level 180+" in G.rod_hint("Kraken Rod")
    book = P.ProgressBook(tmp_path / "p.json")
    first = [n for n, _h in G.rods_start(book)]
    assert first and P.MASTERLINE not in first
    assert all(G.rod_guide(n).get("source") in ("Purchasing", "Purchasable") for n in first)
    book.set_rod(first[0], True, save=False)
    assert first[0] not in [n for n, _h in G.rods_start(book)]
