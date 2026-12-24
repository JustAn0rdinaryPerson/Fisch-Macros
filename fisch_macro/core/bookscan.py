"""Reads the in-game Bestiary and Rod Journal and ticks off what the player already has.

How Fisch shows them (live game, Dec 23 2026): the Bestiary opens with H (or its hotbar slot). Its
title reads "Bestiary [All]" (Fish tab) or "Rod Journal [All]" (Rods tab), with [Base Fish]/[Limited Fish]
(or [Base Rods]/[Limited Rods]) next to it and Fish, Rods and Companions tabs at the top right. Below the
title are a "Search Locations.." box with the page list (All, Current Location, Regionless, then the places)
and a "Search Fish.." box over a grid of four columns. A fish or rod you have found shows its picture with
its name under it; one you haven't shows a dark silhouette named "???". The footer reads
"84.4% Completed [All]".

How the scan works, in plain words:
1. Presses the Bestiary key and checks "Bestiary" or "Rod Journal" is on screen. If not, nothing else happens.
2. Clicks the Fish or Rods tab and the [Base ...] tab after reading their words, then All in the page list.
3. Scrolls the All grid from top to bottom, reading every name: each name read is ticked as found.
   It stops when the grid no longer moves, then closes the Bestiary.

Like Auto Appraise, it only clicks words it has just read on screen, only while Roblox is the
focused window, and it stops at once on Stop or the emergency stop. It never buys, sells or
changes anything in the game: it only opens the book, clicks tabs and pages, and scrolls.
"""
from __future__ import annotations

import difflib
import logging
import re
import threading
import time
from dataclasses import dataclass, field
from typing import Callable

import numpy as np

from fisch_macro.core import progress as P

log = logging.getLogger("fisch_macro")

OPEN_WAIT_S = 1.0
CLICK_WAIT_S = 0.7
SCROLL_WAIT_S = 0.45
SETTLE_S = 0.12             # between looks while waiting for the grid to stop moving after a scroll
SETTLE_TRIES = 6
FOCUS_WAIT_S = 10.0
POLL_S = 0.2
GRID_SCROLL_NOTCHES = 3
HOVER_WAIT_S = 0.15         # after moving the cursor, before the wheel: Roblox must see the cursor there
NOTCH_WAIT_S = 0.03
MAX_ALL_SCROLLS = 1500
MATCH = 0.82              # how alike an OCR'd name must be to a known name

_WORD = re.compile(r"[^a-z0-9%]+")


def norm(text: str) -> str:
    return _WORD.sub("", str(text).casefold())


@dataclass
class Word:
    text: str
    x: int
    y: int
    w: int
    h: int

    @property
    def cx(self) -> int:
        return self.x + self.w // 2

    @property
    def cy(self) -> int:
        return self.y + self.h // 2


@dataclass
class Phrase:
    """Words on one line next to each other: a name, a title or a button."""
    words: list[Word]

    @property
    def text(self) -> str:
        return " ".join(w.text for w in self.words)

    @property
    def x(self) -> int:
        return min(w.x for w in self.words)

    @property
    def y(self) -> int:
        return min(w.y for w in self.words)

    @property
    def right(self) -> int:
        return max(w.x + w.w for w in self.words)

    @property
    def bottom(self) -> int:
        return max(w.y + w.h for w in self.words)

    @property
    def cx(self) -> int:
        return (self.x + self.right) // 2

    @property
    def cy(self) -> int:
        return (self.y + self.bottom) // 2

    @property
    def h(self) -> int:
        return self.bottom - self.y


def phrases(words: list[Word], gap: float = 0.9) -> list[Phrase]:
    """Joins words on the same line that are closer than `gap` x their height into phrases."""
    out: list[Phrase] = []
    for w in sorted(words, key=lambda w: (w.cy, w.x)):
        for ph in out:
            last = ph.words[-1]
            same_line = abs(last.cy - w.cy) <= max(3, 0.45 * max(last.h, w.h))
            if same_line and 0 <= w.x - (last.x + last.w) <= gap * max(last.h, w.h):
                ph.words.append(w)
                break
        else:
            out.append(Phrase([w]))
    return out


