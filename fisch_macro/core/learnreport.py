"""What calibration learned after each cast, in words, colors and pictures.

After every reel (caught or not) calibration learns the rod's reel look again. LearnReport compares
the new look with what it has already told you about and writes a note for each new thing:

- the bar's colors (every new main color, as swatches), apart for the fish inside the bar and
  outside it (many rods recolor the bar when the fish leaves it), and whether the bar is a color gradient
  (with the colors along it, left to right),
- a symbol on the bar or one that moves with the fish, with a picture of the reel where the
  symbol is circled,
- the bar's size (and whether it matches the rod's stats), the fish line's colors.

When nothing is new it still says what it checked, so every cast gets a line. Pure image math on
numpy arrays: no UI here (ui/calibration.py shows the notes).
"""
from __future__ import annotations

from dataclasses import dataclass, field

import cv2
import numpy as np

SAME_COLOR = 40        # colors closer than this (largest channel difference) count as the same
GRADIENT_SPAN = 60     # a bar whose ends differ this much, changing steadily, is a gradient
GRADIENT_STOPS = 5
PICTURE_PAD = 40       # px around the bar in a symbol's picture


@dataclass
class LearnNote:
    title: str
    detail: str = ""
    colors: list[str] = field(default_factory=list)
    picture: np.ndarray | None = None     # BGR, already marked up


def _rgb(hex_color: str) -> np.ndarray:
    h = hex_color.lstrip("#")
    return np.array([int(h[i:i + 2], 16) for i in (0, 2, 4)], np.int16)


def _hex(bgr) -> str:
    b, g, r = (int(round(v)) for v in np.clip(bgr, 0, 255))
    return f"#{r:02X}{g:02X}{b:02X}"


def _new_colors(colors: list[str], told: list[str]) -> list[str]:
    out: list[str] = []
    for c in colors:
        if all(np.abs(_rgb(c) - _rgb(t)).max() > SAME_COLOR for t in told + out):
            out.append(c)
    return out


def _reads(look, frames, scale: float, newest_first: bool = False):
    """(picture, track, bar left, bar right, fish x) for recorded frames, read with the rod's learned
    look (the readings recorded during the reel can be partial on hard rods)."""
    for f in (reversed(frames) if newest_first else frames):
        r = None
        if look is not None and look.ready:
            try:
                r = look.read(f.img, look.track_at(scale, f.origin), scale)
            except (ValueError, IndexError):
                r = None
        if r is not None and r.bar_found:
            yield f.img, r.track, int(r.bar_left), int(r.bar_right), r.fish_x
        elif look is None and f.bar is not None and f.track is not None:
            yield f.img, f.track, f.bar[0], f.bar[1], f.fish


