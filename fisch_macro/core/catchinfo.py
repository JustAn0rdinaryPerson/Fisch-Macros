"""Reads the fish's name and weight from the catch message after a catch.

The game writes "You just caught a <mutation> <fish> at <weight>kg! (n/m)" in the lower
middle of the screen for a few seconds. Older versions showed it the moment the reel ended,
in white with a dark outline. Since Dec 2026 a big reveal plays in the middle of the screen
first ("Good!", the mutation, "A <fish>!") and the line at the bottom can come several seconds
later, with no outline and the mutation in its own color (dark purple for Prismize). So the
line is watched for a while in the background (CatchNamer) while fishing goes on.

The text is read with the OCR engine built into Windows 10 and 11 (Windows.Media.Ocr), which
runs on this PC with no network and no extra download. On other systems, or if the Windows OCR
language pack is missing, reading names is simply skipped. Misread letters are fixed against
the wiki's fish and mutation names (worth.identify).
"""
from __future__ import annotations

import logging
import re
import threading
import time
from dataclasses import dataclass, field

import numpy as np

log = logging.getLogger("fisch_macro")

# Where the message shows at 1920 x 1080 (x, y, w, h); scaled for other sizes. It is centered,
# and moves up a line when a "Received ..." line shows under it, so the box is tall.
MESSAGE_BOX = (360, 760, 1200, 200)
# The big reveal in the middle of the screen: a word like "Good!", the mutation, then "A <fish>!".
REVEAL_BOX = (420, 150, 1080, 320)

_CAUGHT = re.compile(r"caught\s+an?\s+(?P<name>.+?)\s+at\s+(?P<kg>[\d.,]+)\s*k\s*g", re.IGNORECASE)
_SPACES = re.compile(r"\s+")


@dataclass
class CatchInfo:
    name: str
    kg: float | None

    @property
    def key(self) -> str:
        """Tells one catch message from the next, so a message still up from the last fish isn't read twice."""
        return f"{self.name.casefold()}|{self.kg}"


_REVEAL_FISH = re.compile(r"^\W*an?\s+(?P<name>[^!]*?[A-Za-z]{3}[^!]*?)\s*(?:!.{0,3})?$", re.IGNORECASE)
# Words the reveal shows above the fish that are about how you did, not the fish.
_REVEAL_PRAISE = {"good", "great", "perfect", "nice", "amazing", "awesome", "excellent", "incredible"}


def parse_reveal(text: str) -> list[str]:
    """The fish from the big reveal, with the mutation line above it put in front: lines
    "Good!", "Prismize", "A Pearl-Plated Pleco!" -> ["Prismize Pearl-Plated Pleco"]. Every line that
    could be the fish line gives one guess, best first; [] if none."""
    out = []
    lines = [ln.strip() for ln in re.split(r"[\n|]", text or "") if ln.strip()]
    for i, line in enumerate(lines):
        m = _REVEAL_FISH.match(line)
        if not m:
            continue
        name = re.sub(r"[^\w '\-().]", "", m.group("name")).strip()
        if not name:
            continue
        front = []
        for above in reversed(lines[max(0, i - 2):i]):
            word = re.sub(r"[^\w '\-]", "", above).strip()
            if (not re.fullmatch(r"[A-Za-z][A-Za-z' \-]{2,29}", word) or word.casefold() in _REVEAL_PRAISE):
                break
            front.insert(0, word)
        out.append(" ".join(front + [name]))
    return out


_KG = re.compile(r"(?P<kg>\d[\d,]*(?:[.,:°-]\d+)?)\s*k\s*[g9qeah]", re.IGNORECASE)


