"""Recordings of casts and reels: what was on screen, what the macro read there and what it pressed.

A single debug picture can't show a late click, a bar that drifts off the fish or a cast let go too
early. So with Save debug screenshots on, every cast and reel is recorded, frame by frame:

- While it runs, the fishing thread only hands over each frame it already grabbed for itself, with
  what it read on it (nothing extra is captured, and a frame is skipped rather than waited for).
  A helper thread cuts out the part that matters and packs it as a JPEG in memory.
- Once it is over, and only while no cast or reel is under way, the helper goes through the recording
  one still frame at a time and finds the bar and the fish again, now that it knows how they look in
  the whole recording (core/replay.py). Where that differs from what the macro read live, the macro
  misread the screen.
- If nothing went wrong it is thrown away and only counted. Otherwise it is named after the problem and
  saved in debug_screenshots/recordings, where a few clips of each problem are kept (core/clips.py):
    overview.jpg   the worst moments and a chart of the whole cast or reel
    clip.avi       every frame, with what the macro read and pressed drawn in a strip below it
    frames.json    the same as numbers, one row per frame

Only the watched part of the Roblox window is in it. Nothing goes over the network.
"""
from __future__ import annotations

import json
import logging
import queue
import re
import struct
import sys
import threading
import time
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

import numpy as np

from fisch_macro.core import clips, replay

log = logging.getLogger("fisch_macro")

MAX_WAITING = 16            # frames waiting to be packed; more are skipped, so memory stays small
MAX_JOBS = 4                # finished recordings waiting for their frames to be read again
REEL_FPS = 30               # frames kept per second at most
CAST_FPS = 60               # the power bar is quick, and its cut-out is small
CAST_WHOLE_FPS = 5          # ... while the bar isn't found yet and the whole window is looked at
MAX_FRAMES = 1500           # of one recording (a reel that never ends)
QUALITY = 72                # JPEG
CAST_SIZE = (480, 400)      # a cast's picture, width and height
REEL_W = 960                # a reel's picture is at most this wide
FOOT = 44                   # height of the strip under each picture


@dataclass
class Take:
    """One recording: a cast or a reel."""
    kind: str                                   # "cast" or "reel"
    began: float                                # time.monotonic
    when: datetime
    info: dict = field(default_factory=dict)
    frames: list[bytes] = field(default_factory=list)      # JPEGs of just the game, one per row
    rows: list[dict] = field(default_factory=list)
    skipped: int = 0
    box: tuple[int, int, int, int] | None = None           # reel: the part of the frame kept (x, y, w, h)
    factor: float = 1.0                                    # ... and how much it was shrunk
    size: tuple[int, int] = CAST_SIZE                      # picture size without the strip
    last_at: float = 0.0
    ended: bool = False


def _reading(r) -> dict | None:
    """A vision.ReelReading in frame pixels."""
    if r is None:
        return None
    return {"track": [r.track.left, r.track.right, r.track.top, r.track.bottom], "fish": r.fish_x,
            "bar": None if r.bar_left is None else [r.bar_left, r.bar_right], "progress": r.progress}