def best_match(text: str, names: list[str], cutoff: float = MATCH) -> str | None:
    """The known name this OCR text is (allowing a few misread letters), or None."""
    t = norm(text)
    if len(t) < 3:
        return None
    table = {norm(n): n for n in names}
    if t in table:
        return table[t]
    hit = difflib.get_close_matches(t, list(table), n=1, cutoff=cutoff)
    return table[hit[0]] if hit else None


def split_matches(ph: Phrase, names: list[str]) -> list[tuple[str, Phrase]]:
    """Known names in a phrase. Two names side by side can be read as one line ("Eel Flounder"), so a
    phrase that isn't one name is split into the longest runs of words that are."""
    whole = best_match(ph.text, names)
    if whole:
        return [(whole, ph)]
    out, words, i = [], ph.words, 0
    while i < len(words):
        for j in range(len(words), i, -1):
            part = Phrase(words[i:j])
            name = best_match(part.text, names)
            if name:
                out.append((name, part))
                i = j
                break
        else:
            i += 1
    return out


def page_match(text: str, names: list[str]) -> str | None:
    """A page name in the list or title ("Moosewood Island" is the page "Moosewood")."""
    hit = best_match(text, names)
    if hit:
        return hit
    t = norm(text)
    starts = [n for n in names if len(norm(n)) >= 4 and (t.startswith(norm(n)) or norm(n).startswith(t) and len(t) >= 6)]
    return max(starts, key=lambda n: len(norm(n))) if starts else None


_PCT = re.compile(r"(\d{1,3}(?:[.,]\d)?)\s*%")


def footer_percent(text: str) -> float | None:
    """The NN in "NN% Completed [...]"."""
    if "complet" not in text.casefold():
        return None
    m = _PCT.search(text)
    if not m:
        return None
    value = float(m.group(1).replace(",", "."))
    return value if 0 <= value <= 100 else None


def page_shown(screen: "Screen", title: Phrase) -> str:
    """Which page the book is on. The title's yellow "[All]" is often unreadable (on the Rod Journal it
    wasn't read at all), but the footer repeats it: "86.2% Completed [All]"."""
    if "[" in title.text:
        return title_page(title.text)
    for ph in screen.lines:
        if "complet" in ph.text.casefold() and "[" in ph.text:
            return ph.text.split("[", 1)[1].split("]", 1)[0].strip(" '\"")
    return title_page(title.text)


def title_page(text: str) -> str:
    """The page part of a title: "Bestiary [Moosewood Island]" -> "Moosewood Island"."""
    if "[" in text:
        return text.split("[", 1)[1].rstrip("] ").strip()
    return re.sub(r"^\s*(rod\s*journal|bestiary)\s*", "", text, flags=re.I).strip(" []")


@dataclass
class Screen:
    """One reading of the game window: its picture and the words on it (window pixels)."""
    img: np.ndarray
    words: list[Word]
    lines: list[Phrase] = field(default_factory=list)

    def __post_init__(self):
        self.lines = phrases(self.words)

    def find(self, word: str, region: tuple[int, int, int, int] | None = None) -> Word | None:
        want = norm(word)
        for w in self.words:
            if norm(w.text) == want and (region is None or _inside(w, region)):
                return w
        return None

    def text(self) -> str:
        return " ".join(p.text for p in self.lines)

    def footer(self) -> float | None:
        for ph in self.lines:
            if "complet" in ph.text.casefold():
                value = footer_percent(ph.text)
                if value is not None:
                    return value
        return None


def _inside(w, region) -> bool:
    x, y, rw, rh = region
    return x <= w.cx <= x + rw and y <= w.cy <= y + rh


class BookUI:
    """Talks to the game. grab() -> (picture of the game window, (x, y, w, h) of the window on screen) or None;
    read(picture) -> [(text, x, y, w, h)]; tap(key), click(x, y), point(x, y), scroll(notches) -> bool."""

    def __init__(self, grab: Callable, read: Callable, tap: Callable, click: Callable, point: Callable,
                 scroll: Callable, sleep: Callable[[float], None] = time.sleep):
        self.grab, self.read = grab, read
        self.tap, self._click, self._point, self._scroll = tap, click, point, scroll
        self.sleep = sleep
        self.window = (0, 0, 0, 0)

    def look(self) -> Screen | None:
        got = self.grab()
        if not got:
            return None
        img, self.window = got
        return Screen(img, [Word(t, x, y, w, h) for t, x, y, w, h in self.read(img)])

    def click(self, x: int, y: int) -> bool:
        return self._click(self.window[0] + x, self.window[1] + y)

    def scroll_at(self, x: int, y: int, notches: int) -> bool:
        """Puts the cursor on (x, y), waits for the game to notice it there (else the wheel zooms the
        camera instead of scrolling the list), then turns the wheel one notch at a time."""
        if not self._point(self.window[0] + x, self.window[1] + y):
            return False
        self.sleep(HOVER_WAIT_S)
        step = 1 if notches > 0 else -1
        for _ in range(abs(int(notches))):
            if not self._scroll(step):
                return False
            self.sleep(NOTCH_WAIT_S)
        return True


