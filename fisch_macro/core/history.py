"""Past sessions, kept in history.db (SQLite) in the app's data folder."""
from __future__ import annotations

import csv
import sqlite3
import time
from dataclasses import dataclass
from pathlib import Path

SCHEMA = """
CREATE TABLE IF NOT EXISTS sessions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    started_at REAL NOT NULL,
    ended_at REAL NOT NULL,
    active_s REAL NOT NULL,
    profile TEXT NOT NULL,
    rod TEXT NOT NULL DEFAULT '',
    caught INTEGER NOT NULL,
    failed INTEGER NOT NULL,
    best_streak INTEGER NOT NULL,
    avg_reel_s REAL NOT NULL,
    stop_reason TEXT NOT NULL DEFAULT '',
    demo INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS catches (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    at REAL NOT NULL,
    profile TEXT NOT NULL,
    rod TEXT NOT NULL DEFAULT '',
    enchants TEXT NOT NULL DEFAULT '',
    ok INTEGER NOT NULL,
    fish TEXT NOT NULL DEFAULT '',
    kg REAL,
    kind TEXT NOT NULL DEFAULT '',
    reel_s REAL NOT NULL DEFAULT 0,
    overshoots INTEGER NOT NULL DEFAULT 0,
    too_slow INTEGER NOT NULL DEFAULT 0,
    reason TEXT NOT NULL DEFAULT '',
    demo INTEGER NOT NULL DEFAULT 0,
    centered REAL
);
CREATE INDEX IF NOT EXISTS catches_rod ON catches (rod, fish);
"""


@dataclass
class FishRow:
    rod: str
    fish: str
    caught: int
    lost: int
    heaviest_kg: float | None
    avg_reel_s: float
    last_at: float


@dataclass
class RodDay:
    rod: str
    day: float              # start of the day (unix time)
    caught: int
    reels: int
    centered: float | None  # average centering score, None if no reel was measured

    @property
    def rate(self) -> float:
        return self.caught / self.reels if self.reels else 0.0


@dataclass
class SessionRow:
    id: int
    started_at: float
    ended_at: float
    active_s: float
    profile: str
    rod: str
    caught: int
    failed: int
    best_streak: int
    avg_reel_s: float
    stop_reason: str
    demo: bool

    @property
    def success_rate(self) -> float:
        total = self.caught + self.failed
        return self.caught / total if total else 0.0

    @property
    def per_hour(self) -> float:
        return self.caught / (self.active_s / 3600) if self.active_s > 10 else 0.0