class Recorder:
    """What the fishing thread talks to. Every method returns at once and never raises on a full queue."""

    def __init__(self):
        self.on = False
        self.take: Take | None = None
        self._note: dict = {}
        self._writer: Writer | None = None
        self._last: Take | None = None      # the last reel, held back until it is known what came after it
        self._cast: bool | None = None      # the macro cast since the last reel (None: can't tell)
        self.uncast = False                 # every reel comes by itself now (a Terminus run): no cast is missing

    # ------------------------------------------------------------ any thread's checks
    @property
    def recording(self) -> bool:
        return self.take is not None

    def _begin(self, kind: str, info: dict) -> Take | None:
        self._close()
        if not self.on:
            return None
        if self._writer is None:
            self._writer = writer()
        self.take = Take(kind, time.monotonic(), datetime.now(), dict(info))
        self._writer.busy(True)
        return self.take

    def _put(self, img, row: dict, spot) -> None:
        t = self.take
        if len(t.rows) + t.skipped >= MAX_FRAMES or not self._writer.frame(t, img, row, spot):
            t.skipped += 1

    def _end(self, **info) -> None:
        take, self.take = self.take, None
        if take is None:
            return
        take.info.update(info)
        take.info["seconds"] = round(time.monotonic() - take.began, 2)
        if take.kind == "reel":
            self._last = take               # handed over once the next cast or reel begins
        else:
            self._writer.end(take)
        self._writer.busy(False)

    def _close(self) -> None:
        if self.take is not None:
            self._end(ok=None, reason="interrupted")
        self._hand_over()

    def _hand_over(self) -> None:
        if self._last is not None:
            self._writer.end(self._last)
            self._last = None

    def stop(self) -> None:
        """Whatever was being recorded ends here (stopped, paused, focus lost): it still counts."""
        self._close()
        self._cast = None                   # you may cast by hand now

    def cast_made(self) -> None:
        """The macro is casting (in any way): the next reel is meant to come."""
        self._hand_over()
        self._cast = True

    # ------------------------------------------------------------ casts
    def begin_cast(self, info) -> None:
        """info(): facts about the rod, only asked for when recording."""
        if self.on:
            self._begin("cast", info())

    def cast_frame(self, img, offset: tuple[int, int], bar, after: bool = False) -> None:
        """A frame looked at for the power bar. offset: where img starts in the watched region, in which
        `bar` (vision.PowerBar or None) is given. after: the button was already let go."""
        t = self.take
        if t is None or t.kind != "cast" or img is None:
            return
        now = time.monotonic()
        spot = None
        if bar is not None:
            x, y = bar.x - offset[0], bar.top - offset[1]
            spot = (x, y, bar.bottom - bar.top)
            if not after:
                t.info["bar_at"] = [bar.x, bar.top, bar.bottom]
        if t.info.get("bar_at") and (bar is None or after):
            # Once let go, the bar stays where it was: something else read as one must not move the picture.
            x, top, bottom = t.info["bar_at"]
            spot = (x - offset[0], top - offset[1], bottom - top)
        if now - t.last_at < 1 / (CAST_FPS if spot else CAST_WHOLE_FPS):
            return
        t.last_at = now
        self._put(img, {"t": round(now - t.began, 3), "held": not after,
                        "fill": None if bar is None else round(float(bar.fill), 3),
                        "green": bool(bar is not None and bar.green)}, spot)

    def let_go(self, trigger: str) -> None:
        if self.take is not None and self.take.kind == "cast":
            self.take.info["let_go"] = round(time.monotonic() - self.take.began, 3)
            self.take.info["trigger"] = trigger

    def end_cast(self, perfect: bool | None, seen: bool) -> None:
        if self.take is not None and self.take.kind == "cast":
            self._end(ok=perfect, bar_seen=seen)

    # ------------------------------------------------------------ reels
    def grabbed(self) -> None:
        """A reel frame was grabbed just now. What note() adds belongs to this frame."""
        if self.on:
            self._note = {"at": time.monotonic()}

    def note(self, **what) -> None:
        self._note.update(what)

    def reel_frame(self, img, readings: list, held: list, guesses: list, changed_at: float, info) -> None:
        """A reel frame that was read and acted on. info(): facts about the rod, asked for once per reel."""
        if not self.on or img is None:
            return
        t = self.take
        if t is None or t.kind != "reel":
            if not any(readings):
                return
            alone = self._cast is False and not self.uncast     # a fish is on, but the macro never cast for it
            if alone and self._last is not None:
                self._last.info["instant_cast"] = True      # its last clicks are what cast
                alone = False
            if (t := self._begin("reel", info())) is None:
                return
            if alone:
                t.info["instant_cast"] = True
            t.began = self._note.get("at", t.began)
        now = time.monotonic()
        at = self._note.get("at", now)
        if at - t.last_at < 0.8 / REEL_FPS:         # (0.8: a loop running at just this rate loses none)
            return
        t.last_at = at
        row = {"t": round(at - t.began, 3), "acted": round(now - at, 3), "held": list(held),
               "read": [_reading(r) for r in readings], "used": [_reading(g) for g in guesses or []],
               "changed": round(changed_at - t.began, 3) if changed_at >= t.began else None}
        row.update({k: v for k, v in self._note.items() if k != "at"})
        self._put(img, row, None)

    def end_reel(self, ok: bool, reason: str, **facts) -> bool:
        """The reel is over (or the shaking, without a reel). True if there was a recording of it."""
        self._cast = False
        if self.take is None or self.take.kind != "reel":
            return False
        self._end(ok=ok, reason=reason, **facts)
        return True


