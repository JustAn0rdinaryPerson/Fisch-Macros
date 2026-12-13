"""Steers your bar in the reel minigame.

Holding the mouse pushes the bar right, letting go lets it drift left. Each
frame the controller turns "how far is the fish from the bar's center" into
a hold amount between 0 and 1, and `Pwm` turns that into hold or release for
the frame, so an amount of 0.3 holds for about 3 frames in 10.
"""
from __future__ import annotations


class ReelController:
    def __init__(self, kind: str = "proportional", sensitivity: float = 0.5,
                 prediction: float = 0.2, dead_zone_px: float = 8, scale: float = 1.0):
        self.kind = kind
        self.sensitivity = sensitivity
        self.prediction = prediction
        self.dead_zone = dead_zone_px * scale
        self._last_error: float | None = None
        self._last_bar: float | None = None

    def reset(self) -> None:
        self._last_error = None
        self._last_bar = None

    def update(self, error: float, bar_width: float, dt: float, bar_center: float | None = None) -> float:
        """error: fish x minus bar center, in pixels. Returns how much to hold, 0 to 1."""
        dt = max(dt, 1e-3)
        d_error = 0.0 if self._last_error is None else (error - self._last_error) / dt
        bar_speed = 0.0 if (self._last_bar is None or bar_center is None) else (bar_center - self._last_bar) / dt
        self._last_error = error
        self._last_bar = bar_center
        half = max(bar_width / 2, 1.0)

        if self.kind == "simple":
            if error > self.dead_zone:
                return 1.0
            if error < -self.dead_zone:
                return 0.0
            return 0.5

        if self.kind == "pd":
            # Look ahead by where the fish is heading, and brake when the bar is already moving fast.
            lookahead = 0.25 * self.prediction
            error = error + d_error * lookahead - bar_speed * lookahead * 0.5
        if abs(error) <= self.dead_zone:
            return 0.5
        return max(0.0, min(1.0, 0.5 + self.sensitivity * error / half))


class Pwm:
    """Turns a hold amount into hold or release for each frame."""

    def __init__(self):
        self._acc = 0.0

    def step(self, amount: float) -> bool:
        if amount >= 0.98:
            self._acc = 0.0
            return True
        if amount <= 0.02:
            self._acc = 0.0
            return False
        self._acc += amount
        if self._acc >= 1.0:
            self._acc -= 1.0
            return True
        return False
