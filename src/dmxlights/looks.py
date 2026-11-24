"""LookEngine: turns audio features into head intents. Both heads get identical looks."""
from __future__ import annotations

import colorsys
import random

from .audio import AudioFeatures
from .stage import HeadIntent

MAX_SPEED = 1.5  # window-widths per second
CALM_DIMMER = 0.25


def _clamp(x: float, lo: float = 0.0, hi: float = 1.0) -> float:
    return min(hi, max(lo, x))


class LookEngine:
    def __init__(self, seed: int | None = None):
        self._rng = random.Random(seed)
        self._pan = 0.5
        self._tilt = 0.5
        self._target = (0.5, 0.5)
        self._hue = 0.0

    def _move(self, dt: float) -> None:
        limit = MAX_SPEED * max(0.0, dt)
        self._pan += _clamp(self._target[0] - self._pan, -limit, limit)
        self._tilt += _clamp(self._target[1] - self._tilt, -limit, limit)
        self._pan, self._tilt = _clamp(self._pan), _clamp(self._tilt)

    def step(self, features: AudioFeatures | None, dt: float, mode: str) -> dict[str, HeadIntent]:
        if features is None or mode == "calm":
            self._target = (0.5, 0.5)
            self._hue = (self._hue + 0.02 * dt) % 1.0
            self._move(dt)
            r, g, b = colorsys.hsv_to_rgb(self._hue, 0.8, 1.0)
            intent = HeadIntent(self._pan, self._tilt, CALM_DIMMER, r, g, b, 0.0, 0.0)
        else:
            if features.beat:
                self._target = (self._rng.random(), self._rng.random())
            self._move(dt)
            self._hue = (self._hue + dt * (0.05 + 0.3 * _clamp(features.mid))) % 1.0
            r, g, b = colorsys.hsv_to_rgb(self._hue, 1.0, 1.0)
            energy = _clamp(features.energy)
            strobe = 0.6 if features.beat and energy > 0.7 else 0.0
            intent = HeadIntent(
                self._pan, self._tilt, _clamp(energy * 1.5), r, g, b, _clamp(features.high), strobe
            )
        return {"head1": intent, "head2": intent}
