"""LaserDance: animates the laser's shape with the music.

It only proposes values; OutputStage decides what reaches the wire. The aim point, the
dots/lines setting and whether the laser is on are never changed here.
"""
from __future__ import annotations

import dataclasses

from .audio import AudioFeatures
from .venue import LaserSetup

PATTERNS = tuple(range(2, 256, 20))
COLOURS = (10, 30, 50, 70, 90, 110)
PATTERN_BEATS = 8
COLOUR_BEATS = 4
SMALL_SIZE = 0.4  # how far towards the smallest shape the beat jump goes (on this laser a LARGER size value is a SMALLER pattern)
CALM_ROTATE = 8.0  # channel steps per second
_MAX_DT = 0.25  # a stalled loop must not make the shape jump


def _sweep(start: int, travelled: float) -> int:
    """Back and forth over the 0-127 position range, beginning at `start`."""
    x = (start + travelled) % 254
    return int(round(x if x <= 127 else 254 - x))


class LaserDance:
    def __init__(self):
        self.reset()

    def reset(self) -> None:
        self._beats = 0
        self._rotation = self._h_flip = self._v_flip = 0.0

    def step(self, features: AudioFeatures | None, dt: float, mode: str, setup: LaserSetup) -> LaserSetup:
        if features is None:
            return setup
        dt = min(_MAX_DT, max(0.0, dt))
        if mode == "calm":
            self._rotation += CALM_ROTATE * dt
            return dataclasses.replace(setup, rotation=_sweep(setup.rotation, self._rotation))
        mid = min(1.0, max(0.0, features.mid))
        high = min(1.0, max(0.0, features.high))
        self._beats += bool(features.beat)
        self._rotation += (20 + 100 * mid) * dt
        self._h_flip += (15 + 120 * high) * dt
        self._v_flip += (10 + 90 * high) * dt

        patterns = self._beats // PATTERN_BEATS
        colours = self._beats // COLOUR_BEATS
        small = self._beats > 0 and self._beats % 2 == 0
        return dataclasses.replace(
            setup,
            pattern=PATTERNS[patterns % len(PATTERNS)] if patterns else setup.pattern,
            colour=COLOURS[colours % len(COLOURS)] if colours else setup.colour,
            size=round(setup.size + (63 - setup.size) * SMALL_SIZE) if small else setup.size,
            rotation=_sweep(setup.rotation, self._rotation),
            h_flip=_sweep(setup.h_flip, self._h_flip),
            v_flip=_sweep(setup.v_flip, self._v_flip),
        )


SWEEP_SPAN = 24  # steps either side of the set-up aim; the output stage enforces the same limit
FAN_STOPS = (-1.0, -0.5, 0.0, 0.5, 1.0, 0.5, 0.0, -0.5)  # the blades of the fan, one per beat


class LaserSweep:
    """Sideways swing of the beam around the set-up aim point, as an offset in steps.

    "sweep" glides left and right, faster when the bass is up. "fan" jumps to the next
    blade on every beat. Calm mode slows the sweep right down and holds the fan still.
    """

    def __init__(self):
        self.reset()

    def reset(self) -> None:
        self._phase = 0.0
        self._beats = 0

    def step(self, features: AudioFeatures | None, dt: float, kind: str | None, mode: str = "auto") -> int:
        if kind not in ("sweep", "fan") or features is None:
            self.reset()
            return 0
        dt = min(_MAX_DT, max(0.0, dt))
        if kind == "fan":
            if mode == "calm":
                return 0
            self._beats += bool(features.beat)
            return round(SWEEP_SPAN * FAN_STOPS[self._beats % len(FAN_STOPS)])
        bass = min(1.0, max(0.0, features.bass))
        rate = 0.08 if mode == "calm" else 0.15 + 0.35 * bass  # sweeps per second
        self._phase = (self._phase + rate * dt) % 1.0
        tri = 4 * abs(self._phase - 0.5) - 1  # -1..1 triangle
        return round(SWEEP_SPAN * tri)