def gradient(frames, scale: float = 1.0, look=None) -> list[str] | None:
    """The colors along the bar, left to right, if the bar is a gradient (its color changes steadily
    from one end to the other), else None."""
    stops = []
    for img, track, a, z, fish in _reads(look, frames, scale):
        th = track.bottom - track.top
        q = max(1, th // 4)
        band = img[track.top + q: track.bottom - q, a:z, :3].astype(np.float32)
        if band.shape[1] < 40:
            continue
        col = np.median(band, axis=0)
        if fish is not None:             # the fish line is not part of the bar
            c = int(round(fish)) - a
            keep = np.ones(col.shape[0], bool)
            keep[max(0, c - 8): max(0, c + 9)] = False
            col = col[keep]
        n = col.shape[0]
        if n < 30:
            continue
        cuts = np.linspace(0, n, GRADIENT_STOPS + 1).astype(int)
        stops.append([np.median(col[cuts[i]:cuts[i + 1]], axis=0) for i in range(GRADIENT_STOPS)])
        if len(stops) >= 40:
            break
    if len(stops) < 5:
        return None
    s = np.median(np.array(stops), axis=0)                    # GRADIENT_STOPS x 3
    span = np.abs(s[-1] - s[0]).max()
    steps = [np.abs(s[i + 1] - s[i]).max() for i in range(len(s) - 1)]
    # Steady: every step is a part of the way, none of them most of it (that's two flat colors).
    if span < GRADIENT_SPAN or max(steps) > 0.7 * sum(steps):
        return None
    return [_hex(c) for c in s]


def symbol_picture(frames, look, which: str, scale: float = 1.0) -> np.ndarray | None:
    """A picture of the reel from a recorded frame with the bar's ("bar") or the fish's ("fish")
    symbol circled."""
    sym = look.bar_symbol if which == "bar" else look.fish_symbol
    if sym is None:
        return None
    for img, track, a, z, fish in _reads(look, frames, scale, newest_first=True):
        if fish is None:
            continue
        if look.widths and abs((z - a) / max(1, track.width) - look.widths[0]) > 0.04:
            continue        # a bar read in part or merged with the scene: the symbol would be off
        if which == "bar":
            cx = (a + z) / 2 + sym.dx * (z - a)
        else:
            cx = fish + sym.dx * scale
        cy = track.top + sym.dy * scale
        h, w = img.shape[:2]
        x0 = int(max(0, min(a, cx) - PICTURE_PAD * scale))
        x1 = int(min(w, max(z, cx) + PICTURE_PAD * scale))
        y0 = int(max(0, min(track.top, cy) - PICTURE_PAD * scale))
        y1 = int(min(h, max(track.bottom, cy) + PICTURE_PAD * scale))
        if x1 - x0 < 20 or y1 - y0 < 20:
            continue
        pic = np.ascontiguousarray(img[y0:y1, x0:x1, :3]).copy()
        r = int(max(sym.patch.shape[:2]) * scale / 2 + 6)
        center = (int(round(cx - x0)), int(round(cy - y0)))
        cv2.circle(pic, center, r + 2, (0, 0, 0), 4, cv2.LINE_AA)
        cv2.circle(pic, center, r, (60, 255, 255), 2, cv2.LINE_AA)       # yellow ring
        return pic
    return None


class LearnReport:
    """Remembers what it has told you during one calibration, so each cast only reports what's new."""

    def __init__(self):
        self.bar_colors: list[str] = []
        self.on_colors: list[str] = []
        self.off_colors: list[str] = []
        self.fish_colors: list[str] = []
        self.gradient: list[str] | None = None
        self.symbols: dict[str, np.ndarray] = {}
        self.widths: list[float] = []
        self.casts = 0

    def notes(self, look, frames, scale: float = 1.0, kept: bool = False) -> list[LearnNote]:
        """Notes for one cast. `look` is the rod's look after this cast's learning (kept: the new
        reading wasn't better, so the old look stays)."""
        self.casts += 1
        out: list[LearnNote] = []
        if look is None:
            return [LearnNote(f"Cast {self.casts}: not enough of the reel seen yet",
                              "It needs a few clear frames of the reel to learn from.")]
        new_w = [w for w in look.widths if all(abs(w - t) > 0.03 for t in self.widths)]
        if new_w:
            self.widths += new_w
            sizes = ", ".join(f"{w * 100:.0f}%" for w in new_w)
            stats = ""
            if look.expected:
                stats = (" (matches the rod's stats)" if look.matches_stats
                         else f" (the rod's stats say {look.expected * 100:.0f}%)")
            out.append(LearnNote("Bar size learned" if len(self.widths) == len(new_w) else "New bar size",
                                 f"Your bar takes {sizes} of the track{stats}."))
        grad = gradient(frames, scale, look)
        if grad and (self.gradient is None or _new_colors(grad, self.gradient)):
            self.gradient = grad
            out.append(LearnNote("Color gradient detected on the reel bar",
                                 "Left to right: " + " → ".join(grad), grad))
        colors = _new_colors(look.bar.colors[:6], self.bar_colors + (self.gradient or []))
        if colors:
            self.bar_colors += colors
            first = len(self.bar_colors) == len(colors)
            out.append(LearnNote("Reel bar colors learned" if first else "New reel bar colors detected",
                                 ", ".join(colors), colors))
        for pal, told, title in ((getattr(look, "bar_on", None), self.on_colors, "the fish is inside it"),
                                 (getattr(look, "bar_off", None), self.off_colors, "the fish is outside it")):
            if not pal:
                continue
            new = _new_colors(pal.colors[:6], told)
            if new:
                first = not told
                told += new
                out.append(LearnNote(("Reel bar colors learned while " if first
                                      else "New reel bar colors while ") + title, ", ".join(new), new))
        fish = _new_colors((look.fish.colors + look.fish_out.colors)[:4], self.fish_colors)
        if fish:
            self.fish_colors += fish
            out.append(LearnNote("Fish line colors learned" if len(self.fish_colors) == len(fish)
                                 else "New fish line colors", ", ".join(fish), fish))
        for which, sym, name in (("bar", look.bar_symbol, "on the reel bar"),
                                 ("fish", look.fish_symbol, "moving with the fish")):
            if sym is None:
                continue
            old = self.symbols.get(which)
            if old is not None and old.shape == sym.patch.shape and np.abs(
                    old.astype(np.int16) - sym.patch.astype(np.int16)).mean() < 25:
                continue
            self.symbols[which] = sym.patch.copy()
            out.append(LearnNote(f"New symbol detected {name}",
                                 "Circled in the picture. The macro uses it to follow the "
                                 + ("bar" if which == "bar" else "fish") + " when its colors are hard to see.",
                                 picture=symbol_picture(frames, look, which, scale)))
        head = f"Cast {self.casts}: "
        if out:
            out[0].title = head + out[0].title
        else:
            out.append(LearnNote(head + "nothing new" + (" (kept what it knew)" if kept else ""),
                                 f"It reads the bar and fish in {look.score * 100:.0f}% of this rod's reel frames."))
        return out