@dataclass
class Layout:
    """Where the parts of the open book are, worked out from the words read (window pixels)."""
    title: Phrase
    list_right: int          # the page list ends here
    grid: tuple[int, int, int, int]
    list_box: tuple[int, int, int, int]


def find_title(screen: Screen) -> Phrase | None:
    """The book's title ("Bestiary [Moosewood]" or "Rod Journal ..."). A catch message such as
    "Bestiary: New Highest Weight!" is not a title, and a title with a page name in brackets wins."""
    found = []
    for ph in screen.lines:
        t = norm(ph.text)
        if ":" in ph.text or "!" in ph.text:
            continue
        if t.startswith("bestiary") or t.startswith("rodjournal") or ("journal" in t and "[" in ph.text):
            found.append(ph)
    # The title always has its page in brackets ("[All]") and is drawn big; the hotbar slot's own
    # "Bestiary" label has neither, so a closed book isn't taken for an open one.
    usual = float(np.median([w.h for w in screen.words])) if screen.words else 0.0
    found = [ph for ph in found if "[" in ph.text or "]" in ph.text or ph.h >= 1.5 * usual]
    if not found:
        return None
    title = max(found, key=lambda ph: ("[" in ph.text, ph.h))
    if "[" not in title.text:
        # The page ("[All]") is drawn in yellow beside the title and is often read as its own phrase.
        for ph in screen.lines:
            if ph is not title and ph.text.strip().startswith("[") and abs(ph.cy - title.cy) <= title.h * 0.6 \
                    and 0 <= ph.x - title.right <= title.h * 2:
                title = Phrase(title.words + ph.words)
                break
    return title


def list_column(screen: Screen, names: list[str], title: Phrase | None = None) -> list[tuple[str, Phrase]]:
    """The page list: page names read on screen, taking the column (by left edge) that holds the most of them,
    so the list is found wherever the game draws it."""
    hits = []
    for ph in screen.lines:
        if title is not None and ph is title:
            continue
        name = page_match(ph.text, names)
        if name:
            hits.append((name, ph))
    if not hits:
        return []
    unit = max(12, int(np.median([ph.h for _n, ph in hits])))
    best: list[tuple[str, Phrase]] = []
    for _n, anchor in hits:
        col = [(n, ph) for n, ph in hits if abs(ph.x - anchor.x) <= 2 * unit]
        if len(col) > len(best):
            best = col
    out, seen = [], set()
    for n, ph in sorted(best, key=lambda h: h[1].y):
        if n not in seen:
            seen.add(n)
            out.append((n, ph))
    return out if len(out) >= 2 else []


def layout(screen: Screen, names: list[str] | None = None) -> Layout | None:
    title = find_title(screen)
    if title is None:
        return None
    H, W = screen.img.shape[:2]
    unit = max(12, title.h)                                   # the title's height sets the scale
    left = max(0, title.x - int(unit * 0.6))
    column = list_column(screen, names, title) if names else []
    if column:
        # The grid starts right of the page list, wherever the title is.
        col_right = max(ph.right for _n, ph in column)
        col_left = min(ph.x for _n, ph in column)
        if col_right < W * 0.6:
            left = col_right + int(unit * 0.5)
        else:
            column = []
    # The details panel starts at the first big gap right of the grid; take "Location:"/"From:"/"Fish Caught"
    # words if read, else 62% of the way from the list to the window's right edge, like the wiki shots.
    panel = None
    for ph in screen.lines:
        t = norm(ph.text)
        if ph.x > left + 6 * unit and (t.startswith("location") or t.startswith("from") or
                                       t.startswith("fishcaught") or t.startswith("datediscovered")):
            panel = ph.x if panel is None else min(panel, ph.x)
    right = panel - int(unit * 0.8) if panel else int(left + (W - left) * 0.62)
    top = title.bottom + int(unit * 0.6) if title.y < H * 0.3 else int(H * 0.1)
    footer_y = H
    for ph in screen.lines:
        if "complet" in ph.text.casefold() and ph.y > top:
            footer_y = min(footer_y, ph.y)
    bottom = min(H, footer_y - 2)
    grid = (left, top, max(1, right - left), max(1, bottom - top))
    if column:
        col_top = min(ph.y for _n, ph in column)
        list_box = (max(0, col_left - unit), col_top, max(1, left - col_left), max(1, bottom - col_top))
        list_right = left - int(unit * 0.5)
    else:
        list_box = (0, title.y, max(1, left - 4), max(1, H - title.y))
        list_right = left
    return Layout(title, list_right, grid, list_box)