# ------------------------------------------------------------------ helper thread
class Writer:
    """Packs frames while a recording runs, and reads and saves finished ones when none does."""

    def __init__(self):
        self._q: queue.Queue = queue.Queue()
        self._waiting = 0               # frames in the queue
        self._lock = threading.Lock()
        self._busy = False
        self._jobs: list = []           # generators, each one still frame per step
        self._idle = threading.Event()
        self._idle.set()
        self._thread = threading.Thread(target=self._run, name="recordings", daemon=True)
        self._thread.start()

    # called by the fishing thread
    def busy(self, on: bool) -> None:
        self._busy = on

    def frame(self, take: Take, img, row: dict, spot) -> bool:
        with self._lock:
            if self._waiting >= MAX_WAITING:
                return False
            self._waiting += 1
        self._q.put(("frame", take, img, row, spot))
        return True

    def end(self, take: Take) -> None:
        self._idle.clear()
        self._q.put(("end", take, None, None, None))

    def join(self, timeout: float = 30) -> bool:
        """Waits until every finished recording is saved (for tests, and before the app closes)."""
        return self._idle.wait(timeout)

    # on the helper thread
    def _run(self) -> None:
        _step_back()
        while True:
            try:
                self._step()
            except Exception as exc:        # a recording must never take the macro down with it
                log.warning("Could not make a recording: %s", exc, exc_info=True)

    def _step(self) -> None:
        # Frames always come first. Finished recordings only get time while no cast or reel is under
        # way, one still frame at a time, so a new cast never waits for more than one.
        work = bool(self._jobs) and (not self._busy or len(self._jobs) > MAX_JOBS)
        try:
            what, take, img, row, spot = self._q.get(timeout=0.002 if work else 0.25)
        except queue.Empty:
            if work:
                job = self._jobs[0]
                try:
                    next(job)
                except StopIteration:
                    self._jobs.remove(job)
                except Exception:
                    self._jobs.remove(job)
                    raise
            if not self._jobs and self._q.empty():
                self._idle.set()
            return
        if what == "frame":
            with self._lock:
                self._waiting -= 1
            _pack(take, img, row, spot)
            return
        # Too many waiting (instant bites, one after another): save this one without the second look.
        self._jobs.append(finish(take, again=len(self._jobs) < MAX_JOBS))


def _step_back() -> None:
    """Lets Windows run everything else first, the game and the fishing thread above all."""
    if sys.platform == "win32":
        import ctypes
        kernel = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel.GetCurrentThread.restype = ctypes.c_void_p
        kernel.SetThreadPriority(ctypes.c_void_p(kernel.GetCurrentThread()), -1)     # below normal


_writer: Writer | None = None
_writer_lock = threading.Lock()


def writer() -> Writer:
    global _writer
    with _writer_lock:
        if _writer is None:
            _writer = Writer()
        return _writer


# ------------------------------------------------------------------ pictures
def _shift(r: dict | None, x: float, y: float, f: float) -> dict | None:
    """A reading moved from frame pixels to the kept picture's."""
    if r is None:
        return None
    left, right, top, bottom = r["track"]
    return {"track": [round((left - x) * f, 1), round((right - x) * f, 1),
                      round((top - y) * f, 1), round((bottom - y) * f, 1)],
            "fish": None if r["fish"] is None else round((float(r["fish"]) - x) * f, 1),
            "bar": None if r["bar"] is None else [round((float(v) - x) * f, 1) for v in r["bar"]],
            "progress": None if r["progress"] is None else round(float(r["progress"]), 3)}