class History:
    def __init__(self, path: Path):
        self.path = Path(path)
        self.db = sqlite3.connect(self.path)
        self.db.executescript(SCHEMA)
        cols = {r[1] for r in self.db.execute("PRAGMA table_info(catches)")}
        if "centered" not in cols:          # history.db from before per-rod stats
            self.db.execute("ALTER TABLE catches ADD COLUMN centered REAL")
        self.db.commit()

    def add(self, stats, stop_reason: str, demo: bool) -> None:
        if not stats.records:
            return
        self.db.execute(
            "INSERT INTO sessions (started_at, ended_at, active_s, profile, rod, caught, failed, best_streak,"
            " avg_reel_s, stop_reason, demo) VALUES (?,?,?,?,?,?,?,?,?,?,?)",
            (stats.started_at, time.time(), stats.elapsed(), stats.profile, stats.rod, stats.caught,
             stats.failed, stats.best_streak, stats.avg_reel_s, stop_reason, int(demo)))
        self.db.commit()

    def add_catch(self, rec, profile: str, rod: str, enchants: str, demo: bool) -> None:
        """One reel, kept so the stats can show which fish each rod has caught."""
        m = rec.mistakes or {}
        self.db.execute(
            "INSERT INTO catches (at, profile, rod, enchants, ok, fish, kg, kind, reel_s, overshoots, too_slow,"
            " reason, demo, centered) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (rec.at, profile, rod, enchants, int(rec.ok), rec.fish, rec.kg, rec.kind, rec.reel_s,
             int(m.get("overshoot", 0)), int(m.get("too slow", 0)), rec.reason, int(demo),
             getattr(rec, "centered", None)))
        self.db.commit()

    def fish_by_rod(self, profile: str | None = None, since: float | None = None,
                    include_demo: bool = True) -> list[FishRow]:
        """Each fish caught with each rod, most caught first. Reels where the name was not read count
        as "(name not read)"."""
        sql = ("SELECT rod, CASE WHEN fish = '' THEN '(name not read)' ELSE fish END AS f, SUM(ok), SUM(1 - ok),"
               " MAX(kg), AVG(CASE WHEN ok = 1 THEN reel_s END), MAX(at) FROM catches WHERE reason != 'shake timeout'")
        args: list = []
        if profile:
            sql += " AND profile = ?"
            args.append(profile)
        if since:
            sql += " AND at >= ?"
            args.append(since)
        if not include_demo:
            sql += " AND demo = 0"
        sql += " GROUP BY rod, f ORDER BY rod, f = '(name not read)', SUM(ok) DESC, f"
        return [FishRow(r[0], r[1], int(r[2] or 0), int(r[3] or 0), r[4], float(r[5] or 0), float(r[6] or 0))
                for r in self.db.execute(sql, args)]

    def rod_trend(self, profile: str | None = None, since: float | None = None, include_demo: bool = True,
                  bucket_s: int = 86400) -> list[RodDay]:
        """Catch rate and centering score per rod and day (local time), oldest first. Shake timeouts
        don't count: they say nothing about the rod's reel."""
        offset = -time.localtime().tm_gmtoff
        sql = ("SELECT rod, CAST((at - ?) / ? AS INTEGER) AS d, SUM(ok), COUNT(*), AVG(centered),"
               " COUNT(centered) FROM catches WHERE reason != 'shake timeout'")
        args: list = [offset, bucket_s]
        if profile:
            sql += " AND profile = ?"
            args.append(profile)
        if since:
            sql += " AND at >= ?"
            args.append(since)
        if not include_demo:
            sql += " AND demo = 0"
        sql += " GROUP BY rod, d ORDER BY rod, d"
        return [RodDay(r[0] or "(no rod)", r[1] * bucket_s + offset, int(r[2] or 0), int(r[3] or 0),
                       r[4] if r[5] else None) for r in self.db.execute(sql, args)]

    def sessions(self, profile: str | None = None, since: float | None = None,
                 include_demo: bool = True) -> list[SessionRow]:
        sql = "SELECT * FROM sessions WHERE 1=1"
        args: list = []
        if profile:
            sql += " AND profile = ?"
            args.append(profile)
        if since:
            sql += " AND started_at >= ?"
            args.append(since)
        if not include_demo:
            sql += " AND demo = 0"
        sql += " ORDER BY started_at DESC"
        return [SessionRow(*row[:11], bool(row[11])) for row in self.db.execute(sql, args)]

    def profiles(self) -> list[str]:
        return [r[0] for r in self.db.execute("SELECT DISTINCT profile FROM sessions ORDER BY profile")]

    def clear(self) -> None:
        self.db.execute("DELETE FROM sessions")
        self.db.execute("DELETE FROM catches")
        self.db.commit()

    def export_csv(self, rows: list[SessionRow], target: Path) -> None:
        with Path(target).open("w", newline="", encoding="utf-8") as fh:
            w = csv.writer(fh)
            w.writerow(["started", "ended", "minutes", "profile", "rod", "caught", "failed",
                        "success_rate", "catches_per_hour", "best_streak", "avg_reel_s", "stop_reason", "demo"])
            for r in rows:
                w.writerow([time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(r.started_at)),
                            time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(r.ended_at)),
                            round(r.active_s / 60, 1), _cell(r.profile), _cell(r.rod), r.caught, r.failed,
                            round(r.success_rate, 3), round(r.per_hour, 1), r.best_streak,
                            round(r.avg_reel_s, 2), _cell(r.stop_reason), int(r.demo)])

    def close(self) -> None:
        self.db.close()


def _cell(text: str) -> str:
    """Stops Excel from treating a text cell as a formula when the CSV is opened (CSV injection)."""
    text = str(text)
    return "'" + text if text[:1] in ("=", "+", "-", "@", "\t", "\r") else text
