"""LaserShow: moves the laser in time with the music, counted in beats.

Nothing here is random. Every change (pattern, colour, size, rotation, beam sweep) follows the shared
MusicTracker, so it lands together with the heads and the same music gives the same show.

It only proposes values; OutputStage decides what reaches the wire. The set-up aim, the
dots/lines setting and whether the laser is on are never changed here.
"""
from __future__ import annotations

import dataclasses
import math
from dataclasses import dataclass

from .audio import AudioFeatures
from .music import Music, MusicTracker
from .patterns import PATTERN_COUNT, slot_of
from .venue import LaserSetup

ALL_PATTERNS = frozenset(range(PATTERN_COUNT))
CHECK_SECONDS = {"rotation": 4.0, "h_flip": 10.0, "v_flip": 16.0}  # there and back, while a pattern is being checked
_PATTERN_STRIDE = 20  # shares no factor with 51: all 51 patterns are shown before one comes back
COLOURS = (10, 30, 50, 70, 90, 110)
SIZE_SMALLEST = 63  # on this laser a LARGER size value is a SMALLER pattern
PULSE_DEPTH = 0.4  # how far towards the smallest pattern the beat pulse goes
SWEEP_SPAN = 24  # steps either side of the set-up aim; the output stage enforces the same limit
FAN_STOPS = (0.0, 0.5, 1.0, 0.5, 0.0, -0.5, -1.0, -0.5)  # the blades of the fan, one per beat
SILENCE = 1e-4  # quieter than this is no music at all
SILENCE_SECONDS = 2.0
_MAX_DT = 0.25  # a stalled loop must not make the shape jump


@dataclass(frozen=True)
class ShowStyle:
    """How often things change, in beats. 0 = never."""

    pattern_beats: int = 16
    colour_beats: int = 8
    pulse_beats: int = 1
    rotate_beats: int = 32  # there and back
    h_flip_beats: int = 48
    v_flip_beats: int = 64
    sweep_beats: int = 8  # one full left-right-left
    fan: bool = True
    small: float = 0.0  # 0 = set-up size, 1 = smallest; a build-up grows back from this to the set-up size


STYLES = {
    "groove": ShowStyle(),
    "breakdown": ShowStyle(pattern_beats=0, colour_beats=16, pulse_beats=0, rotate_beats=64,
                           h_flip_beats=0, v_flip_beats=0, sweep_beats=16, fan=False, small=0.6),
    "build": ShowStyle(pattern_beats=0, colour_beats=4, rotate_beats=16, small=0.6),
    "drop": ShowStyle(pattern_beats=8, colour_beats=4, rotate_beats=16, h_flip_beats=32, v_flip_beats=32, sweep_beats=4),
    "calm": ShowStyle(pattern_beats=0, colour_beats=0, pulse_beats=0, rotate_beats=64,
                      h_flip_beats=0, v_flip_beats=0, sweep_beats=32, fan=False),
}


def next_pattern(slot: int, choice: frozenset[int]) -> int:
    """The pattern after this one. Going on through the same `choice` shows each one before any comes back."""
    for n in range(1, PATTERN_COUNT + 1):
        after = (slot + n * _PATTERN_STRIDE) % PATTERN_COUNT
        if after in choice:
            return after
    return slot


def check_shape(setup: LaserSetup, slot: int, seconds: float) -> LaserSetup:
    """One pattern going through every turn and flip the dance can give it, for a person to judge."""
    turns = {ch: _glide(0, seconds, period) for ch, period in CHECK_SECONDS.items()}
    return dataclasses.replace(setup, pattern=slot * 5 + 2, **turns)


def colour_at(change: int, first: int) -> int:
    n = change % len(COLOURS)
    nearest = min(range(len(COLOURS)), key=lambda i: abs(COLOURS[i] - first))
    return first if n == 0 else COLOURS[(nearest + n) % len(COLOURS)]


def _glide(start: int, beat: float, beats: float) -> int:
    """There and back over the 0-127 position range in `beats`, beginning at `start`."""
    if not beats:
        return start
    x = (start + 254 * beat / beats) % 254
    return int(round(x if x <= 127 else 254 - x))