def _pack(take: Take, img, row: dict, spot) -> None:
    import cv2
    if take.kind == "reel":
        if take.box is None:
            _frame_reel(take, img, row)
        x, y, w, h = take.box
        part = img[y:y + h, x:x + w]
        for key in ("read", "used"):
            row[key] = [_shift(r, x, y, take.factor) for r in row[key]]
        if isinstance(row.get("aim"), (int, float)):
            row["aim"] = round(float(row["aim"]), 3)
    else:
        part = img
        if spot is not None:
            x, y, bar_h = spot
            hi, wi = img.shape[:2]
            half_h = int(bar_h * 0.75) + 20
            # Narrow on purpose: the names over players' heads and the chat stay out of it.
            half_w = max(30, int(bar_h * 0.3))
            cy = y + bar_h // 2
            part = img[max(0, cy - half_h):min(hi, cy + half_h), max(0, x - half_w):min(wi, x + half_w)]
        else:
            row["whole"] = True
            f = CAST_SIZE[0] / max(1, img.shape[1])
            part = cv2.resize(img, None, fx=f, fy=f, interpolation=cv2.INTER_AREA) if f < 1 else img
    if part.size == 0:
        take.skipped += 1
        return
    if take.kind == "reel" and take.factor < 1:
        part = cv2.resize(part, take.size, interpolation=cv2.INTER_AREA)
    # As it is: the strip below it is only drawn for recordings that get saved (see _still).
    ok, data = cv2.imencode(".jpg", part, [cv2.IMWRITE_JPEG_QUALITY, QUALITY])
    if ok:
        take.frames.append(data.tobytes())
        take.rows.append(row)


def _still(take: Take, i: int) -> bytes:
    """Frame i as it goes in the clip: the picture with the strip below it."""
    import cv2
    part = cv2.imdecode(np.frombuffer(take.frames[i], np.uint8), cv2.IMREAD_COLOR)
    w, h = take.size
    canvas = np.zeros((h + FOOT, w, 3), np.uint8)
    if take.kind == "cast":
        f = min(w / part.shape[1], h / part.shape[0], 2.0)
        nw, nh = max(1, min(w, int(part.shape[1] * f))), max(1, min(h, int(part.shape[0] * f)))
        part = cv2.resize(part, (nw, nh), interpolation=cv2.INTER_AREA if f < 1 else cv2.INTER_LINEAR)
        x0, y0 = (w - nw) // 2, (h - nh) // 2
    else:
        part = part[:h, :w]                 # (positions in it count from its left top corner)
        x0 = y0 = 0
    canvas[y0:y0 + part.shape[0], x0:x0 + part.shape[1]] = part
    _foot(canvas, take, take.rows[i], h)
    return cv2.imencode(".jpg", canvas, [cv2.IMWRITE_JPEG_QUALITY, QUALITY])[1].tobytes()


def _frame_reel(take: Take, img, row: dict) -> None:
    """The part of the frame to keep: around the reel (or both reels) in the first frame."""
    tracks = [r["track"] for r in row["read"] if r is not None]
    h, w = img.shape[:2]
    if len(row["read"]) > 1:                    # two reels: the second one may not be read yet
        left, right = 0, w
    else:
        left, right = min(t[0] for t in tracks), max(t[1] for t in tracks)
        side = int(0.1 * (right - left))
        left, right = left - side, right + side
    top, bottom = min(t[2] for t in tracks), max(t[3] for t in tracks)
    tall = max(20, bottom - top)
    x0, x1 = max(0, int(left)), min(w, int(right))
    y0, y1 = max(0, int(top - 3 * tall)), min(h, int(bottom + 2.6 * tall))
    take.box = (x0, y0, max(1, x1 - x0), max(1, y1 - y0))
    take.factor = min(1.0, REEL_W / take.box[2])
    # Even sizes: some video players refuse odd ones.
    take.size = (max(2, int(take.box[2] * take.factor)) & ~1, max(2, int(take.box[3] * take.factor)) & ~1)


