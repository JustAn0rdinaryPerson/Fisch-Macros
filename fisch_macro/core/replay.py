"""Goes through a recording (core/recorder.py) frame by frame and names what went wrong in it.

look_again() finds the bar in every still frame a second time, with hindsight: the whole recording tells how
wide this reel's bar is, and each frame is then searched for the place where a bar of just that width
fits. The live readers can't do that, since they only know the frames so far, and it works another way
than they do. Where the two differ, the macro misread the screen, which its own log can never show.

judge() then names the problems, worst first. It only describes; nothing here changes how the macro plays.
"""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np

SAME_WIDTH = 0.06           # bar widths this close to the usual one agree with it (share of it)
MIN_AGREE = 0.4             # share of the frames that must agree before the second look trusts them
MIN_FRAMES = 12
SURE = 0.6                  # how much of a track's colors a bar in one place must explain
MIN_SAME = 0.6              # share of the frames where it must agree with what was read live
OFF = 0.06                  # share of the track the two readings of a bar edge may differ


@dataclass
class Problem:
    name: str               # short, also used in the folder's name
    text: str
    at: float | None = None     # seconds in, for the picture
    weight: float = 0.0         # how much it matters, to put the worst first
    clear: float = 0.5          # how plainly this recording shows it, 0 to 1: the clearest clips are kept


CAST_PROBLEMS = ("power bar not found", "fill never reached the top", "not perfect")


def share(read: dict | None) -> tuple | None:
    """(fish, bar left, bar right) as shares of the track, each None if it wasn't read."""
    if read is None:
        return None
    left, right = read["track"][:2]
    w = max(1.0, right - left)
    bar = read["bar"] or (None, None)
    return tuple(None if v is None else (v - left) / w for v in (read["fish"], *bar))


# ------------------------------------------------------------------ the second look
def look_again(frames: list[bytes], rows: list[dict]):
    """A generator that yields between still frames and returns one {"bar": [left, right] or None} per
    frame (picture pixels), or None when this reel can't be read that way: two reels, or a bar that
    keeps changing size."""
    import cv2
    reads = [r["read"][0] if len(r["read"]) == 1 else None for r in rows]
    good = [i for i, r in enumerate(reads) if r is not None and r["bar"] is not None]
    if len(good) < MIN_FRAMES:
        return None
    widths = np.array([reads[i]["bar"][1] - reads[i]["bar"][0] for i in good])
    usual = float(np.median(widths))
    agree = [i for i, w in zip(good, widths) if abs(w - usual) <= SAME_WIDTH * usual]
    if usual < 12 or len(agree) < MIN_AGREE * len(good) or len(agree) < MIN_FRAMES:
        return None
    left, right = (float(np.median([reads[i]["track"][k] for i in good])) for k in (0, 1))
    width = int(round(usual))

    out, both, same = [], 0, 0
    for i, r in enumerate(reads):
        img = cv2.imdecode(np.frombuffer(frames[i], np.uint8), cv2.IMREAD_COLOR)
        t = (r or reads[agree[0]])["track"]
        strip = img[max(0, int(t[2]) + 2):int(t[3]) - 2, max(0, int(left)):int(right) + 1]
        x, sure = _bar_at(strip, width) if strip.shape[0] >= 4 and strip.shape[1] > width else (0, 0.0)
        bar = [int(left) + x, int(left) + x + width] if sure >= SURE else None
        out.append({"bar": bar, "sure": round(sure, 2)})
        if bar is not None and r is not None and r["bar"] is not None:
            both += 1
            same += abs(bar[0] - r["bar"][0]) <= OFF * (right - left)
        yield
    # Only a reel it reads much like the live readers did can show where those slipped. Some bars (rainbow
    # ones, or with a picture on them) can't be told from the track this simply: then it says nothing.
    return out if both >= MIN_FRAMES and same >= MIN_SAME * both else None


