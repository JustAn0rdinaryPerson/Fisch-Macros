"""Which recordings are kept (core/recorder.py), and how often each problem happened.

Only casts and reels where something went wrong are saved. For each rod and problem just a few clips
stay: the newest one and the clearest ones. The rest are only counted, so "missed Perfect 403 times"
takes no more space than three times. When the folder is still over its limit, every problem gets an
equal share of it, and the ones over their share lose their oldest clips first.

Counting starts over with each new version of the app: what a version got wrong says little about the
next one. index.json in the recordings folder holds all of this.
"""
from __future__ import annotations

import json
import logging
import re
import shutil
import threading
import time
from pathlib import Path

from fisch_macro import __version__, paths

log = logging.getLogger("fisch_macro")

DIR = "recordings"
INDEX = "index.json"
KEEP = 3                    # clips kept per rod and problem
FRESH_S = 600.0             # with enough clips, a new one of the same clearness is saved this often at most
CLEARER = 0.02              # ... and sooner only if it is clearer by this much
MAX_RODS = 60               # rods counted (a guard against an index that only ever grows)
FOLDER = re.compile(r"\d{8}-\d{6}-[a-z0-9-]{1,120}")
RETIRED = ("passive rarely set off",)       # labels that turned out wrong: their clips go at the next clean up
_lock = threading.RLock()


def folder(root: Path | None = None) -> Path:
    return (root or paths.debug_dir()) / DIR


def _empty() -> dict:
    return {"version": __version__, "since": time.time(), "rods": {}, "clips": []}


