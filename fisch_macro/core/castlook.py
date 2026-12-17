"""Learns how the cast power bar and the shake button look while calibrating, and reads them with it.

Power bar: calibration measures the bar's length, how tall its green Perfect zone is, and how bright
its empty and filled parts are. While casting, the general finder (vision.find_power_bar) still
places the bar; the learned look then reads the white fill right where the zone ends. That keeps
seeing the moment the fill touches the zone when something is drawn over the bar (the dark smear
behind the text over your head) or the scene swallows the green zone (snow, glowing stripes, green
ground), which the general finder misses. It only ever adds a "touching" reading: it never stops
the general finder from seeing one.

Shake button: calibration keeps the light parts of the button (its ring and SHAKE writing) as a small
picture. When the general finder sees no button, the screen is matched against that picture, which
still finds a button whose ring is cut by the mouse pointer or a bright effect.

Both are learned only from what the general finders saw, never from their own finds, and are saved
in the rod's learned values (learned.json), next to its reel look.
"""
from __future__ import annotations

import logging
from dataclasses import dataclass

import cv2
import numpy as np

from fisch_macro.core import vision

log = logging.getLogger("fisch_macro")

POWER_SAMPLES = 4          # power bar frames needed to learn the bar
POWER_SAMPLES_MAX = 24
SHAKE_SAMPLES = 3          # shake buttons needed to learn the button
SHAKE_SAMPLES_MAX = 12
SHAKE_MATCH = 0.8          # a match must be this close to how well the learned buttons matched
ZONE_BAND = 10             # rows just under the zone the fill must reach (px at 1080p)


# ------------------------------------------------------------------ power bar
@dataclass
class PowerLook:
    length: float          # top of the zone to the bottom of the bar, px at 1080p
    zone_h: float          # height of the green Perfect zone, px at 1080p
    empty: float           # brightness of the empty part of the bar
    fill: float            # brightness of the white fill
    samples: int = 0

    def to_json(self) -> dict:
        return {"length": round(self.length, 1), "zone_h": round(self.zone_h, 1), "empty": round(self.empty, 1),
                "fill": round(self.fill, 1), "samples": int(self.samples)}

    @classmethod
    def from_json(cls, d) -> PowerLook | None:
        if not isinstance(d, dict):
            return None
        try:
            look = cls(float(d["length"]), float(d["zone_h"]), float(d["empty"]), float(d["fill"]),
                       int(d.get("samples", 0)))
        except (KeyError, TypeError, ValueError):
            return None
        if not (120 <= look.length <= 450 and 2 <= look.zone_h <= 60 and 0 <= look.empty <= 255
                and 0 <= look.fill <= 255 and look.fill - look.empty >= 30):
            return None
        return look


def _bar_column(img: np.ndarray, x: int, y0: int, y1: int, half: int) -> np.ndarray:
    h, w = img.shape[:2]
    y0, y1 = max(0, y0), min(h, y1)
    return img[y0:y1, max(0, x - half):min(w, x + half + 1), :3].astype(np.int16)


def learn_power(samples: list[tuple[np.ndarray, vision.PowerBar]], scale: float) -> PowerLook | None:
    """samples: (image, power bar the general finder read in it, in that image's coordinates), with
    the fill part of the way up. None when they do not agree on a clear bar."""
    lengths, zones, empties, fills = [], [], [], []
    for img, p in samples:
        if p is None or p.green or not 0.08 <= p.fill <= 0.92:
            continue
        col = _bar_column(img, p.x, p.top, p.bottom, max(1, int(2 * scale)))
        if col.shape[0] != p.bottom - p.top or col.shape[1] == 0:
            continue
        b, g, r = col[..., 0], col[..., 1], col[..., 2]
        green = ((g >= 110) & (g >= r + 45) & (g >= b + 40)).mean(axis=1) >= 0.4
        z = 0
        while z < len(green) and (green[z] or z < 2):
            z += 1
        if z >= 0.3 * len(green):
            continue
        v = col.max(axis=2).mean(axis=1)
        ftop = p.bottom - p.top - int(round(p.fill * (p.bottom - p.top)))
        pad = max(2, int(2 * scale))
        if ftop - z <= 4 * pad or len(v) - ftop <= 4 * pad:
            continue
        lengths.append((p.bottom - p.top) / scale)
        zones.append(z / scale)
        empties.append(float(np.median(v[z + pad:ftop - pad])))
        fills.append(float(np.median(v[ftop + pad:-pad])))
    if len(lengths) < POWER_SAMPLES:
        return None
    look = PowerLook(float(np.median(lengths)), float(np.median(zones)), float(np.median(empties)),
                     float(np.median(fills)), len(lengths))
    if np.ptp(lengths) > 0.08 * look.length:
        return None                                  # the readings do not agree on the bar
    return PowerLook.from_json(look.to_json())