def _bar_at(strip: np.ndarray, width: int) -> tuple[int, float]:
    """Where a bar this wide sits in a picture of the track: the place that best splits its columns into
    two colors, one inside the bar and one outside. Returns (left edge, how well that explains the
    picture, 0 to 1)."""
    cols = np.median(strip, axis=0).astype(np.float64)       # one color per column; thin lines drop out
    n, m = len(cols), len(cols) - width
    total = np.vstack([np.zeros((1, 3)), np.cumsum(cols, axis=0)])
    inside = total[width:] - total[:m + 1]
    outside = total[-1] - inside
    mean = cols.mean(axis=0)
    spread = float(((cols - mean) ** 2).sum())
    if spread < n * 4:
        return 0, 0.0                               # nothing but one color
    between = (width * (inside / width - mean) ** 2 + m * (outside / max(1, m) - mean) ** 2).sum(axis=1)
    x = int(np.argmax(between))
    return x, float(between[x]) / spread


# ------------------------------------------------------------------ what went wrong
def judge(kind: str, rows: list[dict], info: dict, second=None) -> list[Problem]:
    found = _judge_cast(rows, info) if kind == "cast" else _judge_reel(rows, info, second)
    return sorted(found, key=lambda p: -p.weight)


def _judge_cast(rows: list[dict], info: dict) -> list[Problem]:
    if info.get("reason") == "interrupted":
        return []
    if not info.get("bar_seen"):
        return [Problem("power bar not found", "The power bar was never found on screen", rows[-1]["t"], 100)]
    if info.get("ok") is not False:
        return []
    go = info.get("let_go") or 0.0
    before = [r for r in rows if r["held"] and r["fill"] is not None]
    after = [r for r in rows if not r["held"] and r["fill"] is not None]
    if not info.get("trigger"):
        top = max((r["fill"] for r in before), default=0)
        return [Problem("fill never reached the top", f"The fill never read as touching the Perfect zone (highest "
                        f"{top * 100:.0f}%), so the cast was let go by the timer", go, 100)]
    text = "Not a Perfect cast"
    if before:
        text += f": let go at {go:.2f} s when the fill read {before[-1]['fill'] * 100:.0f}%"
        gap = go - before[-1]["t"]
        if gap > 0.05:
            text += f" ({gap * 1000:.0f} ms earlier)"
    # The fill stands still soon after the button is let go. The game's text drawn over the bar makes it read
    # far lower, so those readings don't count.
    top = max((r["fill"] for r in after), default=0)
    stop = next((r for r in reversed(after) if r["fill"] > top - 0.25), None)
    if stop:
        text += f", and it stopped at {stop['fill'] * 100:.0f}%"
    miss = 1 - stop["fill"] if stop else 0.0
    return [Problem("not perfect", text, stop["t"] if stop else go, 90, min(1.0, 0.5 + miss))]


def _times(n: int) -> str:
    return "once" if n == 1 else f"{n} times"


def _runs(flags: list[bool], times: list[float], least: float) -> list[tuple[float, float]]:
    """(start, end) of every stretch where the flag holds for at least `least` seconds."""
    out, start = [], None
    for i, on in enumerate(flags + [False]):
        if on and start is None:
            start = i
        elif not on and start is not None:
            end = times[min(i, len(times) - 1)]
            if end - times[start] >= least:
                out.append((times[start], end))
            start = None
    return out


