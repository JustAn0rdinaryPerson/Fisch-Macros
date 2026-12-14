"""Reads the fish's name and weight from the catch message after a catch.

The game writes "You just caught a <fish> at <weight>kg! (n/m)" in the lower
middle of the screen for a few seconds. The text is read with the OCR engine
built into Windows 10 and 11 (Windows.Media.Ocr), which runs on this PC with
no network and no extra download. On other systems, or if the Windows OCR
language pack is missing, reading names is simply skipped.
"""
from __future__ import annotations

import logging
import re
from dataclasses import dataclass

import numpy as np

log = logging.getLogger("fisch_macro")

# Where the message shows at 1920 x 1080 (x, y, w, h); scaled for other sizes. It is centered,
# and moves up a line when a "Received ..." line shows under it, so the box is tall.
MESSAGE_BOX = (360, 760, 1200, 200)

_CAUGHT = re.compile(r"caught\s+an?\s+(?P<name>.+?)\s+at\s+(?P<kg>[\d.,]+)\s*k\s*g", re.IGNORECASE)
_SPACES = re.compile(r"\s+")


@dataclass
class CatchInfo:
    name: str
    kg: float | None


def parse(text: str) -> CatchInfo | None:
    """Finds the fish in the catch message text. Tolerates line breaks and spacing from OCR."""
    text = _SPACES.sub(" ", text or "")
    m = _CAUGHT.search(text)
    if not m:
        return None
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
    x, y, w, h = MESSAGE_BOX
    gx, gy, gw, gh = region
    cx = gx + gw / 2
    return [int(cx - w * scale / 2), int(gy + y * scale), int(w * scale), int(h * scale)]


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

    def read(self, img: np.ndarray, sep: str = " ") -> str:
        """The text in the picture, lines joined by `sep`."""
        if not self.available:
            return ""
        try:
            import asyncio

            from winrt.windows.graphics.imaging import BitmapPixelFormat, SoftwareBitmap
            from winrt.windows.storage.streams import DataWriter
            gray = prepare(img)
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
