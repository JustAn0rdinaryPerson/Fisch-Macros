"""Reads the in-game Bestiary and Rod Journal and ticks off what the player already has.

How Fisch shows them (wiki screenshots "Bestiary Menu" and "Rod Journal Menu"): the Bestiary opens
with H. It has Fish and Rods tabs at the top right (Rods is the Rod Journal), Permanent Fish and Limited
Fish tabs at the top, a list of pages down the left (All, then the places A to Z), a grid of entries in
the middle with each name under its picture, a details panel on the right, and a footer such as
"100% Completed [Moosewood Island]". Things not found yet are drawn as a dark silhouette.

How the scan works, in plain words:
1. Presses the Bestiary key (H unless you changed it) and checks the word "Bestiary" or "Journal" is
   on screen. If not, nothing else happens.
2. Clicks the tab (Fish or Rods) after reading its word.
3. Goes down the page list: clicks each page name it reads, checks the page title changed, then
   reads the names in the grid. A name with a coloured picture above it is ticked as found; a name
   over a dark silhouette is marked as not found yet. It scrolls the grid until no new names show.
   If the footer says 100%, every counted entry of that page is ticked.
4. Scrolls the page list and repeats until no new pages show, then closes the Bestiary.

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
FOCUS_WAIT_S = 10.0
POLL_S = 0.2
MAX_GRID_SCROLLS = 25
MAX_LIST_SCROLLS = 40
GRID_SCROLL_NOTCHES = 3
LIST_SCROLL_NOTCHES = 3
MATCH = 0.82              # how alike an OCR'd name must be to a known name
BRIGHT_SHARE = 0.03       # share of lit pixels above a name that means "found"
LIT = 38                  # brightest colour channel at or above this = a lit (not black) pixel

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


def found_look(img: np.ndarray, box: tuple[int, int, int, int]) -> tuple[bool, float]:
    """Whether the picture in box (x, y, w, h of the window picture) is coloured (found) or a dark
    silhouette (not found yet). Returns (found, share of bright/coloured pixels)."""
    x, y, w, h = box
    H, W = img.shape[:2]
    x0, y0 = max(0, x), max(0, y)
    x1, y1 = min(W, x + w), min(H, y + h)
    if x1 - x0 < 4 or y1 - y0 < 4:
        return False, 0.0
    part = img[y0:y1, x0:x1].astype(np.int16)
    # The book's background is near black (about 4 of 255) and a silhouette is drawn in black on it;
    # a found entry's picture is lit, even a dull grey one such as the Eel (about 40 to 60).
    hi = part.max(axis=2)
    lit = hi >= LIT
    share = float(lit.mean())
    return share >= BRIGHT_SHARE, share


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
        return self._point(self.window[0] + x, self.window[1] + y) and self._scroll(notches)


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
    if not found:
        return None
    return max(found, key=lambda ph: ("[" in ph.text, ph.h))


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


@dataclass
class PageResult:
    page: str
    seen: dict[str, bool] = field(default_factory=dict)
    percent: float | None = None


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
            self.counted = dict(self.entries)
        self.all_names = sorted({n for names in self.entries.values() for n in names})
        self.names = list(self.pages)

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
            why = self.walk_pages()
        finally:
            self.close_book()
        if why:
            return why
        return f"done: read {len(self.pages_done)} pages"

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
        for ph in screen.lines:
            if norm(ph.text).startswith("permanent"):
                self.ui.click(ph.cx, ph.cy)
                self.ui.sleep(CLICK_WAIT_S)
                return

    def walk_pages(self) -> str:
        visited: set[str] = set()
        quiet = 0
        lay = None
        for _ in range(MAX_LIST_SCROLLS):
            why = self._stopped()
            if why:
                return why
            screen = self.ui.look()
            lay = layout(screen, self.names) if screen is not None else lay
            if screen is None or lay is None:
                return "the Bestiary closed or couldn't be read"
            entries = self._list_entries(screen, lay)
            if not entries and not visited:
                return self._nothing_found(screen)
            new = [(name, ph) for name, ph in entries if name not in visited]
            if not new:
                quiet += 1
                if quiet >= 2:
                    return ""
            else:
                quiet = 0
            for name, _ph in new:
                why = self._stopped()
                if why:
                    return why
                visited.add(name)
                # Read the list again: scanning a page may have moved it.
                again = self.ui.look()
                again_lay = layout(again, self.names) if again is not None else None
                if again is None or again_lay is None:
                    return "the Bestiary closed or couldn't be read"
                ph = dict(self._list_entries(again, again_lay)).get(name)
                if ph is None:
                    continue
                why = self.scan_page(name, ph)
                if why:
                    return why
            cx = lay.list_box[0] + lay.list_box[2] // 2
            cy = lay.list_box[1] + lay.list_box[3] // 2
            if not self.ui.scroll_at(cx, cy, -LIST_SCROLL_NOTCHES):
                return self._stopped() or "a scroll was refused"
            self.ui.sleep(SCROLL_WAIT_S)
        return ""

    def _list_entries(self, screen: Screen, lay: Layout) -> list[tuple[str, Phrase]]:
        return list_column(screen, self.names, lay.title)

    def _nothing_found(self, screen: Screen) -> str:
        """No page names in the list: save what the scan saw so the layout can be fixed."""
        log.info("Bestiary scan: no pages found in the list. Title %r. Words read: %s",
                 find_title(screen).text if find_title(screen) else None,
                 "; ".join(f"{ph.text!r}@{ph.x},{ph.y}" for ph in screen.lines)[:4000])
        if self.on_page_shot is not None:
            self.on_page_shot("no pages found", screen.img)
        return ("no Bestiary pages were read in the list (a picture of what it saw is in the debug "
                "screenshots folder, bestiary_scan)")

    def scan_page(self, name: str, ph: Phrase) -> str:
        if not self.ui.click(ph.cx, ph.cy):
            return self._stopped() or "a click was refused"
        self.ui.sleep(CLICK_WAIT_S)
        screen = self.ui.look()
        lay = layout(screen, self.names) if screen is not None else None
        if screen is None or lay is None:
            return "the Bestiary closed or couldn't be read"
        shown = page_match(title_page(lay.title.text), self.names) if title_page(lay.title.text) else None
        if shown is not None and shown != name:
            log.info("Bestiary scan: clicked %s but the title says %r; skipped", name, lay.title.text)
            return ""
        result = PageResult(name)
        quiet = 0
        for _ in range(MAX_GRID_SCROLLS):
            why = self._stopped()
            if why:
                return why
            if self.on_page_shot is not None:
                self.on_page_shot(name, screen.img)
            new = self._read_grid(screen, lay, result)
            if result.percent is None:
                result.percent = screen.footer()
            quiet = quiet + 1 if not new else 0
            if quiet >= 2 or (result.seen and len(result.seen) >= len(self.entries.get(name, []))):
                break
            gx, gy, gw, gh = lay.grid
            if not self.ui.scroll_at(gx + gw // 2, gy + gh // 2, -GRID_SCROLL_NOTCHES):
                return self._stopped() or "a scroll was refused"
            self.ui.sleep(SCROLL_WAIT_S)
            screen = self.ui.look()
            if screen is None:
                return "the Bestiary closed or couldn't be read"
        if result.percent is not None and result.percent >= 99.95:
            for n in self.counted.get(name, []):
                result.seen[n] = True
        self.seen.update(result.seen)
        if result.percent is not None:
            self.percents[name] = result.percent
        self.pages_done.append(name)
        found = sum(result.seen.values())
        log.info("Bestiary scan: %s: %d read, %d found%s", name, len(result.seen), found,
                 f", footer {result.percent:g}%" if result.percent is not None else "")
        self.on_progress({"page": name, "read": len(result.seen), "found": found,
                          "pages": len(self.pages_done), "total_pages": len(self.pages)})
        return ""

    def _read_grid(self, screen: Screen, lay: Layout, result: PageResult) -> int:
        names = self.entries.get(result.page, []) or self.all_names
        gx, gy, gw, gh = lay.grid
        hits: list[tuple[str, Phrase]] = []
        for ph in screen.lines:
            if not (gx <= ph.cx <= gx + gw and gy <= ph.cy <= gy + gh):
                continue
            hits.extend(split_matches(ph, names))
        if not hits:
            return 0
        xs = sorted({ph.cx for _n, ph in hits})
        gaps = [b - a for a, b in zip(xs, xs[1:]) if b - a > 20]
        col = int(np.median(gaps)) if gaps else int(gw / 4)
        new = 0
        for name, ph in hits:
            box_w = int(col * 0.7)
            box_h = int(col * 0.62)
            box = (ph.cx - box_w // 2, ph.y - box_h - max(2, ph.h // 3), box_w, box_h)
            if box[1] < gy - ph.h:
                continue            # its picture is scrolled out of sight above the grid
            found, share = found_look(screen.img, box)
            if name not in result.seen:
                new += 1
            # Once seen as found, a later blurry reading doesn't undo it.
            result.seen[name] = result.seen.get(name, False) or found
            log.debug("Bestiary scan: %s -> %s (%.3f lit)", name, "found" if found else "silhouette", share)
        return new