def _judge_reel(rows: list[dict], info: dict, second) -> list[Problem]:
    out: list[Problem] = []
    times = [r["t"] for r in rows]
    if info.get("ok") is False:
        out.append(Problem(info.get("reason") or "failed", f"The catch failed: {info.get('reason') or 'unknown'}",
                           times[-1], 100, 1.0))
    if info.get("instant_cast"):
        full = next((r["t"] for r in rows if r["read"] and (r["read"][0] or {}).get("progress") is not None
                     and r["read"][0]["progress"] >= 0.95), None)
        late = [t for t in press_times(rows) if full is not None and t > full]
        text = "The next fish was on without the macro casting for it: a click went through as an instant cast"
        if late:
            text += f" (it clicked {_times(len(late))} more after this reel was full)"
        out.append(Problem("instant cast after a catch", text, late[0] if late else times[-1], 95, 1.0 if late else 0.5))
    one = all(len(r["read"]) == 1 for r in rows)
    # Once the bar is full the macro lets go on purpose and waits for the reel to close.
    playing = [not r.get("done") for r in rows]
    pos = [share(r["read"][0]) if one else None for r in rows]
    if second is not None:
        out += _misread(rows, second, pos, times)
        # From here on, go by where the bar really was.
        pos = [p if p is None or s["bar"] is None else
               (p[0], *(share({**r["read"][0], "bar": s["bar"]})[1:])) for p, s, r in zip(pos, second, rows)]
    whole = [p is not None and None not in p for p in pos]
    if one and sum(whole) >= MIN_FRAMES:
        out += _off_the_fish(rows, pos, whole, playing, times)
        out += _size(pos, whole, info, times, second)
    lost = _runs([p is None and on for p, on in zip(pos, playing)], times, 0.3) if one else []
    if lost:
        out.append(Problem("reel lost", f"The reel wasn't found for {sum(b - a for a, b in lost):.1f} s "
                           f"({_times(len(lost))})", lost[0][0], 60))
    out += _clicks(rows, pos, times)
    gaps = [b - a for a, b in zip(times, times[1:])]
    if len(gaps) >= MIN_FRAMES:
        slow = max(gaps)
        if slow >= 0.25:
            i = gaps.index(slow)
            out.append(Problem("froze", f"The macro saw nothing new for {slow:.2f} s", times[i + 1], 45))
    return out


def _misread(rows, second, pos, times) -> list[Problem]:
    """Frames where the bar was not where the macro read it."""
    bad, worst, at, both = 0, 0.0, None, 0
    for r, s, p, t in zip(rows, second, pos, times):
        if s["bar"] is None or p is None or p[1] is None:
            continue
        both += 1
        true = share({**r["read"][0], "bar": s["bar"]})
        off = max(abs(true[1] - p[1]), abs(true[2] - p[2]))
        if off > OFF:
            bad += 1
            if off > worst:
                worst, at = off, t
    if both < MIN_FRAMES or bad < max(3, 0.03 * both):
        return []
    return [Problem("bar misread", f"The bar was read in the wrong place in {bad} of {both} frames (worst: "
                    f"{worst * 100:.0f}% of the track off)", at, 80 * min(1.0, 0.5 + 2 * bad / both),
                    min(1.0, bad / both + worst))]


def _off_the_fish(rows, pos, whole, playing, times) -> list[Problem]:
    out = []
    use = [w and on for w, on in zip(whole, playing)]
    outside = [u and not p[1] <= p[0] <= p[2] for u, p in zip(use, pos)]
    away = _runs(outside, times, 0.25)
    if away:
        longest = max(away, key=lambda r: r[1] - r[0])
        out.append(Problem("fish outside the bar", f"The fish was outside the bar {_times(len(away))}, for "
                           f"{sum(b - a for a, b in away):.1f} s in all", sum(longest) / 2, 70,
                           min(1.0, sum(b - a for a, b in away) / 3)))
    wrong = []
    for r, o, p in zip(rows, outside, pos):
        right = bool(r["held"][0]) != bool(r.get("reversed"))       # which way the button pushes the bar
        wrong.append(o and right == (p[0] < p[1]))
    turned = _runs(wrong, times, 0.25)
    if turned:
        out.append(Problem("wrong way", f"The button pushed the bar away from the fish for "
                           f"{sum(b - a for a, b in turned):.1f} s", turned[0][0], 75,
                           min(1.0, sum(b - a for a, b in turned) / 2)))
    mid = [max(0.0, 1 - abs(p[0] - (p[1] + p[2]) / 2) / max(1e-6, (p[2] - p[1]) / 2)) for u, p in zip(use, pos) if u]
    if len(mid) >= MIN_FRAMES and sum(mid) / len(mid) < 0.6:
        i = min((i for i, u in enumerate(use) if u), key=lambda i: -abs(pos[i][0] - (pos[i][1] + pos[i][2]) / 2))
        out.append(Problem("bar off center", f"The fish was {100 * sum(mid) / len(mid):.0f}% centered in the bar on "
                           "average (100% is the middle, 0% the edge)", times[i], 40, 1 - sum(mid) / len(mid)))
    return out