def parse_loose(text: str) -> CatchInfo | None:
    """For OCR that ran words together or misread "caught" ("Noujustcauehta Quartzfin Queenfishta32°4kg"):
    the weight is the number before "kg", the name is what comes before it, after the last thing that
    looks like "caught a". The name still has to be fixed against the fish list (worth.identify)."""
    text = _SPACES.sub(" ", text or "")
    m = None
    for m in _KG.finditer(text):
        break
    if m is None:
        return None
    before = text[:m.start()]
    cut = 0
    for c in re.finditer(r"[cg][ao]?u?[gqe]?h?t\s?an?(?=[\s'’.,A-Z])", before, re.IGNORECASE):
        cut = c.end()
    name = before[cut:].strip()
    name = re.sub(r"[\s.]+at\W*$", "", name)          # the "at" before the weight
    name = re.sub(r"[^\w '\-()]", " ", name)
    name = _SPACES.sub(" ", name).strip()[:60]
    if len(name) < 3:
        return None
    kg_text = re.sub(r"[:°-]", ".", m.group("kg")).replace(",", "")
    try:
        kg = float(kg_text.strip("."))
    except ValueError:
        kg = None
    return CatchInfo(name, kg)


def parse(text: str) -> CatchInfo | None:
    """Finds the fish in the catch message text. Tolerates line breaks and spacing from OCR."""
    text = _SPACES.sub(" ", text or "")
    # Rods that catch extra fish stack several lines ("Extra! You just caught a ...", "Duplicate! ...")
    # with the real catch at the bottom. Read each line on its own, the last first: matched across
    # lines, a name ran on into the next one ("Mistletoe Mullet at 1.8 (1/25). just caught a Noxious").
    m = None
    for seg in reversed(re.split(r"(?i)(?=\bcaught\s+an?\s)", text)):
        m = _CAUGHT.search(seg)
        if m and not re.search(r"(?i)\bcaught\b|\bat\s+\d", m.group("name")):
            break
        m = None
    if not m:
        return parse_loose(text)
    name = m.group("name").strip(" .,!:;\"'")
    name = re.sub(r"[^\w '\-().]", "", name).strip()[:60]
    if not name:
        return None
    kg_text = m.group("kg").replace(",", "")
    try:
        kg = float(kg_text.strip("."))
    except ValueError:
        kg = None
    return CatchInfo(name, kg)


def message_region(region: list[int], scale: float) -> list[int]:
    """The screen area to read, given the watched game region and its scale."""
    return _box(MESSAGE_BOX, region, scale)


def reveal_region(region: list[int], scale: float) -> list[int]:
    """Where the big catch reveal shows, given the watched game region and its scale."""
    return _box(REVEAL_BOX, region, scale)


def _box(box: tuple[int, int, int, int], region: list[int], scale: float) -> list[int]:
    x, y, w, h = box
    gx, gy, gw, gh = region
    cx = gx + gw / 2
    return [int(cx - w * scale / 2), int(gy + y * scale), int(w * scale), int(h * scale)]


def text_line(img: np.ndarray, scale: float = 1.0) -> np.ndarray:
    """The strip of the picture holding the line of white writing ("You just caught a ... at ...kg!"),
    a little taller than the letters. Cutting the busy scene above and below away makes OCR far
    more reliable. The whole picture when no such line is found."""
    px = np.ascontiguousarray(img[:, :, :3]).astype(np.int16)
    lo, hi = px.min(axis=2), px.max(axis=2)
    white = (lo >= 205) & (hi - lo <= 40)
    # Writing is thin strokes: a text row crosses from white to not-white many times, a bright blob
    # (a glow, a white fish, snow) only a few.
    rows = np.abs(np.diff(white.astype(np.int8), axis=1)).sum(axis=1)
    on = rows >= 16
    best, a = None, None
    for y in range(len(on) + 1):
        if y < len(on) and on[y]:
            a = y if a is None else a
            continue
        if a is not None:
            z, a0 = y, a
            a = None
            if not 6 * scale <= z - a0 <= 45 * scale:
                continue
            ink = int(rows[a0:z].sum())
            if best is None or ink > best[0]:
                best = (ink, a0, z)
    if best is None:
        return img
    pad = int(8 * scale)
    y0, y1 = max(0, best[1] - pad), best[2] + pad
    # Left and right, the white "You just caught a" and "at ...kg! (n/m)" bracket the line.
    cols = np.flatnonzero(white[best[1]:best[2]].sum(axis=0) >= 2)
    if len(cols) >= 10:
        x0, x1 = int(np.percentile(cols, 1)), int(np.percentile(cols, 99))
        pad = int(24 * scale)
        return img[y0:y1, max(0, x0 - pad): x1 + pad]
    return img[y0:y1]


