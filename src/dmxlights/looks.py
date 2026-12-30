"""LookEngine: turns audio features into head intents.

Auto mode steps through colour scenes and, more slowly, through movements that are counted in bars and change on
a bar line. Nothing is random. Positions are 0-1 inside the venue's movement window, so no effect can leave it.
"""
from __future__ import annotations

import colorsys
import dataclasses
import math

from .audio import AudioFeatures
from .music import Music, MusicTracker
from .stage import HeadIntent

MAX_SPEED = 1.5  # window-widths per second
CALM_DIMMER = 0.25

SCENES = ("wash", "split", "full", "chase")
SCENE_BEATS = 8

MOVES = {"sweep": 16, "fan": 8, "circle": 16, "cross": 8, "eight": 16, "nod": 8, "still": 0}  # beats for one round
AUTO_MOVES = ("sweep", "fan", "circle", "cross", "eight", "nod")
MOVE_BEATS = 32  # eight bars of one movement before the next
DROP_MOVE = "cross"
FASTEST = 8  # beats: a drop doubles the speed, but the motors cannot follow anything quicker than this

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


def pose(move: str, turn: float) -> dict[str, tuple[float, float]]:
    """Where both heads point, `turn` rounds into a movement."""
    a = 2 * math.pi * turn
    s, c = math.sin(a), math.cos(a)
    if move == "sweep":  # side by side, left and right
        return {"head1": (0.5 + 0.45 * s, 0.5), "head2": (0.5 + 0.45 * s, 0.5)}
    if move == "fan":  # opening and closing like a book
        x = 0.225 * (1 - c)
        return {"head1": (0.5 - x, 0.5), "head2": (0.5 + x, 0.5)}
    if move == "circle":  # half a turn apart
        return {"head1": (0.5 + 0.4 * c, 0.5 + 0.4 * s), "head2": (0.5 - 0.4 * c, 0.5 - 0.4 * s)}
    if move == "cross":  # the beams swap sides in an X
        return {"head1": (0.5 + 0.45 * s, 0.5 + 0.35 * s), "head2": (0.5 - 0.45 * s, 0.5 + 0.35 * s)}
    if move == "eight":  # mirrored figures of eight
        tilt = 0.5 + 0.35 * math.sin(2 * a)
        return {"head1": (0.5 + 0.45 * s, tilt), "head2": (0.5 - 0.45 * s, tilt)}
    if move == "nod":  # apart, up and down in turn
        return {"head1": (0.3, 0.5 + 0.4 * s), "head2": (0.7, 0.5 - 0.4 * s)}
    return {"head1": (0.5, 0.5), "head2": (0.5, 0.5)}


class LookEngine:
    def __init__(self):
        self._pos = {"head1": (0.5, 0.5), "head2": (0.5, 0.5)}
        self._move_now = AUTO_MOVES[0]
        self._auto = 0  # place in AUTO_MOVES
        self._turn = 0.0  # rounds made of this movement
        self._position = 0.0  # beats, as last seen
        self._hue = 0.0
        self._scene = 0
        self._own = MusicTracker()  # used only when nobody hands us the shared one
        self._colour = 0
        self._pulse = 0.0  # 1.0 on a beat, fading out
        self._angle = 0.0

    def _move(self, targets: dict[str, tuple[float, float]], dt: float) -> None:
        limit = MAX_SPEED * dt
        for head, (pan, tilt) in targets.items():
            p, t = self._pos[head]
            self._pos[head] = (_clamp(_approach(p, pan, limit)), _clamp(_approach(t, tilt, limit)))

    def step(self, features: AudioFeatures | None, dt: float, mode: str,
             music: Music | None = None, move: str | None = None) -> dict[str, HeadIntent]:
        """`move`: one of MOVES picked by the DJ; None changes them with the music."""
        dt = max(0.0, dt)
        music = music or self._own.step(features, dt)
        beats, self._position = min(1.0, max(0.0, music.position - self._position)), music.position
        if features is None or mode == "calm":
            return self._calm(dt)
        energy = _clamp(features.energy)
        if music.section in ("breakdown", "build"):
            return self._waiting(music, energy, dt)
        if music.drop:
            self._scene = SCENES.index("full")  # everything on, heads crossing, right on the drop
        elif music.every(SCENE_BEATS):
            self._scene = (self._scene + 1) % len(SCENES)
        scene = SCENES[self._scene]
        if music.ticks or music.drop:
            self._pulse = 1.0
            self._colour += 1
        self._move(self._choreography(music, beats, move), dt)

        base = _clamp(max(energy * 1.5, 0.9 if music.section == "drop" else 0.0))
        white = _clamp(features.high)
        intents = {}
        for index, head in enumerate(("head1", "head2")):
            pan, tilt = self._pos[head]
            colour, dimmer = self._paint(scene, index, base, white)
            intents[head] = HeadIntent(pan, tilt, dimmer, *colour)  # never strobes: that is the DJ's button
        self._pulse = max(0.0, self._pulse - 3.0 * dt)
        return intents

    def _waiting(self, music: Music, energy: float, dt: float) -> dict[str, HeadIntent]:
        """Breakdown: dim, one colour, slow circles. Build-up: brighter, faster and closing in on one point."""
        up = music.build
        building = music.section == "build"
        self._colour += music.every(2 if building else 8)
        self._pulse = 0.0
        self._angle += dt * (0.5 + 4.5 * up)
        reach = 0.4 * (1.0 - 0.9 * up)
        spot = lambda a: (0.5 + reach * math.cos(a), 0.5 + reach * math.sin(a))  # noqa: E731
        self._move({"head1": spot(self._angle), "head2": spot(self._angle + math.pi)}, dt)
        dimmer = 0.3 + 0.6 * up if building else 0.15 + 0.25 * energy
        r, g, b, w = PALETTE[self._colour % len(PALETTE)]
        return {head: HeadIntent(pan, tilt, dimmer, r, g, b, max(w, 0.5 * up)) for head, (pan, tilt) in self._pos.items()}

    def _choreography(self, music: Music, beats: float, picked: str | None) -> dict[str, tuple[float, float]]:
        dropping = music.section == "drop"
        if music.every(MOVE_BEATS) and not music.drop:
            self._auto = (self._auto + 1) % len(AUTO_MOVES)
        move = picked or (DROP_MOVE if dropping else AUTO_MOVES[self._auto])
        if move != self._move_now:
            self._move_now, self._turn = move, 0.0
        elif MOVES[move]:
            self._turn += beats / (max(FASTEST, MOVES[move] / 2) if dropping else MOVES[move])
        return pose(move, self._turn)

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
        self._pulse = 0.0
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

    def step(self, heads: dict[str, HeadIntent], features: AudioFeatures | None, dt: float, mode: str,
             music: Music | None = None) -> dict[str, HeadIntent]:
        if features is None or mode == "calm" or (music and music.section in ("breakdown", "build")):
            self._pulse, punch = 0.0, 1.0  # a steady glow, as bright as the heads
        else:
            beat = music.ticks > 0 or music.drop if music else features.beat
            self._pulse = 1.0 if beat else max(0.0, self._pulse - 3.0 * max(0.0, dt))
            punch = self.REST + (1.0 - self.REST) * self._pulse
        return {par: dataclasses.replace(heads[head], dimmer=heads[head].dimmer * punch)
                for par, head in PAR_FOLLOWS.items()}