WHITE, GREY, GREEN, YELLOW, RED, PINK = ((255, 255, 255), (150, 150, 150), (110, 220, 110), (60, 210, 255),
                                         (80, 80, 255), (220, 130, 255))


def _text(img, s: str, x: float, y: float, color=WHITE, size: float = 0.42) -> None:
    import cv2
    cv2.putText(img, s.encode("ascii", "replace").decode(), (int(x), int(y)), cv2.FONT_HERSHEY_SIMPLEX, size,
                color, 1, cv2.LINE_AA)


def _foot(canvas, take: Take, row: dict, y: int) -> None:
    """The strip under a picture: where the macro read the bar and the fish, right below where they are,
    and what the button did. The picture itself is left alone, so it can be read again."""
    import cv2
    held = row["held"] if isinstance(row["held"], list) else [row["held"]]
    words = f"{row['t']:.2f}s  {' + '.join('HOLD' if h else 'let go' for h in held)}"
    if take.kind == "cast":
        fill = row["fill"]
        words += "  no power bar read" if fill is None else f"  fill read {fill * 100:.0f}%"
        words += "  GREEN" if row["green"] else ""
    for i, r in enumerate(row.get("read", [])):
        if r is None:
            words += "  nothing read"
            continue
        left, right, _top, _bottom = r["track"]
        cv2.line(canvas, (int(left), y + 9), (int(right), y + 9), GREY, 1)
        if r["bar"] is not None:
            on = held[i] if i < len(held) else False
            cv2.rectangle(canvas, (int(r["bar"][0]), y + 4), (int(r["bar"][1]), y + 14), GREEN if on else WHITE, -1)
        else:
            words += "  no bar read"
        if r["fish"] is not None:
            cv2.rectangle(canvas, (int(r["fish"]) - 2, y + 1), (int(r["fish"]) + 2, y + 18), YELLOW, -1)
        if r["progress"] is not None:
            words += f"  progress {r['progress'] * 100:.0f}%"
    _text(canvas, words, 8, y + 36, GREEN if any(held) else WHITE)


# ------------------------------------------------------------------ saving
def finish(take: Take, again: bool = True):
    """Reads a finished recording again, names what went wrong, counts it, and saves it if it is worth
    keeping. A generator: each step is one still frame's worth of work."""
    if len(take.frames) < 3:
        return                      # stopped as soon as it began: nothing to see
    second = None
    if again and take.kind == "reel":
        second = yield from replay.look_again(take.frames, take.rows)
    problems = replay.judge(take.kind, take.rows, take.info, second)
    rod = take.info.get("rod") or ""
    if take.info.get("reason") != "interrupted" or problems:
        clips.count(take.kind, rod, [p.name for p in problems])
    if not problems:
        return
    main = problems[0]
    if not clips.wanted(rod, main.name, main.clear):
        return                      # counted, and there are clips enough that show it
    yield
    stills = []
    for i in range(len(take.frames)):
        stills.append(_still(take, i))
        yield
    picture = _overview(take, stills, problems, second)
    yield
    slug = re.sub(r"[^a-z0-9]+", "-", main.name.lower()).strip("-")
    name = f"{take.when:%Y%m%d-%H%M%S}-{take.kind}-{slug}"
    folder = clips.folder() / name
    doc = {"kind": take.kind, "problems": [{"name": p.name, "text": p.text, "at": p.at} for p in problems],
           "info": take.info, "frames_skipped": take.skipped, "read_again": second is not None,
           "picture_size": list(take.size), "rows": take.rows}
    if second is not None:
        for row, s in zip(doc["rows"], second):
            row["again"] = s
    try:
        folder.mkdir(parents=True, exist_ok=True)
        (folder / "overview.jpg").write_bytes(picture)
        write_avi(folder / "clip.avi", stills, (take.size[0], take.size[1] + FOOT), _rate(take.rows))
        yield
        (folder / "frames.json").write_text(json.dumps(doc, separators=(",", ":"), default=float), encoding="utf-8")
        if any(r.get("whole") for r in take.rows):
            (folder / "whole-window").write_text("Shows the whole game window, so it stays out of problem reports.\n",
                                                 encoding="utf-8")
        clips.add(name, rod, main.name, main.text, main.clear)
    except OSError as exc:
        log.warning("Could not save a recording: %s", exc)
        return
    log.info("Recorded what went wrong in this %s: %s (%s)", take.kind, "; ".join(p.text for p in problems), name)