def grid_box(screen: Screen) -> tuple[int, int, int, int] | None:
    """The grid of fish or rods: under the "Search Fish.."/"Search Rods.." box, above the
    "NN% Completed" footer, from the box's left edge to the Fish/Rods tabs' right edge (live game, Dec 23)."""
    search = None
    for ph in screen.lines:
        t = norm(ph.text)
        if t.startswith("search") and ("fish" in t or "rod" in t) and "location" not in t:
            search = ph
            break
    title = find_title(screen)
    if search is None:
        lay = layout(screen)
        return lay.grid if lay is not None else None
    H, W = screen.img.shape[:2]
    unit = max(10, search.h)
    top = search.bottom + unit // 2
    bottom = H
    for ph in screen.lines:
        if "complet" in ph.text.casefold() and ph.y > top:
            bottom = min(bottom, ph.y - 2)
    right = None
    for w in screen.words:
        if norm(w.text) in ("fish", "rods", "companions") and w.cy < search.y and (title is None or w.x > title.right):
            if norm(w.text) != "companions":
                right = max(right or 0, w.x + w.w + unit)
    if right is None:
        right = search.x + int((W - search.x) * 0.45)
    left = max(0, search.x - unit)
    if bottom == H:
        bottom = min(H, top + int((right - left) * 0.9))
    return (left, top, max(1, right - left), max(1, bottom - top))