def _size(pos, whole, info, times, second) -> list[Problem]:
    """A bar read at a size that can't be right."""
    widths = [p[2] - p[1] for p, w in zip(pos, whole) if w]
    usual = float(np.median(widths))
    expected = info.get("bar_share")
    if expected and usual > 1.3 * expected:
        return [Problem("bar read too wide", f"The bar was read as {usual * 100:.0f}% of the track, but this rod's "
                        f"is {expected * 100:.0f}%", times[whole.index(True)], 65)]
    if second is not None:
        return []                           # (already told as misread)
    jumps = [i for i in range(1, len(pos)) if whole[i] and whole[i - 1]
             and abs((pos[i][2] - pos[i][1]) - (pos[i - 1][2] - pos[i - 1][1])) > 0.25 * usual]
    if len(jumps) < 3:
        return []
    return [Problem("bar size jumping", f"The bar's size jumped {_times(len(jumps))} from one frame to the next, so it "
                    "was probably misread", times[jumps[0]], 55)]


def _clicks(rows, pos, times) -> list[Problem]:
    """Rods played in a rhythm: were the clicks on time, and was the fish in the bar?"""
    beat = next((r["beat"] for r in reversed(rows) if r.get("beat")), None)
    if not beat:
        return []
    changes = click_times(rows)
    gaps = [(b - a, b) for a, b in zip(changes, changes[1:])]
    out = []
    late = [g for g in gaps if g[0] > 1.5 * beat]
    if len(gaps) >= 3 and len(late) >= 0.25 * len(gaps):
        slowest = max(late)
        out.append(Problem("clicks too slow", f"{len(late)} of {len(gaps)} presses and releases came late (every "
                           f"{sum(g for g, _ in gaps) / len(gaps):.2f} s on average, meant to be {beat:.2f} s, "
                           f"slowest {slowest[0]:.2f} s)", slowest[1], 72, len(late) / len(gaps)))
    # The passive answers every press and release with the fish in the bar. Counting its jumps on the progress
    # bar doesn't work: the bar glides, and at one click a beat they run together.
    on = [p[1] <= p[0] <= p[2] for t in changes for p in [_nearest(t, times, pos)] if p is not None]
    if len(on) >= 4 and sum(on) < 0.7 * len(on):
        out.append(Problem("clicks off the fish", f"Only {sum(on)} of {len(on)} presses and releases came with the "
                           "fish in the bar, and only those set off the passive", None, 50, 1 - sum(on) / len(on)))
    return out


def _nearest(t: float, times: list[float], pos: list) -> tuple | None:
    """Fish and bar in the frame closest to a moment, or None if they weren't read there."""
    i = min(range(len(times)), key=lambda i: abs(times[i] - t))
    p = pos[i]
    return None if p is None or None in p or abs(times[i] - t) > 0.2 else p


def click_times(rows: list[dict]) -> list[float]:
    """When the button went down or up, in seconds: the exact moment where the macro noted it."""
    out, last = [], None
    for r in rows:
        held = r["held"][0]
        if last is not None and held != last:
            out.append(r["changed"] if r.get("changed") is not None else r["t"])
        last = held
    return out


def press_times(rows: list[dict]) -> list[float]:
    """When the button went down, in seconds."""
    return [b["changed"] if b.get("changed") is not None else b["t"]
            for a, b in zip(rows, rows[1:]) if b["held"][0] and not a["held"][0]]
