"""XP needed between levels, from the official Fisch Wiki (Tools:Required XP).

Going from level L to L+1 takes 190 x L XP below level 1000, twice that from 1000 to 1499, and four
times that from 1500 to 1999. The wiki's formula stops at level 2000.
"""
from __future__ import annotations

MAX_LEVEL = 2000


def _sum_levels(lo: int, hi: int) -> int:
    """lo + (lo+1) + ... + (hi-1)."""
    return (hi - lo) * (lo + hi - 1) // 2 if hi > lo else 0


def xp_between(a: int, b: int) -> int:
    """XP to go from level a to level b (b capped at 2000)."""
    a, b = max(int(a), 1), min(int(b), MAX_LEVEL)
    if b <= a:
        return 0
    total = 0
    if a < 1000:
        total += _sum_levels(a, min(b, 1000))
    total += 2 * _sum_levels(max(a, 1000), min(b, 1500))
    total += 4 * _sum_levels(max(a, 1500), min(b, 2000))
    return 190 * total


def xp_for_level(level: int) -> int:
    """XP to go from this level to the next one."""
    return xp_between(level, level + 1)