class LaserShow:
    def __init__(self):
        self._own = MusicTracker()  # used only when nobody hands us the shared one
        self._quiet_for = 0.0
        self._position = 0.0
        self._dancing = False
        self._slot: int | None = None  # the pattern showing now
        self._section = "groove"
        self._colours = self._blade = 0  # changes made so far
        self._turn = {"rotation": 0.0, "h_flip": 0.0, "v_flip": 0.0}  # there-and-backs made so far
        self._swing = 0.0  # full sweeps made so far
        self._sweep: str | None = None

    def step(self, features: AudioFeatures | None, dt: float, mode: str, setup: LaserSetup,
             dance: bool = False, sweep: str | None = None, bpm: float | None = None,
             allowed: frozenset[int] = ALL_PATTERNS, music: Music | None = None,
             pulse: float | None = None, suited: frozenset[int] | None = None,
             change: bool = False) -> tuple[LaserSetup | None, int]:
        """(animated shape or None for the still set-up, sideways aim offset). `allowed`: patterns that may be
        shown at all; `suited`: the ones among them that fit the music now;
        `change`: the DJ just picked those, so go to one at once."""
        dt = min(_MAX_DT, max(0.0, dt))
        music = music or self._own.step(features, dt, bpm)
        beats, self._position = min(1.0, max(0.0, music.position - self._position)), music.position
        if features is None:
            self._quiet_for = SILENCE_SECONDS
        elif max(features.bass, features.mid, features.high, features.energy) < SILENCE:
            self._quiet_for += dt
        else:
            self._quiet_for = 0.0
        if self._quiet_for >= SILENCE_SECONDS:  # no music: still shape, still beam
            self._dancing, self._sweep = False, None
            return None, 0
        style = STYLES["calm"] if mode == "calm" else STYLES[music.section]
        return self._shape(music, beats, style, setup, dance, allowed, pulse,
                           allowed & suited if suited is not None else allowed, change), self._aim(music, beats, style, sweep)

    def _shape(self, music: Music, beats: float, style: ShowStyle, setup: LaserSetup, dance: bool,
               allowed: frozenset[int], pulse: float | None, suited: frozenset[int],
               change: bool) -> LaserSetup | None:
        if not dance:
            self._dancing = False
            return None
        if not self._dancing:
            self._dancing, self._slot, self._colours = True, slot_of(setup.pattern), 0
            self._turn = dict.fromkeys(self._turn, 0.0)
        elif music.drop and style.pattern_beats:  # a new look lands with the drop
            self._slot = next_pattern(self._slot, suited)
            self._colours += 1
        else:
            if change or music.every(style.pattern_beats) or (music.section == "breakdown" != self._section):
                self._slot = next_pattern(self._slot, suited)
            self._colours += music.every(style.colour_beats)
        self._section = music.section
        if allowed and self._slot not in allowed:  # not passed, or rejected just now
            self._slot = next_pattern(self._slot, suited or allowed)
        for ch, every in (("rotation", style.rotate_beats), ("h_flip", style.h_flip_beats), ("v_flip", style.v_flip_beats)):
            self._turn[ch] += beats / every if every else 0.0
        small = style.small * (1.0 - music.build)
        if style.pulse_beats and pulse is not None:  # full size on a hit in the bands it follows, smaller between
            small = max(small, PULSE_DEPTH * (1.0 - pulse))
        elif style.pulse_beats and music.count // style.pulse_beats % 2 == 1:
            small = max(small, PULSE_DEPTH)
        return dataclasses.replace(
            setup,
            pattern=setup.pattern if self._slot == slot_of(setup.pattern) else self._slot * 5 + 2,
            colour=colour_at(self._colours, setup.colour),
            size=round(setup.size + (SIZE_SMALLEST - setup.size) * small),
            **{ch: _glide(getattr(setup, ch), turns, 1) for ch, turns in self._turn.items()},
        )

    def _aim(self, music: Music, beats: float, style: ShowStyle, sweep: str | None) -> int:
        if sweep not in ("sweep", "fan"):
            self._sweep = None
            return 0
        if self._sweep != sweep:
            self._sweep, self._swing, self._blade = sweep, 0.0, 0
        elif sweep == "fan":
            self._blade += music.ticks
        else:
            self._swing += beats / style.sweep_beats
        if sweep == "fan":
            return round(SWEEP_SPAN * FAN_STOPS[self._blade % len(FAN_STOPS)]) if style.fan else 0
        return round(SWEEP_SPAN * math.sin(2 * math.pi * self._swing))
