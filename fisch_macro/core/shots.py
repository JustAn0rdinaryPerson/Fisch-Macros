"""Debug screenshots: each rod's reference shots, and keeping the folder small.

Three kinds of pictures live in the app's debug_screenshots folder, on your PC only:

- recordings/: short clips of casts and reels that went wrong (core/recorder.py, core/clips.py);
- loose shots: whole pictures of a few other problems (no bite seen, a boss attack), and Freeze screen;
- rods/<rod>/: a few reference shots of each rod's reel, saved by calibration, with what was read
  on each (where the track, bar and fish were). Calibration learns from them again later, so these
  are kept by clean up for as long as the rod's learned look is kept.

Clean up keeps the newest few loose shots of each problem, deletes loose shots and clips older than a
number of days, then the oldest ones until the folder fits its size limit, and reference folders of rods
that nothing has been learned for any more. Freeze screen pictures only go by age and size.
Nothing here goes over the network.
"""
from __future__ import annotations

import hashlib
import json
import logging
import re
import time
from dataclasses import dataclass
from pathlib import Path

import numpy as np

from fisch_macro import paths
from fisch_macro.core import clips

log = logging.getLogger("fisch_macro")

ROD_DIR = "rods"
INDEX = "index.json"
KEEP_SAME = 3                 # loose shots kept of each problem
MAX_REFS = 10                 # reference shots kept per rod
IMAGE_EXT = (".png", ".jpg", ".jpeg", ".bmp")


def rod_folder(profile: str, key: str, root: Path | None = None) -> Path:
    """The reference shots folder of one profile's rod (a readable name plus a short hash)."""
    root = root or paths.debug_dir()
    name = re.sub(r"[^A-Za-z0-9]+", "-", f"{profile} {key}").strip("-")[:50] or "rod"
    digest = hashlib.sha256(f"{profile}\n{key}".encode("utf-8")).hexdigest()[:8]
    return root / ROD_DIR / f"{name}-{digest}"


# ----------------------------------------------------------------- reference shots
def save_refs(folder: Path, frames: list, scale: float, profile: str, key: str) -> int:
    """Saves up to MAX_REFS frames (reellook.Frame) spread over the reels they come from, with what
    was read on them. Replaces the folder's old reference shots. Returns how many were saved."""
    import cv2
    labeled = [f for f in frames if f.bar is not None and f.fish is not None and f.track is not None]
    if not labeled:
        return 0
    picks = [labeled[int(i)] for i in np.linspace(0, len(labeled) - 1, min(MAX_REFS, len(labeled)))]
    folder.mkdir(parents=True, exist_ok=True)
    for old in folder.iterdir():
        if old.is_file() and (old.suffix.lower() in IMAGE_EXT or old.name == INDEX):
            old.unlink()
    shots = []
    stamp = time.strftime("%Y%m%d-%H%M%S")
    for i, f in enumerate(picks):
        ok, data = cv2.imencode(".png", f.img)
        if not ok:
            continue
        name = f"ref-{stamp}-{i:02d}.png"
        (folder / name).write_bytes(data.tobytes())
        t = f.track
        shots.append({"file": name, "origin": [int(f.origin[0]), int(f.origin[1])], "reel": int(f.reel),
                      "track": [int(t.top), int(t.bottom), int(t.left), int(t.right), bool(t.solid)],
                      "bar": [int(f.bar[0]), int(f.bar[1])], "fish": float(f.fish)})
    doc = {"profile": profile, "rod": key, "scale": float(scale), "saved_at": time.time(), "shots": shots}
    (folder / INDEX).write_text(json.dumps(doc, indent=1), encoding="utf-8")
    return len(shots)