def _rate(rows: list[dict]) -> float:
    span = rows[-1]["t"] - rows[0]["t"] if len(rows) > 1 else 0
    return max(1.0, min(60.0, (len(rows) - 1) / span)) if span > 0 else 10.0


def write_avi(path: Path, frames: list[bytes], size: tuple[int, int], fps: float) -> None:
    """JPEG frames as a Motion JPEG video, which Windows plays by itself. The frames go in as they are,
    so saving takes no time to speak of."""
    def chunk(tag: bytes, data: bytes) -> bytes:
        return tag + struct.pack("<I", len(data)) + data + b"\0" * (len(data) % 2)

    def group(kind: bytes, data: bytes) -> bytes:
        return chunk(b"LIST", kind + data)

    w, h = size
    n, biggest = len(frames), max(len(f) for f in frames)
    main = struct.pack("<14I", int(1e6 / fps), int(biggest * fps), 0, 0x10, n, 0, 1, biggest, w, h, 0, 0, 0, 0)
    stream = struct.pack("<4s4sIHHIIIIIIII4H", b"vids", b"MJPG", 0, 0, 0, 0, 1000, int(fps * 1000), 0, n, biggest,
                         0xFFFFFFFF, 0, 0, 0, w, h)
    look = struct.pack("<IiiHH4sIiiII", 40, w, h, 1, 24, b"MJPG", w * h * 3, 0, 0, 0, 0)
    head = group(b"hdrl", chunk(b"avih", main) + group(b"strl", chunk(b"strh", stream) + chunk(b"strf", look)))
    index, at = [], 4
    for f in frames:
        index.append(struct.pack("<4sIII", b"00dc", 0x10, at, len(f)))
        at += 8 + len(f) + len(f) % 2
    idx = chunk(b"idx1", b"".join(index))
    movi = b"LIST" + struct.pack("<I", at) + b"movi"
    with path.open("wb") as out:
        out.write(b"RIFF" + struct.pack("<I", 4 + len(head) + 8 + at + len(idx)) + b"AVI ")
        out.write(head + movi)
        for f in frames:
            out.write(chunk(b"00dc", f))
        out.write(idx)