class PowerReader:
    """Reads one cast with a learned power bar look. Call read() every frame with the general
    finder's reading (or None); it returns True once the white fill touches the green zone."""

    def __init__(self, look: PowerLook, scale: float):
        self.look = look
        self.scale = scale
        self.anchor: tuple[int, int] | None = None    # (x, top of the zone) in region coordinates
        self.base: np.ndarray | None = None           # darkest each row has been this cast

    def read(self, img: np.ndarray, bar: vision.PowerBar | None, offset: tuple[int, int] = (0, 0)) -> bool:
        """img: the captured picture; offset: where it starts in region coordinates (bar is in
        region coordinates)."""
        look, s = self.look, self.scale
        length = look.length * s
        if bar is not None and abs((bar.bottom - bar.top) - length) <= 0.06 * length:
            if self.anchor is None or abs(bar.x - self.anchor[0]) > 3 * s or abs(bar.top - self.anchor[1]) > 3 * s:
                self.anchor = (bar.x, bar.top)
                self.base = None
        if self.anchor is None:
            return False
        x, top = self.anchor[0] - offset[0], self.anchor[1] - offset[1]
        zb, bottom = top + int(round(look.zone_h * s)), top + int(round(length))
        col = _bar_column(img, x, zb, bottom, max(1, int(3 * s)))
        if col.shape[0] != bottom - zb or col.shape[1] < 3:
            return False
        bright = col.max(axis=2)
        v = np.median(bright, axis=1)
        sat = np.median(bright - col.min(axis=2), axis=1)
        if self.base is None or self.base.shape != v.shape:
            self.base = v.copy()
        self.base = np.minimum(self.base, v)
        thr = look.empty + 0.4 * (look.fill - look.empty)
        white = (v >= thr) & (sat <= 45)
        # Rows that turned white this cast: the fill, not something that was always bright there.
        newly = white & (v >= 1.25 * self.base) & (v - self.base >= 25)
        band = max(4, int(round(ZONE_BAND * s)))
        return bool(newly[:band].mean() >= 0.7 and white[band:].mean() >= 0.6)


# ------------------------------------------------------------------ shake button
def _light(img: np.ndarray) -> np.ndarray:
    """The thin light parts of a picture (rings, writing), as 0/1 floats."""
    b, g, r = cv2.split(np.ascontiguousarray(img[:, :, :3]))
    v = cv2.max(cv2.max(b, g), r)
    k = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (5, 5))
    return (cv2.morphologyEx(v, cv2.MORPH_TOPHAT, k) > 35).astype(np.float32)


@dataclass
class ShakeLook:
    side: int              # size of the button, px at 1080p
    mask: np.ndarray       # side x side, 1 where the ring and writing are
    score: float           # how well the learned buttons matched the mask (half size)
    samples: int = 0

    def to_json(self) -> dict:
        bits = np.packbits(self.mask.astype(bool).reshape(-1))
        return {"side": int(self.side), "bits": bits.tobytes().hex(), "score": round(float(self.score), 4),
                "samples": int(self.samples)}

    @classmethod
    def from_json(cls, d) -> ShakeLook | None:
        if not isinstance(d, dict):
            return None
        try:
            side = int(d["side"])
            score = float(d["score"])
            if not (vision.SHAKE_MIN_SIDE - 30 <= side <= vision.SHAKE_MAX_SIDE + 20 and 0.2 <= score <= 1.0):
                return None
            raw = bytes.fromhex(str(d["bits"]))
            if len(raw) != (side * side + 7) // 8:
                return None
            mask = np.unpackbits(np.frombuffer(raw, np.uint8))[:side * side].reshape(side, side).astype(np.float32)
        except (KeyError, TypeError, ValueError):
            return None
        if not 0.02 <= mask.mean() <= 0.4:
            return None
        return cls(side, mask, score, int(d.get("samples", 0)))

    def _small(self, scale: float) -> np.ndarray:
        side = max(8, int(round(self.side * scale / 2)))
        return cv2.resize(self.mask, (side, side), interpolation=cv2.INTER_AREA)

    def find(self, img: np.ndarray, scale: float = 1.0) -> list[vision.Box]:
        """A shake button matched against the learned look, or [] (at most one)."""
        tmpl = self._small(scale)
        small = cv2.resize(_light(img), None, fx=0.5, fy=0.5, interpolation=cv2.INTER_AREA)
        if small.shape[0] <= tmpl.shape[0] or small.shape[1] <= tmpl.shape[1]:
            return []
        res = cv2.matchTemplate(small, tmpl, cv2.TM_CCOEFF_NORMED)
        _, best, _, loc = cv2.minMaxLoc(res)
        if not np.isfinite(best) or best < SHAKE_MATCH * self.score:
            return []
        side = tmpl.shape[0] * 2
        return [vision.Box(loc[0] * 2, loc[1] * 2, side, side)]