def prepare_plain(img: np.ndarray) -> np.ndarray:
    """For writing with no outline: the picture as it is, made larger and gray. Windows OCR copes
    with the scene behind it once it is cut down to the one line."""
    import cv2
    gray = cv2.cvtColor(np.ascontiguousarray(img[:, :, :3]), cv2.COLOR_BGR2GRAY)
    return cv2.resize(gray, None, fx=2, fy=2, interpolation=cv2.INTER_CUBIC)


def prepare(img: np.ndarray) -> np.ndarray:
    """Makes the white-on-anything message text easier to read: dark text on white, upscaled."""
    import cv2
    b, g, r = cv2.split(np.ascontiguousarray(img[:, :, :3]))
    hi = cv2.max(cv2.max(b, g), r)
    # The message is white, with the fish's name in light blue, and every letter has a dark outline.
    # Keeping only bright pixels right next to dark ones drops bright snow, sky and water behind it.
    bright = hi >= 150
    outline = cv2.dilate((hi < 90).astype(np.uint8), np.ones((7, 7), np.uint8)) > 0
    text = (bright & outline).astype(np.uint8) * 255
    out = 255 - text
    return cv2.resize(out, None, fx=2, fy=2, interpolation=cv2.INTER_NEAREST)


class Reader:
    """Windows OCR, created once. `available` is False when it cannot be used here."""

    def __init__(self):
        self.available = False
        self._engine = None
        self._warned = False
        try:
            from winrt.windows.media.ocr import OcrEngine
            self._engine = OcrEngine.try_create_from_user_profile_languages()
            self.available = self._engine is not None
            if not self.available:
                log.info("Fish names: Windows OCR has no language installed, so names are not read.")
        except Exception as exc:  # noqa: BLE001 - not Windows, or the package is missing
            log.debug("Fish names: Windows OCR is not available (%s)", exc)

    def read(self, img: np.ndarray, sep: str = " ", how: str = "outline") -> str:
        """The text in the picture, lines joined by `sep`. how: "outline" keeps only outlined
        writing (prepare), "plain" reads the picture as it is (prepare_plain)."""
        if not self.available:
            return ""
        try:
            import asyncio

            from winrt.windows.graphics.imaging import BitmapPixelFormat, SoftwareBitmap
            from winrt.windows.storage.streams import DataWriter
            gray = prepare(img) if how == "outline" else prepare_plain(img)
            h, w = gray.shape
            bgra = np.dstack([gray, gray, gray, np.full_like(gray, 255)]).tobytes()
            writer = DataWriter()
            writer.write_bytes(bgra)
            bitmap = SoftwareBitmap.create_copy_from_buffer(writer.detach_buffer(), BitmapPixelFormat.BGRA8, w, h)

            async def run():
                return await self._engine.recognize_async(bitmap)

            result = asyncio.run(run())
            return sep.join(line.text for line in result.lines)
        except Exception as exc:  # noqa: BLE001 - never let reading a name break fishing
            (log.debug if self._warned else log.warning)("Fish names: reading the catch message failed (%s)", exc)
            self._warned = True
            return ""


    def words(self, img: np.ndarray) -> list[tuple[str, int, int, int, int]]:
        """Every word in the picture as it is, with where it is: (text, x, y, w, h) in the picture's
        own pixels. [] when OCR isn't available or fails."""
        if not self.available:
            return []
        try:
            import asyncio

            from winrt.windows.graphics.imaging import BitmapPixelFormat, SoftwareBitmap
            from winrt.windows.storage.streams import DataWriter
            gray = prepare_plain(img)                       # twice the size
            h, w = gray.shape
            bgra = np.dstack([gray, gray, gray, np.full_like(gray, 255)]).tobytes()
            writer = DataWriter()
            writer.write_bytes(bgra)
            bitmap = SoftwareBitmap.create_copy_from_buffer(writer.detach_buffer(), BitmapPixelFormat.BGRA8, w, h)

            async def run():
                return await self._engine.recognize_async(bitmap)

            out = []
            for line in asyncio.run(run()).lines:
                for word in line.words:
                    r = word.bounding_rect
                    out.append((word.text, int(r.x / 2), int(r.y / 2), int(r.width / 2), int(r.height / 2)))
            return out
        except Exception as exc:  # noqa: BLE001
            log.debug("Reading screen text failed (%s)", exc)
            return []