# ------------------------------------------------------------------ the overview picture
def _overview(take: Take, stills: list[bytes], problems: list, second) -> bytes:
    """What went wrong in words, the worst moments, and a chart of the whole recording."""
    import cv2
    w, h = take.size[0], take.size[1] + FOOT
    picks: list[tuple[int, str]] = []
    for p in problems:
        if p.at is not None and len(picks) < 4:
            i = min(range(len(take.rows)), key=lambda k: abs(take.rows[k]["t"] - p.at))
            if all(abs(i - j) > 2 for j, _ in picks):
                picks.append((i, p.name))
    if not picks:
        picks = [(len(take.rows) // 2, "halfway")]
    lines = [p.text for p in problems]
    cols = 2 if take.kind == "cast" and len(picks) > 1 else 1
    width = max(960, w * cols)
    rows = -(-len(picks) // cols)
    top, chart = 34 + 20 * len(lines), 230
    out = np.full((top + rows * (h + 22) + chart, width, 3), 24, np.uint8)
    info = take.info
    title = f"{take.kind.capitalize()}, {take.when:%b %d %H:%M:%S}, {info.get('rod') or 'no rod picked'}, " \
            f"{info.get('seconds', 0):.1f} s, {len(take.rows)} frames"
    _text(out, title, 10, 20, WHITE, 0.5)
    for i, line in enumerate(lines):
        _text(out, "- " + line, 10, 42 + 20 * i, RED, 0.46)
    for n, (i, name) in enumerate(picks):
        x, y = (n % cols) * w, top + (n // cols) * (h + 22)
        img = cv2.imdecode(np.frombuffer(stills[i], np.uint8), cv2.IMREAD_COLOR)
        _text(out, f"{take.rows[i]['t']:.2f} s: {name}", x + 10, y + 15, YELLOW)
        out[y + 20:y + 20 + h, x:x + w] = img
        s = second[i] if second is not None else None
        if s is not None and s["bar"] is not None:      # where the bar really was, just over the strip
            yb = y + 20 + take.size[1] - 4
            cv2.line(out, (x + int(s["bar"][0]), yb), (x + int(s["bar"][1]), yb), PINK, 3)
    _chart(out[-chart:], take, second)
    return cv2.imencode(".jpg", out, [cv2.IMWRITE_JPEG_QUALITY, 85])[1].tobytes()


def _chart(area, take: Take, second) -> None:
    """Reel: where the fish and the bar were on the track over time, with the button below. Cast: the fill."""
    import cv2
    x0, x1, y0, y1 = 60, area.shape[1] - 12, 26, area.shape[0] - 44
    end = max(0.1, take.rows[-1]["t"])
    X = lambda t: int(x0 + (x1 - x0) * t / end)                 # noqa: E731
    cv2.rectangle(area, (x0, y0), (x1, y1), (60, 60, 60), 1)
    for s in range(int(end) + 1):
        _text(area, f"{s}s", X(s) - 6, area.shape[0] - 6, GREY, 0.36)
    times = [r["t"] for r in take.rows] + [end]
    go = take.info.get("let_go") if take.kind == "cast" else None
    for i, r in enumerate(take.rows):
        if r["held"] is True or (isinstance(r["held"], list) and any(r["held"])):
            until = times[i + 1] if go is None else max(times[i], min(times[i + 1], go))
            cv2.rectangle(area, (X(times[i]), y1 + 6), (max(X(times[i]), X(until) - 1), y1 + 18), GREEN, -1)
    _text(area, "button", 6, y1 + 17, GREEN, 0.36)
    if take.kind == "cast":
        Y = lambda v: int(y1 - (y1 - y0) * min(1.0, max(0.0, v)))     # noqa: E731
        _text(area, "How full the power bar was read. Line: where the macro let go", x0, 17)
        pts = [(X(r["t"]), Y(r["fill"])) for r in take.rows if r["fill"] is not None]
        for a, b in zip(pts, pts[1:]):
            cv2.line(area, a, b, WHITE, 2, cv2.LINE_AA)
        if take.info.get("let_go") is not None:
            cv2.line(area, (X(take.info["let_go"]), y0), (X(take.info["let_go"]), y1), RED, 1)
        return
    _text(area, "Left to right of the track, from top to bottom", x0, 17)
    _text(area, "bar as read", x0 + 370, 17, GREY)
    _text(area, "fish as read", x0 + 470, 17, YELLOW)
    if second is not None:
        _text(area, "edges of the bar read again afterwards", x0 + 570, 17, PINK)
    fish = []
    for i, r in enumerate(take.rows):
        read = r["read"][0] if r["read"] else None
        s = replay.share(read)
        if s is None:
            continue
        Y = lambda v: int(y0 + (y1 - y0) * min(1.0, max(0.0, v)))     # noqa: E731
        if s[1] is not None:
            cv2.rectangle(area, (X(times[i]), Y(s[1])), (max(X(times[i]), X(times[i + 1])), Y(s[2])), (95, 95, 95), -1)
        if s[0] is not None:
            fish.append((X(times[i]), Y(s[0])))
        if second is not None and second[i] is not None and second[i]["bar"] is not None:
            left, right = read["track"][:2]
            for edge in second[i]["bar"]:
                cv2.circle(area, (X(times[i]), Y((edge - left) / max(1.0, right - left))), 1, PINK, -1)
    for a, b in zip(fish, fish[1:]):
        cv2.line(area, a, b, YELLOW, 2, cv2.LINE_AA)
