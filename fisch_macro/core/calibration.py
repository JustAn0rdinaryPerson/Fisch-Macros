"""Records reels and learns each rod's reel look from them (see core/reellook.py).

The engine hands every few frames of a reel to a ReelLearner. After the reel, the learner works out
the rod's look again from the recent reels, in the background so fishing carries on, keeps the new
look if it reads the reels at least as well as the old one, and saves a few reference shots of the
rod (core/shots.py) so the look can be learned again later without new reels.

Frames stay in memory only, a few hundred at most; only the reference shots are written, into the
app's own debug_screenshots folder.
"""
from __future__ import annotations

import logging
import threading
import time
from typing import Callable

import numpy as np

from fisch_macro.core import reellook, shots
from fisch_macro.core.learnreport import LearnReport
from fisch_macro.core.reellook import Frame, ReelLook
from fisch_macro.core.vision import Track

log = logging.getLogger("fisch_macro")

POOL_MAX = 360          # frames kept from recent reels
PER_REEL_MAX = 90       # frames kept from one reel
MID_REEL_FRAMES = 20    # learn again mid-reel after this many new frames of it
LEARN_GOOD = 0.9        # a look that reads this share of the frames needs no more learning while fishing


class ReelLearner:
    def __init__(self, tuner=None, style: str = "", fish_color: str = "#454958", tolerance: int = 25,
                 on_change: Callable[[dict], None] | None = None, expected_width: float | None = None,
                 designs: tuple = ()):
        self.tuner = tuner
        # The bar width the rod's combined stats give (rod + enchants + affixes): a reference point for
        # the bar sizes calibration learns.
        self.expected_width = expected_width
        self.style = style
        self.designs = designs           # how the wiki shows this rod's reel (core/reeldesign.py)
        self.fish_color = fish_color
        self.tolerance = tolerance
        self.on_change = on_change or (lambda info: None)
        self.look: ReelLook | None = tuner.reel_look() if tuner else None
        self._lock = threading.Lock()
        self._pool: list[Frame] = []
        self._reel: list[Frame] = []
        self._reel_no = 0
        self._seen = 0
        self._thread: threading.Thread | None = None
        self.reels_learned = 0
        self.last_centered: float | None = None
        self.learning = False
        self._mid_at = 0
        self.report = LearnReport()      # what each cast taught it, for the calibration window
        self._notes_id = 0

    # ------------------------------------------------------------------ state
    @property
    def wanted(self) -> bool:
        """Recording is worth it: calibrating, nothing learned yet, or the look still misses a lot."""
        if self.tuner is None:
            return False
        if self.tuner.calibrating:
            return True
        if not self.tuner.learning:
            return False
        return self.look is None or self.look.score < LEARN_GOOD

    def info(self) -> dict:
        look = self.look
        return {"learning": self.learning, "reels_learned": self.reels_learned,
                "score": look.score if look else 0.0, "centered": look.centered if look else 0.0,
                "summary": look.summary() if look else "", "look": look,
                "last_centered": self.last_centered}

    # ------------------------------------------------------------------ recording
    def start_reel(self) -> None:
        self._reel = []
        self._seen = 0
        self._reel_no += 1
        self._mid_at = 0

    def record(self, img: np.ndarray, origin: tuple[int, int], track: Track | None, scale: float) -> None:
        """Keeps a crop of the frame around the track (or the usual reel spot)."""
        self._seen += 1
        stride = 1 + len(self._reel) // 30           # fewer frames the longer a reel goes on
        if self._seen % (2 * stride) or len(self._reel) >= PER_REEL_MAX:
            return
        h, w = img.shape[:2]
        if track is not None:
            cx, top, bottom = (track.left + track.right) / 2, track.top, track.bottom
        elif self.look is not None:
            t = self.look.track_at(scale, origin)
            cx, top, bottom = (t.left + t.right) / 2, t.top, t.bottom
        else:
            cx, top, bottom = w / 2, None, None
        half = int((reellook.REEL_TRACK_W / 2 + 70) * scale)
        x0, x1 = max(0, int(cx) - half), min(w, int(cx) + half)
        if top is None:
            y0, y1 = 0, h
        else:
            y0, y1 = max(0, top - int(110 * scale)), min(h, bottom + int(80 * scale))
        crop = np.ascontiguousarray(img[y0:y1, x0:x1, :3]).copy()
        known = None
        if track is not None:
            known = Track(track.top - y0, track.bottom - y0, track.left - x0, track.right - x0, track.solid)
        self._reel.append(Frame(crop, (origin[0] + x0, origin[1] + y0), reel=self._reel_no, known=known))

    def end_reel(self, scale: float, screen_h: int, profile: str = "", key: str = "",
                 force: bool = False, wait: bool = False) -> bool:
        """The reel is over: learn from it (in the background unless wait). Returns True if learning
        started."""
        frames, self._reel = self._reel, []
        if len(frames) < 10:
            return False
        with self._lock:
            self._pool.extend(frames)
            if len(self._pool) > POOL_MAX:
                self._pool = self._pool[-POOL_MAX:]
            pool = list(self._pool)
        if not (force or self.wanted):
            return False
        if self._thread is not None and self._thread.is_alive():
            if not wait:
                return False
            self._thread.join()
        self._thread = threading.Thread(target=self._learn, args=(pool, scale, screen_h, profile, key),
                                        name="reel-learning", daemon=True)
        self._thread.start()
        if wait:
            self._thread.join()
        return True

    def learn_now(self, scale: float, screen_h: int, profile: str = "", key: str = "") -> bool:
        """Mid-reel: learns from the recent reels plus this reel so far, in the background, so the
        macro reads the rod's reel better while it is still reeling (the reader picks up the new
        look on the next frame). Only while the look is missing or weak, or calibrating, and only
        once enough new frames of this reel came in."""
        if not self.wanted or len(self._reel) - self._mid_at < MID_REEL_FRAMES:
            return False
        if self._thread is not None and self._thread.is_alive():
            return False
        self._mid_at = len(self._reel)
        with self._lock:
            pool = (self._pool + self._reel)[-POOL_MAX:]
        self._thread = threading.Thread(target=self._learn, args=(pool, scale, screen_h, profile, key, False),
                                        name="reel-learning", daemon=True)
        self._thread.start()
        return True

    def learn_from_refs(self, folder, profile: str = "", key: str = "", wait: bool = False) -> bool:
        """Learns the look again from the rod's saved reference shots (no new reels needed)."""
        frames, scale = shots.load_refs(folder)
        if len(frames) < 4:
            return False
        # Reference shots are few: each counts as several frames.
        frames = [f for f in frames for _ in range(3)]
        self._thread = threading.Thread(target=self._learn, args=(frames, scale, None, profile, key, False, True),
                                        name="reel-learning", daemon=True)
        self._thread.start()
        if wait:
            self._thread.join()
        return True

    def _to_profile(self, look: ReelLook) -> None:
        """What was learned also goes into the rod's profile: the bar's colors and size (the general
        reader's hint) and, while calibrating, the fish line's color."""
        try:
            self.tuner.save_bar_scan(list(look.bar.colors[:3]), float(look.widths[0]) if look.widths else 0.0)
            if look.fish.colors and getattr(self.tuner, "calibrating", False):
                self.tuner.sample("detection.fish_line_color", look.fish.colors[0])
        except (AttributeError, TypeError, ValueError) as exc:
            log.debug("Could not copy the learned look into the profile: %s", exc)

    def wait(self, timeout: float | None = None) -> None:
        t = self._thread
        if t is not None and t.is_alive():
            t.join(timeout)

    # ------------------------------------------------------------------ learning
    def _tell(self, look, pool: list[Frame], scale: float, kept: bool = False) -> None:
        """After a cast: notes on what it learned that is new (for the calibration window and the log)."""
        try:
            recent = [f for f in pool if f.reel == self._reel_no] or pool
            notes = self.report.notes(look, recent, scale, kept)
        except Exception:  # a report must never stop learning
            log.exception("Could not describe what calibration learned")
            return
        for n in notes:
            log.info("Calibration: %s%s", n.title, f". {n.detail}" if n.detail else "")
        self._notes_id += 1
        info = self.info()
        info["notes"] = (self._notes_id, notes)
        self.on_change(info)

    def _learn(self, pool: list[Frame], scale: float, screen_h: int | None, profile: str, key: str,
               save_refs: bool = True, relabel: bool = False) -> None:
        self.learning = True
        self.on_change(self.info())
        started = time.monotonic()
        try:
            for f in pool:
                if f.track is None and f.bar is None and f.fish is None and not getattr(f, "_labeled", False):
                    lab = reellook.label(f.img, f.origin, scale, self.fish_color, self.tolerance, self.style,
                                         f.known, self.designs, self.expected_width)
                    f.track, f.bar, f.fish, f.exact, f.effect = lab.track, lab.bar, lab.fish, lab.exact, lab.effect
                    f._labeled = True
                elif relabel:
                    # Saved shots can carry wrong readings from an older version (Nate's Blade's bar border
                    # taken for the fish): where the rod's own reader knows the reel, read them again.
                    lab = reellook.label(f.img, f.origin, scale, self.fish_color, self.tolerance, self.style,
                                         f.known or f.track, self.designs, self.expected_width)
                    if lab.exact and lab.bar is not None:
                        f.track, f.bar, f.fish, f.exact, f.effect = lab.track, lab.bar, lab.fish, True, lab.effect
            old = self.look
            new = reellook.learn(pool, scale, old=old, screen_h=screen_h, expected=self.expected_width)
            if new is None:
                log.info("Calibration: not enough of the reel seen yet to learn this rod's look")
                if save_refs:
                    self._tell(old, pool, scale, kept=old is not None)
                return
            if old is not None:
                old_score, old_cent = reellook.check(old, pool, scale)
                if new.score + 0.02 < old_score:
                    log.info("Calibration: kept this rod's look (it reads %.0f%% of the reels, a new one %.0f%%)",
                             old_score * 100, new.score * 100)
                    old.score, old.centered = old_score, old_cent
                    if save_refs:
                        self._tell(old, pool, scale, kept=True)
                    return
                new.reels = old.reels
            new.reels += len({f.reel for f in pool})
            if new.matches_stats is False:
                log.warning("Calibration: the reel bar measured %s of the track, but this rod and its enchants "
                            "should give %.0f%%. Check the rod and enchants picked under Fishing setup > Rod.",
                            ", ".join(f"{w * 100:.0f}%" for w in new.widths), new.expected * 100)
            new.updated_at = time.time()
            self.look = new
            self.reels_learned += 1
            log.info("Calibration: learned this rod's reel look in %.1f s: %s. It reads %.0f%% of the recorded "
                     "frames; the fish sat %.0f%% centered in the bar.", time.monotonic() - started, new.summary(),
                     new.score * 100, new.centered * 100)
            if save_refs:
                self._tell(new, pool, scale)
            if self.tuner is not None:
                self.tuner.save_look(new)
                self._to_profile(new)
                if save_refs and profile:
                    try:
                        labeled = [f for f in pool if f.bar is not None]
                        n = shots.save_refs(shots.rod_folder(profile, key), labeled, scale, profile, key)
                        log.debug("Saved %d reference shots of this rod's reel", n)
                    except OSError as exc:
                        log.warning("Could not save the rod's reference shots: %s", exc)
        except Exception:  # learning must never stop fishing
            log.exception("Learning the rod's reel look failed")
        finally:
            self.learning = False
            self.on_change(self.info())