def load_refs(folder: Path) -> tuple[list, float]:
    """The reference shots in a folder as reellook.Frame objects, and the scale they were taken at.
    Every value is checked; a picture that is missing, too big or unreadable is skipped."""
    from fisch_macro.core import vision
    from fisch_macro.core.reellook import Frame
    from fisch_macro.core.vision import Track
    try:
        doc = json.loads((folder / INDEX).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return [], 1.0
    if not isinstance(doc, dict) or not isinstance(doc.get("shots"), list):
        return [], 1.0
    scale = doc.get("scale")
    scale = float(scale) if isinstance(scale, (int, float)) and 0.3 <= scale <= 4 else 1.0

    def ints(v, n):
        return isinstance(v, list) and len(v) >= n and all(isinstance(x, (int, float)) and not isinstance(x, bool)
                                                           for x in v[:n])
    out = []
    for s in doc["shots"][:MAX_REFS]:
        if not isinstance(s, dict) or not isinstance(s.get("file"), str):
            continue
        name = s["file"]
        if "/" in name or "\\" in name or not re.fullmatch(r"[A-Za-z0-9_.-]+\.png", name):
            continue                                   # only a plain file name in this folder
        if not (ints(s.get("origin"), 2) and ints(s.get("track"), 4) and ints(s.get("bar"), 2)
                and isinstance(s.get("fish"), (int, float))):
            continue
        try:
            img = vision.read_image_file(str(folder / name), max_bytes=20_000_000)
        except (OSError, ValueError):
            continue
        t = s["track"]
        solid = len(t) > 4 and t[4] is True
        out.append(Frame(img, (int(s["origin"][0]), int(s["origin"][1])),
                         Track(int(t[0]), int(t[1]), int(t[2]), int(t[3]), solid),
                         (int(s["bar"][0]), int(s["bar"][1])), float(s["fish"]),
                         int(s.get("reel", 0)) if isinstance(s.get("reel"), int) else 0))
    return out, scale


# ----------------------------------------------------------------- the folder
@dataclass
class Usage:
    loose: int = 0
    loose_bytes: int = 0
    rods: int = 0               # rods with reference shots
    ref_files: int = 0
    ref_bytes: int = 0
    clips: int = 0              # recordings of problems
    clip_bytes: int = 0

    @property
    def files(self) -> int:
        return self.loose + self.ref_files + self.clips

    @property
    def bytes(self) -> int:
        return self.loose_bytes + self.ref_bytes + self.clip_bytes


def _images(folder: Path) -> list[Path]:
    if not folder.is_dir():
        return []
    return [p for p in folder.iterdir() if p.is_file() and p.suffix.lower() in IMAGE_EXT]


def usage(root: Path | None = None) -> Usage:
    root = root or paths.debug_dir()
    u = Usage()
    for p in _images(root):
        u.loose += 1
        u.loose_bytes += p.stat().st_size
    u.clips, u.clip_bytes = clips.usage(root)
    rods = root / ROD_DIR
    if rods.is_dir():
        for d in rods.iterdir():
            if not d.is_dir():
                continue
            files = [p for p in d.iterdir() if p.is_file()]
            if files:
                u.rods += 1
            u.ref_files += sum(1 for p in files if p.suffix.lower() in IMAGE_EXT)
            u.ref_bytes += sum(p.stat().st_size for p in files)
    return u


def clean_up(keep_days: float, max_mb: float, keep_rods: set[str] | None = None,
             root: Path | None = None, now: float | None = None) -> tuple[int, int]:
    """Deletes loose shots older than keep_days (0: none by age), then the oldest loose shots until
    everything fits in max_mb (0: no limit), and the reference folders of rods not in keep_rods
    (folder names; None keeps every rod). Returns (files deleted, bytes freed)."""
    root = root or paths.debug_dir()
    now = time.time() if now is None else now
    deleted = freed = 0

    def drop(p: Path) -> None:
        nonlocal deleted, freed
        try:
            size = p.stat().st_size
            p.unlink()
            deleted += 1
            freed += size
        except OSError as exc:
            log.debug("Could not delete %s: %s", p.name, exc)

    loose = sorted(_images(root), key=lambda p: p.stat().st_mtime)
    if keep_days > 0:
        for p in list(loose):
            if now - p.stat().st_mtime > keep_days * 86400:
                drop(p)
                loose.remove(p)
    same: dict[str, int] = {}
    for p in reversed(list(loose)):                     # newest first
        kind = re.fullmatch(r"\d{8}-\d{6}-(.+)", p.stem)
        if kind is None or kind[1] == "frozen":
            continue                                    # yours: only age and size count
        same[kind[1]] = same.get(kind[1], 0) + 1
        if same[kind[1]] > KEEP_SAME:
            drop(p)
            loose.remove(p)
    rods = root / ROD_DIR
    if keep_rods is not None and rods.is_dir():
        for d in rods.iterdir():
            if d.is_dir() and d.name not in keep_rods:
                for p in d.iterdir():
                    if p.is_file():
                        drop(p)
                try:
                    d.rmdir()
                except OSError:
                    pass
    if max_mb > 0:
        total = usage(root).bytes
        limit = max_mb * 1024 * 1024
        for p in loose:
            if total <= limit:
                break
            size = p.stat().st_size if p.exists() else 0
            drop(p)
            total -= size
    u = usage(root)
    room = max(0, max_mb * 1024 * 1024 - (u.bytes - u.clip_bytes)) if max_mb > 0 else None
    n, more = clips.clean(keep_days, room, root, now)
    return deleted + n, freed + more


def human_size(n: int) -> str:
    for unit in ("bytes", "KB", "MB", "GB"):
        if n < 1024 or unit == "GB":
            return f"{n:.0f} {unit}" if unit == "bytes" else f"{n:.1f} {unit}"
        n /= 1024
    return f"{n:.1f} GB"