class BookScanner:
    """Scans the Bestiary (kind "bestiary") or the Rod Journal (kind "rods") on its own thread.

    on_progress(dict) after each page; on_done(reason, results). Results: name -> found (True/False) for
    every entry it read, and page -> footer percent.
    """

    def __init__(self, ui: BookUI, kind: str, key: str = "h",
                 on_progress: Callable[[dict], None] = lambda info: None,
                 on_done: Callable[[str, dict], None] = lambda reason, results: None,
                 focused: Callable[[], bool] = lambda: True, clock: Callable[[], float] = time.monotonic,
                 on_page_shot: Callable[[str, np.ndarray], None] | None = None):
        if kind not in ("bestiary", "rods"):
            raise ValueError(kind)
        self.ui, self.kind, self.key = ui, kind, key
        self.on_progress, self.on_done, self.focused, self.clock = on_progress, on_done, focused, clock
        self.on_page_shot = on_page_shot
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self.seen: dict[str, bool] = {}
        self.percents: dict[str, float] = {}
        self.pages_done: list[str] = []
        if kind == "bestiary":
            self.pages = {p.name: p for p in P.bestiary()}
            self.entries = {p.name: [f.name for f in p.fish] for p in P.bestiary()}
            self.counted = {p.name: [f.name for f in p.counted] for p in P.bestiary()}
        else:
            self.pages = {p.name: p for p in P.journal()}
            self.entries = {p.name: [r.name for r in p.rods] for p in P.journal()}
            self.counted = {p.name: [r.name for r in p.rods] for p in P.journal() if not p.limited}
        self.all_names = sorted({n for names in self.entries.values() for n in names})
        self.names = list(self.pages)
        self.percent: float | None = None
        self.unread: set[str] = set()                   # grid text that matched no name (for the log)
        self.gap: tuple[float, float] | None = None     # (what the scan read, what the game says) when far apart

    # -- thread
    def start(self) -> None:
        self._thread = threading.Thread(target=self._run_safely, name=f"scan-{self.kind}", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()

    def join(self, timeout: float | None = None) -> None:
        if self._thread:
            self._thread.join(timeout)

    def results(self) -> dict:
        return {"seen": dict(self.seen), "percents": dict(self.percents), "pages": list(self.pages_done)}

    def _run_safely(self) -> None:
        try:
            reason = self.run()
        except Exception:  # noqa: BLE001 - say so rather than stop half way silently
            log.exception("Bestiary scan hit an error and stopped")
            reason = "it hit an error (see the log)"
        log.info("Bestiary scan (%s) stopped: %s (%d pages, %d entries read)", self.kind, reason,
                 len(self.pages_done), len(self.seen))
        self.on_done(reason, self.results())

    def _stopped(self) -> str:
        if self._stop.is_set():
            return "stopped by you"
        if not self.focused():
            return "Roblox stopped being the focused window"
        return ""

    # -- the scan
    def run(self) -> str:
        end = self.clock() + FOCUS_WAIT_S
        while not self.focused():
            if self._stop.is_set():
                return "stopped by you"
            if self.clock() >= end:
                return f"Roblox wasn't the focused window within {FOCUS_WAIT_S:.0f} s"
            self.ui.sleep(POLL_S)
        screen = self.open_book()
        if screen is None:
            return ("the Bestiary didn't open (is its key right in the settings below, and is the Windows text "
                    "reader working?)")
        try:
            if not self.pick_tab(screen):
                return f"the {'Rods' if self.kind == 'rods' else 'Fish'} tab wasn't seen in the Bestiary"
            why = self.walk_all()
        finally:
            self.close_book()
        if why:
            return why
        done = f"done: found {len(self.seen)} by name"
        if self.gap:
            mine, game = self.gap
            done += (f". The game says {game:g}% but the scan read {mine:.1f}%, so some names were probably misread "
                     f"or skipped; tick those by hand, and the scan's pictures are in the bestiary_scan folder")
        return done

    def open_book(self) -> Screen | None:
        screen = self.ui.look()
        if screen is not None and find_title(screen) is not None:
            return screen
        if not self.ui.tap(self.key):
            return None
        for _ in range(4):
            self.ui.sleep(OPEN_WAIT_S / 2)
            screen = self.ui.look()
            if screen is not None and find_title(screen) is not None:
                return screen
        return None

    def close_book(self) -> None:
        screen = self.ui.look()
        if screen is not None and find_title(screen) is not None and self.focused():
            self.ui.tap(self.key)
            self.ui.sleep(OPEN_WAIT_S / 2)

    def pick_tab(self, screen: Screen) -> bool:
        want = "rods" if self.kind == "rods" else "fish"
        title = find_title(screen)
        if title is not None and (norm(title.text).startswith("rodjournal") == (self.kind == "rods")):
            if self.kind == "bestiary":
                self._press_permanent(screen)
            return True
        word = self._tab_word(screen, want)
        if word is None or not self.ui.click(word.cx, word.cy):
            return False
        self.ui.sleep(CLICK_WAIT_S)
        screen = self.ui.look()
        title = find_title(screen) if screen is not None else None
        ok = title is not None and (norm(title.text).startswith("rodjournal") == (self.kind == "rods"))
        if ok and self.kind == "bestiary":
            self._press_permanent(screen)
        return ok

    @staticmethod
    def _tab_word(screen: Screen, want: str) -> Word | None:
        """The Fish/Rods tab: the word alone, in the top part of the window, right of the title."""
        title = find_title(screen)
        H, W = screen.img.shape[:2]
        best = None
        for w in screen.words:
            if norm(w.text) != want or w.cy > H * 0.5:
                continue
            if title is not None and w.cy > title.cy:
                continue
            if best is None or w.x > best.x:
                best = w
        return best

    def _press_permanent(self, screen: Screen) -> None:
        """The [Base Fish] / [Base Rods] tab (older versions: Permanent Fish): only entries that count."""
        for ph in screen.lines:
            t = norm(ph.text)
            if t.startswith("permanent") or t.startswith("basefish") or t.startswith("baserods"):
                self.ui.click(ph.cx, ph.cy)
                self.ui.sleep(CLICK_WAIT_S)
                return

    def walk_all(self) -> str:
        """Opens the All page and scrolls its grid from top to bottom. A name under a picture means the
        fish or rod has been found; ones not found yet show "???" and so are never read as found."""
        screen = self.ui.look()
        if screen is None or find_title(screen) is None:
            return "the Bestiary closed or couldn't be read"
        why = self._open_all(screen)
        if why:
            return why
        screen = self.ui.look()
        grid = grid_box(screen) if screen is not None else None
        if screen is None or grid is None:
            return "the Bestiary closed or couldn't be read"
        gx, gy, gw, gh = grid
        cx, cy = gx + gw // 2, gy + gh // 2
        notches = GRID_SCROLL_NOTCHES
        before: set[str] = set()
        last_crop = None
        still = 0
        moved = False
        for step in range(MAX_ALL_SCROLLS):
            why = self._stopped()
            if why:
                return why
            screen = self._settled(grid, last_crop)
            if screen is None or find_title(screen) is None:
                return "the Bestiary closed or couldn't be read"
            if step == 0 and self.on_page_shot is not None:
                self.on_page_shot("All", screen.img)
            if self.on_page_shot is not None:
                self.on_page_shot(f"step {step:03d}", screen.img[gy:gy + gh, gx:gx + gw])
            now = self._read_names(screen, grid)
            if self.percent is None:
                self.percent = screen.footer()
            crop = screen.img[gy:gy + gh, gx:gx + gw]
            same = last_crop is not None and crop.shape == last_crop.shape and \
                float(np.mean(np.abs(crop.astype(np.int16) - last_crop.astype(np.int16)))) < 1.5
            if same and not moved:
                # The very first scroll changed nothing in the grid: the wheel went somewhere else (it
                # may have zoomed the camera). Turn it back and stop rather than keep scrolling blind.
                self.ui.scroll_at(cx, cy, notches)
                for name in now:
                    self.seen[name] = True
                if self.on_page_shot is not None:
                    self.on_page_shot("scroll did nothing", screen.img)
                return ("scrolling didn't move the list (the mouse wheel didn't reach the Bestiary; it was turned "
                        "back). Only the first screen was read")
            if last_crop is not None and not same:
                moved = True
            if before and now and not (before & now) and notches > 1:
                # Scrolled past some rows: go back a little and scroll less from now on.
                notches -= 1
                self.ui.scroll_at(cx, cy, 1)
                self.ui.sleep(SCROLL_WAIT_S)
                last_crop = None
                continue
            for name in now:
                self.seen[name] = True
            before = now or before
            if same:
                still += 1
                if still >= 2:
                    break                       # the grid stopped moving: this is the bottom
            else:
                still = 0
            last_crop = crop
            self.on_progress({"page": "All", "read": len(self.seen), "found": len(self.seen),
                              "pages": 0, "total_pages": 1})
            if not self.ui.scroll_at(cx, cy, -notches):
                return self._stopped() or "a scroll was refused"
            self.ui.sleep(SCROLL_WAIT_S)
        self.pages_done.append("All")
        if self.percent is not None:
            self.percents["All"] = self.percent
        counted = {n for names in self.counted.values() for n in names}
        have = len(counted & set(self.seen))
        mine = 100 * have / max(1, len(counted))
        log.info("Bestiary scan (%s): %d found by name (%d of %d that count = %.1f%%); the game says %s",
                 self.kind, len(self.seen), have, len(counted), mine,
                 f"{self.percent:g}%" if self.percent is not None else "nothing")
        if self.unread:
            log.info("Bestiary scan: %d bits of text in the grid matched no name: %s", len(self.unread),
                     "; ".join(sorted(self.unread))[:3000])
        if not self.seen:
            return self._nothing_found(screen)
        if self.percent is not None and self.percent - mine > 2:
            self.gap = (mine, self.percent)
        return ""

    def _settled(self, grid: tuple[int, int, int, int], last_crop) -> Screen | None:
        """A reading taken once the grid has stopped moving: the game scrolls smoothly, and names read
        mid-scroll come out blurred and match nothing."""
        gx, gy, gw, gh = grid
        screen = self.ui.look()
        prev = None
        for _ in range(SETTLE_TRIES):
            if screen is None:
                return None
            crop = screen.img[gy:gy + gh, gx:gx + gw]
            if prev is not None and crop.shape == prev.shape and \
                    float(np.mean(np.abs(crop.astype(np.int16) - prev.astype(np.int16)))) < 1.0:
                break
            if last_crop is None and prev is None:
                break                       # first look on a page that hasn't been scrolled
            prev = crop
            self.ui.sleep(SETTLE_S)
            screen = self.ui.look()
        return screen

    def _open_all(self, screen: Screen) -> str:
        """Clicks the All banner at the top of the page list and checks the title says [All]. The banner's
        white letters on a picture are often unreadable, so it may be found as the row above "Current
        Location". The yellow "[All]" beside the title is never clicked."""
        title = find_title(screen)
        if title is None:
            return "the Bestiary closed or couldn't be read"
        if norm(page_shown(screen, title)) == "all":
            return ""
        target = self._all_banner(screen, title)
        if target is None:
            return self._nothing_found(screen)
        if not self.ui.click(*target):
            return self._stopped() or "a click was refused"
        self.ui.sleep(CLICK_WAIT_S)
        screen = self.ui.look()
        title = find_title(screen) if screen is not None else None
        if title is not None and norm(page_shown(screen, title)) == "all":
            return ""
        if screen is not None:
            return self._nothing_found(screen)
        return "the Bestiary closed or couldn't be read"

    @staticmethod
    def _all_banner(screen: Screen, title: Phrase) -> tuple[int, int] | None:
        grid = grid_box(screen)
        limit = grid[0] if grid else int(screen.img.shape[1] * 0.4)
        top = title.bottom
        for ph in screen.lines:
            t = norm(ph.text)
            if t.startswith("search") and "location" in t:
                top = max(top, ph.bottom)
        in_list = [ph for ph in screen.lines if ph.right < limit and ph.y > top and "[" not in ph.text]
        alls = [ph for ph in in_list if norm(ph.text) == "all"]
        if alls:
            ph = min(alls, key=lambda p: p.y)
            return ph.cx, ph.cy
        current = next((ph for ph in in_list if norm(ph.text).startswith("current")), None)
        if current is None:
            return None
        # "Current Location" may be read as two pieces ("Current", "Location"): take the row's middle.
        row = [ph for ph in in_list if abs(ph.cy - current.cy) <= current.h]
        cx = (min(ph.x for ph in row) + max(ph.right for ph in row)) // 2
        below = sorted((ph for ph in in_list if ph.cy > current.cy + current.h), key=lambda p: p.cy)
        gap = (below[0].cy - current.cy) if below else int(current.h * 2.2)
        y = current.cy - gap
        return (cx, y) if y > top else None

    def _read_names(self, screen: Screen, grid: tuple[int, int, int, int]) -> set[str]:
        """Names in the grid. A name can be read in pieces ("Apollo's" "Sunshot"), so a piece that is no
        name is tried together with the next piece on its row."""
        gx, gy, gw, gh = grid
        inside = [ph for ph in screen.lines if gx <= ph.cx <= gx + gw and gy <= ph.cy <= gy + gh]
        inside.sort(key=lambda ph: (ph.cy // 8, ph.x))
        out: set[str] = set()
        used: set[int] = set()
        for i, ph in enumerate(inside):
            if i in used:
                continue
            hits = split_matches(ph, self.all_names)
            if not hits:
                for j in range(i + 1, len(inside)):
                    nxt = inside[j]
                    if j in used or abs(nxt.cy - ph.cy) > max(ph.h, nxt.h) * 0.6:
                        continue
                    if 0 <= nxt.x - ph.right <= max(ph.h, nxt.h) * 2:
                        joined = split_matches(Phrase(ph.words + nxt.words), self.all_names)
                        if joined:
                            hits = joined
                            used.add(j)
                        break
            for name, _part in hits:
                out.add(name)
            if not hits and len(norm(ph.text)) >= 3 and "?" not in ph.text and "complet" not in ph.text.casefold():
                self.unread.add(ph.text.strip())
        return out

    def _nothing_found(self, screen: Screen) -> str:
        """Nothing could be read: save what the scan saw so the layout can be fixed."""
        title = find_title(screen)
        log.info("Bestiary scan: nothing read. Title %r. Words read: %s", title.text if title else None,
                 "; ".join(f"{ph.text!r}@{ph.x},{ph.y}" for ph in screen.lines)[:4000])
        if self.on_page_shot is not None:
            self.on_page_shot("nothing read", screen.img)
        return ("nothing could be read in the Bestiary (a picture of what it saw is in the debug screenshots "
                "folder, bestiary_scan)")
