"""Server event alerts: reads the event banner at the top middle of the game screen.

When something happens in the server (a Megalodon Hunt, a Strange Whirlpool,
an admin event...) Fisch shows a line of white, outlined text near the top
middle of the screen for a few seconds. The watcher here looks only at that
strip, on its own low-priority thread, so it never slows the fishing loop:

* It grabs the small banner strip about every 1.5 s (a few milliseconds of work).
* A cheap pixel check decides whether outlined text is there at all, and
  whether it changed since the last read. Only then is the text read with the
  OCR built into Windows (the same reader as fish names, see catchinfo.py).
* While the macro is casting or reeling it never reads text: it keeps the last
  banner it saw and reads it once the timing-critical part is over.

Everything happens on this PC. Nothing here connects to the internet.
"""
from __future__ import annotations

import difflib
import json
import logging
import re
import sys
import threading
import time
from dataclasses import dataclass
from functools import lru_cache
from typing import Callable

import numpy as np

from fisch_macro.paths import resource_dir

log = logging.getLogger("fisch_macro")

# Where the banner shows at 1920 x 1080 (x, y, w, h), centered on the game. It starts just under the
# compass and the Shop / Menu / Aquariums buttons, and a few messages can stack under each other.
BANNER_BOX = (400, 48, 1120, 190)

OTHER = "other"     # the "a banner the app does not know" pseudo event


@dataclass(frozen=True)
class EventType:
    id: str
    name: str
    group: str
    phrases: tuple[str, ...]


@dataclass(frozen=True)
class Detected:
    """One recognized banner line."""
    event: str          # an EventType id, or OTHER
    name: str           # the event's display name
    text: str           # the banner text as read


@lru_cache(maxsize=1)
def _data() -> dict:
    return json.loads((resource_dir() / "data" / "events.json").read_text(encoding="utf-8"))


@lru_cache(maxsize=1)
def catalog() -> tuple[EventType, ...]:
    return tuple(EventType(e["id"], e["name"], e["group"], tuple(e["phrases"])) for e in _data()["events"])


def groups() -> list[tuple[str, str]]:
    """(group id, title) in display order."""
    return [tuple(g) for g in _data()["groups"]]


def ids() -> list[str]:
    return [e.id for e in catalog()]


def by_id(event_id: str) -> EventType | None:
    for e in catalog():
        if e.id == event_id:
            return e
    return None


def name_of(event_id: str) -> str:
    if event_id == OTHER:
        return "Other banner"
    e = by_id(event_id)
    return e.name if e else event_id


# ----------------------------------------------------------------- matching
_NON_WORD = re.compile(r"[^a-z0-9 ]+")
_SPACES = re.compile(r"\s+")


def normalize(text: str) -> str:
    """Lower case letters and digits with single spaces, so OCR punctuation and spacing do not matter."""
    text = (text or "").lower().replace("’", "'").replace("'", "")
    return _SPACES.sub(" ", _NON_WORD.sub(" ", text)).strip()


def _contains(norm: str, phrase: str) -> bool:
    """True when the phrase is in the text, allowing a letter or two misread by OCR in longer phrases."""
    if phrase in norm:
        return True
    if len(phrase) < 10:
        return False
    words = norm.split()
    n = len(phrase.split())
    for i in range(max(1, len(words) - n + 1)):
        window = " ".join(words[i:i + n])
        if abs(len(window) - len(phrase)) <= 3 and difflib.SequenceMatcher(None, window, phrase).ratio() >= 0.88:
            return True
    return False


def _ended(norm: str) -> bool:
    return any(w in norm for w in _data()["ended_words"])


def split_lines(text: str) -> list[str]:
    """OCR gives one string per line; long banners can be read as one run, which still matches fine."""
    return [t.strip() for t in (text or "").split("\n") if t.strip()]


def match(text: str) -> list[Detected]:
    """The events named in banner text. Lines that say an event ended ("got away", "vanishes") are skipped.

    A line no event matches comes back as OTHER, so users can be told about banners the app does not know yet.
    """
    found: list[Detected] = []
    seen: set[str] = set()
    for line in split_lines(text):
        norm = normalize(line)
        if len(norm) < 6 or _ended(norm):
            continue
        hit = False
        for e in catalog():
            if any(_contains(norm, p) for p in e.phrases):
                hit = True
                if e.id not in seen:
                    seen.add(e.id)
                    found.append(Detected(e.id, e.name, line))
        if not hit and _looks_like_banner(norm) and OTHER not in seen:
            seen.add(OTHER)
            found.append(Detected(OTHER, name_of(OTHER), line))
    return found


def _looks_like_banner(norm: str) -> bool:
    """A real sentence, not stray letters from the scenery: three or more words, mostly real letters."""
    words = [w for w in norm.split() if len(w) >= 2]
    return len(words) >= 3 and sum(len(w) for w in words) >= 12


# ------------------------------------------------------------------ pixels
def banner_region(region: list[int], scale: float) -> list[int]:
    """The screen area to watch, given the watched game region and its scale."""
    x, y, w, h = BANNER_BOX
    gx, gy, gw, gh = region
    cx = gx + gw / 2
    return [int(cx - w * scale / 2), int(gy + y * scale), int(w * scale), int(h * scale)]


def text_mask(img: np.ndarray) -> np.ndarray:
    """Pixels that look like banner text: bright, right next to a dark outline. Drops bright sky and snow."""
    import cv2
    b, g, r = cv2.split(np.ascontiguousarray(img[:, :, :3]))
    hi = cv2.max(cv2.max(b, g), r)
    bright = hi >= 150
    outline = cv2.dilate((hi < 90).astype(np.uint8), np.ones((5, 5), np.uint8)) > 0
    return bright & outline


