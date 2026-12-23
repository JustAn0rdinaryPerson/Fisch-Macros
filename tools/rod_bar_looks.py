"""Builds fisch_macro/data/rod_bar_looks.json: the colors each rod's own reel bar shows, from the
official wiki's bar pictures (still pictures and the key frames of animated ones).

The boss tracker uses them so a rod's own effects (a charge meter under the reel, a glowing icon
above it, a recolored bar) are never taken for a boss's attack warning. The pictures themselves
are not part of the repository; point this at the folder they were saved in:

    python tools/rod_bar_looks.py "<folder with 'still pictures' and 'animated'>"

Colors the plain default bar also shows (its white, and its red, brown and green with the fish
outside) are left out: those are every rod's, not this rod's own effects.
"""
from __future__ import annotations

import json
import math
import sys
from pathlib import Path

import cv2
import numpy as np

OUT = Path(__file__).resolve().parent.parent / "fisch_macro" / "data" / "rod_bar_looks.json"
BINS = 18                 # hue bins (10 degrees of OpenCV's 0-180 each)
MIN_SHARE = 0.04          # a color covering this share of the picture's colorful pixels is the rod's
MAX_COLORS = 6


def _colorful(img: np.ndarray) -> np.ndarray:
    hsv = cv2.cvtColor(img, cv2.COLOR_BGR2HSV)
    m = (hsv[:, :, 1] >= 80) & (hsv[:, :, 2] >= 80)
    return hsv[m]


def colors(images: list[np.ndarray]) -> list[tuple[float, float, float, float]]:
    """(hue, sat, val, share) of the main colors in the pictures."""
    pix = np.concatenate([_colorful(i) for i in images]) if images else np.zeros((0, 3), np.uint8)
    if len(pix) < 200:
        return []
    bins = (pix[:, 0].astype(int) * BINS // 180) % BINS
    out = []
    for b in range(BINS):
        sel = pix[bins == b]
        share = len(sel) / len(pix)
        if share < MIN_SHARE:
            continue
        ang = sel[:, 0].astype(np.float64) * (2 * math.pi / 180)
        hue = (math.degrees(math.atan2(np.sin(ang).mean(), np.cos(ang).mean())) / 2) % 180
        out.append((round(hue, 1), round(float(sel[:, 1].mean()), 1), round(float(sel[:, 2].mean()), 1), share))
    out.sort(key=lambda c: -c[3])
    return out[:MAX_COLORS]


def _near(a: float, b: float) -> bool:
    d = abs(a - b)
    return min(d, 180 - d) <= 8


def main(folder: Path) -> None:
    per_rod: dict[str, list[Path]] = {}
    for p in sorted((folder / "still pictures").glob("*.png")):
        name = p.stem.replace(" (old look)", "")
        if not name.startswith("_"):
            per_rod.setdefault(name, []).append(p)
    for d in sorted((folder / "animated").iterdir()):
        if d.is_dir():
            per_rod.setdefault(d.name, []).extend(sorted((d / "key frames").glob("*.png")))
    default = [cv2.imread(str(p)) for p in sorted((folder / "animated" / "_Default bar" / "key frames").glob("*.png"))]
    plain = [c[0] for c in colors([i for i in default if i is not None])]
    rods = {}
    for name, paths in sorted(per_rod.items()):
        if name.startswith("_"):
            continue
        imgs = [i for i in (cv2.imread(str(p)) for p in paths) if i is not None]
        own = [c for c in colors(imgs) if not any(_near(c[0], h) for h in plain)]
        if own:
            rods[name] = [[h, s, v] for h, s, v, _ in own]
    data = {
        "_about": "Colors each rod's own reel bar shows (OpenCV hue 0-180, saturation, value), from the official "
                  "wiki's rod bar pictures (Fischipedia, read 2026-12-23) by tools/rod_bar_looks.py. The boss "
                  "tracker never takes things of these colors around the reel for a boss's warning when that "
                  "rod is in use. The default bar's own colors are left out.",
        "rods": rods,
    }
    OUT.write_text(json.dumps(data, indent=1) + "\n", encoding="utf-8")
    print(f"{len(rods)} rods written to {OUT}")


if __name__ == "__main__":
    main(Path(sys.argv[1]))