@dataclass
class Named:
    """What CatchNamer found for one catch."""
    name: str = ""                 # clean name with mutations in front, "" if nothing was read
    kg: float | None = None
    source: str = ""               # "message" or "reveal"
    raw: list[str] = field(default_factory=list)   # what OCR saw, for the debug log
    key: str = ""                  # see CatchInfo.key


def clean(info: CatchInfo) -> CatchInfo:
    """The name with OCR mistakes fixed against the wiki's fish and mutation names."""
    from fisch_macro.core import worth
    return CatchInfo(worth.clean_name(info.name), info.kg)


def known(name: str) -> bool:
    from fisch_macro.core import worth
    return worth.identify(name) is not None


class CatchNamer:
    """Reads one catch's name in the background while fishing goes on.

    Watches the catch message for up to `window_s`. Done as soon as it reads a message for a known
    fish that isn't the one still up from the last catch (`stale_key`). If the message never comes,
    the name from the big reveal is used, without a weight. `grab(box)` must be safe to call from
    this thread (give it its own screen grabber)."""

    POLL_S = 0.25

    def __init__(self, reader: Reader, region: list[int], scale: float, stale_key: str = "",
                 window_s: float = 9.0, make_grabber=None):
        self.reader = reader
        self.region, self.scale = list(region), scale
        self.stale_key = stale_key
        self.window_s = window_s
        self.result = Named()
        self.started = time.monotonic()
        self._make_grabber = make_grabber
        self._cancel = threading.Event()
        self._done = threading.Event()
        self._thread = threading.Thread(target=self._run, name="catch-name", daemon=True)

    def start(self) -> "CatchNamer":
        self._thread.start()
        return self

    @property
    def done(self) -> bool:
        return self._done.is_set()

    @property
    def found_message(self) -> bool:
        """The catch message for this fish was read (it is or was on screen)."""
        return self.result.source == "message"

    def finish(self, wait_s: float = 1.0) -> Named:
        """Stops looking (unless already done) and returns what was found."""
        self._cancel.set()
        self._done.wait(wait_s)
        return self.result

    def _run(self) -> None:
        grabber = None
        try:
            if self._make_grabber is None:
                from fisch_macro.core.capture import Grabber
                grabber = Grabber()
            else:
                grabber = self._make_grabber()
            self._watch(grabber)
        except Exception as exc:  # noqa: BLE001 - never let reading a name break fishing
            log.debug("Fish names: reading in the background failed (%s)", exc)
        finally:
            if grabber is not None and hasattr(grabber, "close"):
                try:
                    grabber.close()
                except Exception:  # noqa: BLE001
                    pass
            self._done.set()

    def _watch(self, grabber) -> None:
        box = message_region(self.region, self.scale)
        reveal_box = reveal_region(self.region, self.scale)
        end = self.started + self.window_s
        reveal: str | None = None
        n = 0
        while not self._cancel.is_set() and time.monotonic() < end:
            img = grabber.grab(box)
            for how, part in (("plain", text_line(img, self.scale)), ("outline", img)):
                text = self.reader.read(part, how=how)
                if text and len(self.result.raw) < 12:
                    self.result.raw.append(text)
                info = parse(text)
                if info is None:
                    continue
                if not known(info.name) and how == "plain":
                    continue                    # try the other way of reading before settling
                info = clean(info)
                if info.key == self.stale_key:
                    break                       # the last fish's message is still up
                self.result.name, self.result.kg, self.result.source = info.name, info.kg, "message"
                self.result.key = info.key
                return
            if reveal is None and n % 2 == 0:
                text = self.reader.read(grabber.grab(reveal_box), sep="\n", how="plain")
                for found in parse_reveal(text):
                    if known(found):
                        reveal = found
                        self.result.raw.append(text.replace("\n", " | "))
                        break
            n += 1
            self._cancel.wait(self.POLL_S)
        if reveal:
            from fisch_macro.core import worth
            self.result.name, self.result.source = worth.clean_name(reveal), "reveal"
