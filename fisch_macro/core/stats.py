"""Session statistics shown on the dashboard."""
from __future__ import annotations

import time
from dataclasses import dataclass, field


@dataclass
class CatchRecord:
    at: float              # unix time the catch finished
    ok: bool
    reel_s: float = 0.0
    shake_s: float = 0.0
    reason: str = ""       # why it failed, e.g. "shake timeout"
    fish: str = ""         # the fish's name, read from the catch message ("" if not read)
    kg: float | None = None
    kind: str = ""         # how the fish moved: calm, fast or erratic ("" if not reeled)
    mistakes: dict = field(default_factory=dict)   # e.g. {"overshoot": 2, "too slow": 1}
    centered: float | None = None   # how centered the fish sat in your bar on average (1 = dead center)


@dataclass
class SessionStats:
    profile: str = "Default"
    rod: str = ""
    started_at: float = field(default_factory=time.time)
    records: list[CatchRecord] = field(default_factory=list)
    streak: int = 0
    best_streak: int = 0
    failed_in_row: int = 0
    _active_seconds: float = 0.0
    _resumed_at: float | None = None

    # time keeping: paused time and breaks do not count toward catches/hour
    def resume_clock(self, now: float | None = None) -> None:
        if self._resumed_at is None:
            self._resumed_at = now or time.time()

    def pause_clock(self, now: float | None = None) -> None:
        if self._resumed_at is not None:
            self._active_seconds += (now or time.time()) - self._resumed_at
            self._resumed_at = None

    def elapsed(self, now: float | None = None) -> float:
        running = (now or time.time()) - self._resumed_at if self._resumed_at is not None else 0.0
        return self._active_seconds + running

    def record(self, rec: CatchRecord) -> None:
        self.records.append(rec)
        if rec.ok:
            self.streak += 1
            self.best_streak = max(self.best_streak, self.streak)
            self.failed_in_row = 0
        else:
            self.streak = 0
            self.failed_in_row += 1

    @property
    def caught(self) -> int:
        return sum(1 for r in self.records if r.ok)

    @property
    def failed(self) -> int:
        return sum(1 for r in self.records if not r.ok)

    @property
    def shake_timeouts(self) -> int:
        return sum(1 for r in self.records if r.reason == "shake timeout")

    @property
    def success_rate(self) -> float:
        total = len(self.records)
        return self.caught / total if total else 0.0

    def per_hour(self, now: float | None = None) -> float:
        hours = self.elapsed(now) / 3600
        return self.caught / hours if hours > 1 / 360 else 0.0

    @property
    def avg_reel_s(self) -> float:
        reels = [r.reel_s for r in self.records if r.ok and r.reel_s]
        return sum(reels) / len(reels) if reels else 0.0

    @property
    def avg_shake_s(self) -> float:
        shakes = [r.shake_s for r in self.records if r.shake_s]
        return sum(shakes) / len(shakes) if shakes else 0.0

    def caught_since(self, seconds: float, now: float | None = None) -> int:
        cutoff = (now or time.time()) - seconds
        return sum(1 for r in self.records if r.ok and r.at >= cutoff)

    def buckets(self, minutes: int = 10, count: int = 12, now: float | None = None) -> list[int]:
        """Catches in each of the last `count` windows of `minutes`, oldest first."""
        now = now or time.time()
        size = minutes * 60
        out = [0] * count
        for r in self.records:
            if not r.ok:
                continue
            idx = int((now - r.at) // size)
            if 0 <= idx < count:
                out[count - 1 - idx] += 1
        return out