def learn_shake(samples: list[tuple[np.ndarray, vision.Box]], scale: float) -> ShakeLook | None:
    """samples: (picture around a button, the button in it) from the general finder."""
    if len(samples) < SHAKE_SAMPLES:
        return None
    side = int(np.median([max(b.w, b.h) for _, b in samples]))
    half = side // 2
    masks = []
    for img, b in samples:
        cx, cy = b.center
        crop = img[cy - half:cy - half + 2 * half, cx - half:cx - half + 2 * half]
        if crop.shape[:2] == (2 * half, 2 * half):
            masks.append(_light(crop))
    if len(masks) < SHAKE_SAMPLES:
        return None
    mask = (np.mean(masks, axis=0) >= 0.5).astype(np.float32)
    side_1080 = int(round(2 * half / scale))
    mask = cv2.resize(mask, (side_1080, side_1080), interpolation=cv2.INTER_NEAREST)
    look = ShakeLook(side_1080, mask, 1.0, len(masks))
    tmpl = look._small(scale)
    scores = []
    for img, _b in samples:
        small = cv2.resize(_light(img), None, fx=0.5, fy=0.5, interpolation=cv2.INTER_AREA)
        if small.shape[0] > tmpl.shape[0] and small.shape[1] > tmpl.shape[1]:
            scores.append(float(cv2.matchTemplate(small, tmpl, cv2.TM_CCOEFF_NORMED).max()))
    if not scores:
        return None
    look.score = float(np.median(scores))
    return ShakeLook.from_json(look.to_json())


# ------------------------------------------------------------------ learning while calibrating
class CastLearner:
    """Collects power bar and shake button sightings while calibrating and learns their looks.
    The looks are used as soon as they are learned (and saved through the tuner)."""

    def __init__(self, tuner=None):
        self.tuner = tuner
        self.power: PowerLook | None = None
        self.shake: ShakeLook | None = None
        if tuner is not None:
            st = tuner.state
            self.power = PowerLook.from_json(getattr(st, "power_look", None) or {})
            self.shake = ShakeLook.from_json(getattr(st, "shake_look", None) or {})
        self._power: list[tuple[np.ndarray, vision.PowerBar]] = []
        self._shake: list[tuple[np.ndarray, vision.Box]] = []
        self._cast_samples = 0

    @property
    def calibrating(self) -> bool:
        return bool(self.tuner is not None and self.tuner.calibrating)

    def info(self) -> dict:
        return {"power_learned": self.power is not None, "shake_learned": self.shake is not None}

    def start_cast(self) -> None:
        self._cast_samples = 0

    def record_power(self, img: np.ndarray, bar: vision.PowerBar, offset: tuple[int, int] = (0, 0)) -> None:
        """A power bar the general finder read (bar in region coordinates, img starting at offset)."""
        if not self.calibrating or bar.green or not 0.1 <= bar.fill <= 0.9 or self._cast_samples >= 6:
            return
        if len(self._power) >= POWER_SAMPLES_MAX:
            return
        pad = 12
        x, top, bottom = bar.x - offset[0], bar.top - offset[1], bar.bottom - offset[1]
        h, w = img.shape[:2]
        x0, x1, y0, y1 = max(0, x - pad), min(w, x + pad), max(0, top - pad), min(h, bottom + pad)
        crop = np.ascontiguousarray(img[y0:y1, x0:x1, :3]).copy()
        local = vision.PowerBar(x - x0, top - y0, bottom - y0, bar.fill, bar.green, bar.zone_color)
        self._power.append((crop, local))
        self._cast_samples += 1

    def end_cast(self, scale: float) -> bool:
        """After a cast: learns the power bar once enough of it was seen. True if newly learned."""
        if not self.calibrating or len(self._power) < POWER_SAMPLES:
            return False
        look = learn_power(self._power, scale)
        if look is None:
            return False
        first = self.power is None
        self.power = look
        if self.tuner is not None:
            self.tuner.save_cast_looks(power=look.to_json())
        if first:
            log.info("Calibration: learned the power bar (zone %.0f px, empty %.0f, fill %.0f)",
                     look.zone_h, look.empty, look.fill)
        return first

    def record_shake(self, img: np.ndarray, box: vision.Box, scale: float) -> bool:
        """A shake button the general finder saw. True if the button's look was newly learned."""
        if not self.calibrating or len(self._shake) >= SHAKE_SAMPLES_MAX:
            return False
        h, w = img.shape[:2]
        pad = int(30 * scale)
        x0, y0 = max(0, box.x - pad), max(0, box.y - pad)
        x1, y1 = min(w, box.x + box.w + pad), min(h, box.y + box.h + pad)
        crop = np.ascontiguousarray(img[y0:y1, x0:x1, :3]).copy()
        self._shake.append((crop, vision.Box(box.x - x0, box.y - y0, box.w, box.h)))
        if len(self._shake) not in (SHAKE_SAMPLES, 6, SHAKE_SAMPLES_MAX):
            return False
        look = learn_shake(self._shake, scale)
        if look is None:
            return False
        first = self.shake is None
        self.shake = look
        if self.tuner is not None:
            self.tuner.save_cast_looks(shake=look.to_json())
        if first:
            log.info("Calibration: learned the shake button (%d px)", look.side)
        return first

    def power_reader(self, scale: float) -> PowerReader | None:
        return PowerReader(self.power, scale) if self.power is not None else None

    def find_shake(self, img: np.ndarray, scale: float) -> list[vision.Box]:
        return self.shake.find(img, scale) if self.shake is not None else []