def load(root: Path | None = None) -> dict:
    """The index, with every value checked: the file can be edited by hand."""
    with _lock:
        try:
            doc = json.loads((folder(root) / INDEX).read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return _empty()
        out = _empty()
        if not isinstance(doc, dict):
            return out
        for c in doc.get("clips") if isinstance(doc.get("clips"), list) else []:
            if isinstance(c, dict) and all(isinstance(c.get(k), str) for k in ("folder", "rod", "problem", "text")) \
                    and FOLDER.fullmatch(c["folder"]) and isinstance(c.get("clear"), (int, float)) \
                    and isinstance(c.get("at"), (int, float)):
                out["clips"].append({"folder": c["folder"], "rod": c["rod"], "problem": c["problem"],
                                     "text": c["text"], "clear": float(c["clear"]), "at": float(c["at"]),
                                     "version": str(c.get("version", ""))})
        if doc.get("version") != __version__ or not isinstance(doc.get("rods"), dict):
            return out
        out["since"] = float(doc["since"]) if isinstance(doc.get("since"), (int, float)) else out["since"]
        num = lambda v: v if isinstance(v, int) and not isinstance(v, bool) and v >= 0 else 0   # noqa: E731
        for rod, r in list(doc["rods"].items())[:MAX_RODS]:
            if isinstance(r, dict):
                probs = r.get("problems") if isinstance(r.get("problems"), dict) else {}
                out["rods"][rod] = {"cast": num(r.get("cast")), "reel": num(r.get("reel")),
                                    "problems": {str(k): num(v) for k, v in probs.items()}}
        return out


def _save(doc: dict, root: Path | None) -> None:
    f = folder(root)
    f.mkdir(parents=True, exist_ok=True)
    tmp = f / (INDEX + ".tmp")
    tmp.write_text(json.dumps(doc, indent=1), encoding="utf-8")
    tmp.replace(f / INDEX)


def count(kind: str, rod: str, problems: list[str], root: Path | None = None) -> None:
    """Counts one finished cast or reel and everything that went wrong in it."""
    with _lock:
        doc = load(root)
        if rod not in doc["rods"] and len(doc["rods"]) >= MAX_RODS:
            return
        r = doc["rods"].setdefault(rod, {"cast": 0, "reel": 0, "problems": {}})
        r[kind] = r.get(kind, 0) + 1
        for p in problems:
            r["problems"][p] = r["problems"].get(p, 0) + 1
        _save(doc, root)


def wanted(rod: str, problem: str, clear: float, root: Path | None = None) -> bool:
    """Whether a clip of this is worth writing: there are too few yet, it shows the problem more plainly
    than one of those kept, or the newest one is a while old. Saves the disk a clip every few seconds."""
    same = [c for c in load(root)["clips"] if c["rod"] == rod and c["problem"] == problem
            and c["version"] == __version__]
    return len(same) < KEEP or clear > min(c["clear"] for c in same) + CLEARER \
        or time.time() - max(c["at"] for c in same) > FRESH_S


def add(name: str, rod: str, problem: str, text: str, clear: float, root: Path | None = None) -> None:
    """Puts a saved clip in the index and drops the ones it makes superfluous. clear: how plainly it
    shows the problem, 0 to 1."""
    with _lock:
        doc = load(root)
        doc["clips"].append({"folder": name, "rod": rod, "problem": problem, "text": text, "clear": clear,
                             "at": time.time(), "version": __version__})
        same = [c for c in doc["clips"] if c["rod"] == rod and c["problem"] == problem]
        newest = max(same, key=lambda c: c["at"])
        # Clips of the version you use now say more than older ones, however clear those are.
        rest = sorted((c for c in same if c is not newest),
                      key=lambda c: (c["version"] == __version__, c["clear"], c["at"]), reverse=True)
        for c in rest[KEEP - 1:]:
            _drop(c, doc, root)
        _save(doc, root)


def _drop(clip: dict, doc: dict, root: Path | None) -> tuple[int, int]:
    """Deletes one clip's folder. Returns (files, bytes)."""
    path = folder(root) / clip["folder"]
    n = freed = 0
    if path.is_dir() and not path.is_symlink() and FOLDER.fullmatch(path.name):
        for p in path.iterdir():
            if p.is_file():
                n += 1
                freed += p.stat().st_size
        shutil.rmtree(path, ignore_errors=True)
    if not path.exists():
        doc["clips"] = [c for c in doc["clips"] if c is not clip]
        return n, freed
    return 0, 0


def size(name: str, root: Path | None = None) -> int:
    try:
        return sum(p.stat().st_size for p in (folder(root) / name).iterdir() if p.is_file())
    except OSError:
        return 0


def usage(root: Path | None = None) -> tuple[int, int]:
    """(clips, bytes) on disk."""
    n = total = 0
    f = folder(root)
    if f.is_dir():
        for d in f.iterdir():
            if d.is_dir() and FOLDER.fullmatch(d.name):
                n += 1
                total += size(d.name, root)
    return n, total


def clean(keep_days: float, room: float | None, root: Path | None = None, now: float | None = None) -> tuple[int, int]:
    """Deletes clips older than keep_days (0: none by age), then, until they fit in `room` bytes (None:
    no limit), the oldest clip of whichever problem takes the most space over its equal share."""
    now = time.time() if now is None else now
    n = freed = 0
    with _lock:
        if not folder(root).is_dir():
            return 0, 0
        doc = load(root)
        before = len(doc["clips"])
        doc["clips"] = [c for c in doc["clips"] if (folder(root) / c["folder"]).is_dir()]
        known = {c["folder"] for c in doc["clips"]}
        for d in folder(root).iterdir():            # left behind by a crash half way
            if d.is_dir() and FOLDER.fullmatch(d.name) and d.name not in known and now - d.stat().st_mtime > 3600:
                got = _drop({"folder": d.name}, doc, root)
                n, freed = n + got[0], freed + got[1]
        gone = [c for c in doc["clips"] if c["problem"] in RETIRED or 0 < keep_days * 86400 < now - c["at"]]
        sizes = {c["folder"]: size(c["folder"], root) for c in doc["clips"]}
        for c in gone:
            got = _drop(c, doc, root)
            n, freed = n + got[0], freed + got[1]
        stuck: set[str] = set()                     # a clip open in a video player can't be deleted
        while room is not None:
            left = [c for c in doc["clips"] if c["folder"] not in stuck]
            by: dict[str, int] = {}
            for c in left:
                by[c["problem"]] = by.get(c["problem"], 0) + sizes[c["folder"]]
            if not by or sum(sizes[c["folder"]] for c in doc["clips"]) <= room:
                break
            most = max(by, key=by.get)              # shares are equal, so the biggest is the most over
            oldest = min((c for c in left if c["problem"] == most), key=lambda c: c["at"])
            got = _drop(oldest, doc, root)
            if got[0] == 0 and (folder(root) / oldest["folder"]).exists():
                stuck.add(oldest["folder"])
            n, freed = n + got[0], freed + got[1]
        if n or len(doc["clips"]) != before:
            _save(doc, root)
    return n, freed


def summary(root: Path | None = None) -> list[dict]:
    """Every problem of this version, most frequent first: rod, problem, count, out of how many casts or
    reels, and the clips kept (newest first)."""
    doc = load(root)
    from fisch_macro.core.replay import CAST_PROBLEMS
    out = []
    for rod, r in doc["rods"].items():
        for problem, n in r["problems"].items():
            kind = "cast" if problem in CAST_PROBLEMS else "reel"
            kept = sorted((c for c in doc["clips"] if c["rod"] == rod and c["problem"] == problem),
                          key=lambda c: -c["at"])
            out.append({"rod": rod, "problem": problem, "count": n, "of": r[kind], "kind": kind, "clips": kept})
    return sorted(out, key=lambda x: -x["count"])
