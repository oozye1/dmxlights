"""LookEngine: turns audio features into head intents.

Auto mode steps through scenes, each with its own colour and movement effect. Positions are
0-1 inside the venue's movement window, so no effect can leave it.
"""
from __future__ import annotations

import colorsys
import dataclasses
import math
import random

from .audio import AudioFeatures
from .stage import HeadIntent

MAX_SPEED = 1.5  # window-widths per second
CALM_DIMMER = 0.25

SCENES = ("wash", "split", "full", "chase")
SCENE_BEATS = 8
SCENE_MAX_SECONDS = 12.0  # move on even when no beats are detected

LOUD = 0.7  # energy above which a beat may fire a strobe hit
STROBE_LEVEL = 0.7
STROBE_SECONDS = 0.4

# (red, green, blue, white)
PALETTE = (
    (1.0, 0.0, 0.0, 0.0),
    (0.0, 0.0, 1.0, 0.0),
    (0.0, 1.0, 0.0, 0.0),
    (1.0, 0.0, 1.0, 0.0),
    (0.0, 1.0, 1.0, 0.0),
    (1.0, 0.4, 0.0, 0.0),
    (0.0, 0.0, 0.0, 1.0),
)
ALL_ON = (1.0, 1.0, 1.0, 1.0)


def _clamp(x: float, lo: float = 0.0, hi: float = 1.0) -> float:
    return min(hi, max(lo, x))


def _approach(pos: float, target: float, limit: float) -> float:
    if abs(target - pos) <= limit:
        return target
    return pos + math.copysign(limit, target - pos)


class LookEngine:
    def __init__(self, seed: int | None = None):
        self._rng = random.Random(seed)
        self._pos = {"head1": (0.5, 0.5), "head2": (0.5, 0.5)}
        self._aim = (0.5, 0.5)
        self._hue = 0.0
        self._scene = 0
        self._scene_beats = 0
        self._scene_age = 0.0
        self._colour = 0
        self._pulse = 0.0  # 1.0 on a beat, fading out
        self._angle = 0.0
        self._strobe_left = 0.0

    def _move(self, targets: dict[str, tuple[float, float]], dt: float) -> None:
        limit = MAX_SPEED * dt
        for head, (pan, tilt) in targets.items():
            p, t = self._pos[head]
            self._pos[head] = (_clamp(_approach(p, pan, limit)), _clamp(_approach(t, tilt, limit)))

    def step(self, features: AudioFeatures | None, dt: float, mode: str) -> dict[str, HeadIntent]:
        dt = max(0.0, dt)
        if features is None or mode == "calm":
            return self._calm(dt)
        energy = _clamp(features.energy)
        self._advance_scene(features.beat, dt)
        scene = SCENES[self._scene]
        if features.beat:
            self._pulse = 1.0
            self._aim = (self._rng.random(), self._rng.random())
            if scene == "full" and self._scene_beats % 4 == 0 and energy > LOUD:
                self._strobe_left = STROBE_SECONDS
            self._scene_beats += 1
            self._colour += 1
        self._angle += dt * (1.0 + 3.0 * energy)
        self._move(self._targets(scene), dt)

        base = _clamp(energy * 1.5)
        strobe = STROBE_LEVEL if self._strobe_left > 0 else 0.0
        white = _clamp(features.high)
        intents = {}
        for index, head in enumerate(("head1", "head2")):
            pan, tilt = self._pos[head]
            colour, dimmer = self._paint(scene, index, base, white)
            intents[head] = HeadIntent(pan, tilt, dimmer, *colour, strobe=strobe)
        self._pulse = max(0.0, self._pulse - 3.0 * dt)
        self._strobe_left = max(0.0, self._strobe_left - dt)
        return intents

    def _advance_scene(self, beat: bool, dt: float) -> None:
        self._scene_age += dt
        if (beat and self._scene_beats >= SCENE_BEATS) or self._scene_age >= SCENE_MAX_SECONDS:
            self._scene = (self._scene + 1) % len(SCENES)
            self._scene_beats = 0
            self._scene_age = 0.0

    def _targets(self, scene: str) -> dict[str, tuple[float, float]]:
        pan, tilt = self._aim
        if scene == "split":  # mirrored
            return {"head1": (pan, tilt), "head2": (1.0 - pan, tilt)}
        if scene == "full":  # crossing
            return {"head1": (pan, tilt), "head2": (1.0 - pan, 1.0 - tilt)}
        if scene == "chase":  # circles, half a turn apart
            def circle(a: float) -> tuple[float, float]:
                return 0.5 + 0.4 * math.cos(a), 0.5 + 0.4 * math.sin(a)

            return {"head1": circle(self._angle), "head2": circle(self._angle + math.pi)}
        return {"head1": (pan, tilt), "head2": (pan, tilt)}

    def _paint(self, scene: str, index: int, base: float, white: float):
        """Colour and brightness for one head (index 0 or 1)."""
        n = len(PALETTE)
        if scene == "full":
            return ALL_ON, base * (0.4 + 0.6 * self._pulse)
        if scene == "split":
            r, g, b, w = PALETTE[(self._colour + index * 3) % n]
            return (r, g, b, max(w, white)), base
        if scene == "chase":
            lead = self._colour % 2 == index
            return PALETTE[(self._colour // 2 + index * 2) % n], base if lead else base * 0.1
        return PALETTE[self._colour % n], base  # wash

    def _calm(self, dt: float) -> dict[str, HeadIntent]:
        self._strobe_left = self._pulse = 0.0
        self._hue = (self._hue + 0.02 * dt) % 1.0
        self._move({"head1": (0.5, 0.5), "head2": (0.5, 0.5)}, dt)
        r, g, b = colorsys.hsv_to_rgb(self._hue, 0.8, 1.0)
        return {
            head: HeadIntent(pan, tilt, CALM_DIMMER, r, g, b, 0.0, 0.0)
            for head, (pan, tilt) in self._pos.items()
        }


PAR_FOLLOWS = {"par2": "head1", "par3": "head2"}  # which head's colour each par takes


class ParLook:
    """The LED pars: the heads' colours, with a punch of brightness on every beat."""

    REST = 0.35  # brightness between beats, as a fraction of the punch

    def __init__(self):
        self._pulse = 0.0

    def step(self, heads: dict[str, HeadIntent], features: AudioFeatures | None, dt: float, mode: str) -> dict[str, HeadIntent]:
        if features is None or mode == "calm":
            self._pulse, punch = 0.0, 1.0  # a steady glow
        else:
            self._pulse = 1.0 if features.beat else max(0.0, self._pulse - 3.0 * max(0.0, dt))
            punch = self.REST + (1.0 - self.REST) * self._pulse
        return {par: dataclasses.replace(heads[head], dimmer=heads[head].dimmer * punch)
                for par, head in PAR_FOLLOWS.items()}