def signature(mask: np.ndarray) -> np.ndarray:
    """A tiny picture of where the text is, to tell a new banner from the same one still showing."""
    import cv2
    small = cv2.resize(mask.astype(np.float32), (56, 10), interpolation=cv2.INTER_AREA)
    return small > 0.04


def has_text(mask: np.ndarray, scale: float = 1.0) -> bool:
    """A line of writing: many text pixels spread along at least ten rows. Sparkles and glowing scenery
    leave scattered specks (under 35 in any row in real test shots), a short banner has 60 or more."""
    if int(mask.sum()) < 1200 * scale * scale:
        return False
    rows = mask.sum(axis=1)
    return int((rows >= 45 * scale).sum()) >= 10 * scale


def changed(a: np.ndarray | None, b: np.ndarray) -> bool:
    if a is None or a.shape != b.shape:
        return True
    return int((a != b).sum()) > max(6, int(b.sum()) // 5)


# ------------------------------------------------------------------ watcher
@dataclass
class WatchOptions:
    interval_s: float = 1.5
    picked: frozenset[str] = frozenset()
    other: bool = False
    cooldown_s: float = 300.0


class EventWatcher:
    """Reads the banner on a background thread and calls `on_event(Detected)` for picked events.

    `region` returns (game region, scale) or None when the game is not on screen. `busy` returns True while
    the fishing loop is in a timing-critical step. `grabber` and `reader` factories run on the watcher thread,
    so tests can pass fakes and real runs get their own screen grabber and OCR engine.
    """

    def __init__(self, on_event: Callable[[Detected], None], region: Callable[[], tuple[list[int], float] | None],
                 busy: Callable[[], bool], options: WatchOptions,
                 grabber_factory: Callable[[], object] | None = None,
                 reader_factory: Callable[[], object] | None = None,
                 clock: Callable[[], float] = time.monotonic):
        self.on_event = on_event
        self.region = region
        self.busy = busy
        self.options = options
        self._grabber_factory = grabber_factory
        self._reader_factory = reader_factory
        self._clock = clock
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self._last_sig: np.ndarray | None = None
        self._pending: tuple[np.ndarray, float] | None = None   # a banner seen while busy, read later
        self._last_alert: dict[str, float] = {}
        self._reader = None
        self.reads = 0          # how many times OCR ran (for tests and the debug log)

    # -------------------------------------------------------------- control
    @property
    def running(self) -> bool:
        return self._thread is not None and self._thread.is_alive()

    def start(self) -> None:
        if self.running:
            return
        self._stop.clear()
        self._thread = threading.Thread(target=self._run, name="event-alerts", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        t = self._thread
        if t and t.is_alive() and t is not threading.current_thread():
            t.join(timeout=3)
        self._thread = None

    # ---------------------------------------------------------------- loop
    def _run(self) -> None:
        _lower_thread_priority()
        grabber = None
        try:
            if self._grabber_factory is not None:
                grabber = self._grabber_factory()
            else:
                from fisch_macro.core.capture import Grabber
                grabber = Grabber()
            while not self._stop.is_set():
                started = self._clock()
                try:
                    self.step(grabber)
                except Exception as exc:  # noqa: BLE001 - an alert problem must never stop the app
                    log.debug("Event alerts: %s", exc)
                spent = self._clock() - started
                self._stop.wait(max(0.25, self.options.interval_s - spent))
        except Exception as exc:  # noqa: BLE001
            log.warning("Event alerts stopped: %s", exc)
        finally:
            if grabber is not None and hasattr(grabber, "close"):
                try:
                    grabber.close()
                except Exception:  # noqa: BLE001
                    pass

    def step(self, grabber) -> list[Detected]:
        """One look at the banner. Returns the alerts it raised (also sent to on_event)."""
        where = self.region()
        if where is None:
            return []
        region, scale = where
        busy = self.busy()
        if busy and self._pending is not None:
            return []           # already holding a banner to read later; leave the CPU to fishing
        img = grabber.grab(banner_region(region, scale))
        mask = text_mask(img)
        if not has_text(mask, scale):
            self._last_sig = None
            if not busy and self._pending is not None:
                return self._read_pending()
            return []
        sig = signature(mask)
        if not changed(self._last_sig, sig):
            return [] if busy or self._pending is None else self._read_pending()
        self._last_sig = sig
        if busy:
            self._pending = (np.array(img, copy=True), scale)
            return []
        self._pending = None
        return self._read(img)

    def _read_pending(self) -> list[Detected]:
        img, _scale = self._pending
        self._pending = None
        return self._read(img)

    def _read(self, img: np.ndarray) -> list[Detected]:
        if self._reader is None:
            if self._reader_factory is not None:
                self._reader = self._reader_factory()
            else:
                from fisch_macro.core.catchinfo import Reader
                self._reader = Reader()
        if not getattr(self._reader, "available", False):
            return []
        self.reads += 1
        text = self._reader.read(img, "\n")
        if text:
            log.debug("Event banner read: %s", text)
        out = []
        now = self._clock()
        for d in match(text):
            if d.event == OTHER and not self.options.other:
                continue
            if d.event != OTHER and d.event not in self.options.picked:
                continue
            last = self._last_alert.get(d.event)
            if last is not None and now - last < self.options.cooldown_s:
                continue
            self._last_alert[d.event] = now
            out.append(d)
            self.on_event(d)
        return out


def _lower_thread_priority() -> None:
    """Let Windows run the fishing thread and the game first."""
    if sys.platform != "win32":
        return
    try:
        import ctypes
        k32 = ctypes.windll.kernel32
        k32.SetThreadPriority(k32.GetCurrentThread(), -2)   # THREAD_PRIORITY_LOWEST
    except Exception:  # noqa: BLE001
        pass
