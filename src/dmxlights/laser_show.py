"""LaserShow: moves the laser in time with the music, counted in beats.

Nothing here is random. BeatClock turns the live beats into a steady musical position, and
every change (pattern, colour, size, rotation, beam sweep) is a function of that position, so
the same music gives the same show.

It only proposes values; OutputStage decides what reaches the wire. The set-up aim, the
dots/lines setting and whether the laser is on are never changed here.
"""
from __future__ import annotations

import dataclasses
import math
from collections import deque
from dataclasses import dataclass

from .audio import AudioFeatures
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


STYLES = {
    "auto": ShowStyle(),
    "calm": ShowStyle(pattern_beats=0, colour_beats=0, pulse_beats=0, rotate_beats=64,
                      h_flip_beats=0, v_flip_beats=0, sweep_beats=32, fan=False),
}


class BeatClock:
    """A steady count of beats: follows the live beats, keeps going when some are missed.

    `bpm` is the analysed tempo of the playing track, when known. The live beats still set the
    exact speed (the DJ may have pitched the track), but only within TOLERANCE of it.
    """

    DEFAULT_PERIOD = 0.5  # 120 BPM, until the music says otherwise
    TOLERANCE = 0.12
    _FAST, _SLOW = 0.3, 0.75  # seconds per beat: 200 and 80 BPM
    _CLOSEST = 0.2  # seconds: anything sooner is the same hit again

    def __init__(self):
        self.position = 0.0
        self.period = self.DEFAULT_PERIOD
        self._since: float | None = None  # time since the last live beat
        self._gaps: deque[float] = deque(maxlen=12)
        self._bpm: float | None = None
        self._off_beat = 0

    def step(self, beat: bool, dt: float, bpm: float | None = None) -> float:
        bpm = bpm if bpm and 40 <= bpm <= 250 else None
        if bpm != self._bpm:  # another track: learn its tempo afresh
            self._bpm = bpm
            self._gaps.clear()
            if bpm:
                self.period = 60.0 / bpm
        self.position += dt / self.period
        if self._since is not None:
            self._since += dt
        if beat and (self._since is None or self._since >= self._CLOSEST):
            self._learn_tempo()
            self._since = 0.0
            self._pull_into_step()
        return self.position

    def _learn_tempo(self) -> None:
        if self._since is None:
            return
        if self._bpm:
            ref = 60.0 / self._bpm
            beats = max(1, round(self._since / ref))  # a gap may span several beats
            gap = self._since / beats
            if beats > 4 or abs(gap / ref - 1) > self.TOLERANCE:
                return
        else:
            gap = self._since
            if not self._FAST <= gap <= self._SLOW:
                return
        self._gaps.append(gap)
        if len(self._gaps) >= 4:
            mid = sorted(self._gaps)[len(self._gaps) // 2]
            near = [g for g in self._gaps if abs(g / mid - 1) <= self.TOLERANCE]
            self.period = sum(near) / len(near)

    def _pull_into_step(self) -> None:
        error = round(self.position) - self.position
        if abs(error) <= 0.25:
            self.position += 0.4 * error  # never crosses a whole beat, so the count never goes back
            self._off_beat = 0
            return
        self._off_beat += 1
        if self._off_beat >= 4:  # really out of step, not just a stray hit
            self.position = float(math.ceil(self.position))
            self._off_beat = 0


def pattern_at(change: int, first: int, allowed: frozenset[int] = ALL_PATTERNS) -> int:
    """The pattern after `change` changes, starting from the set-up one. Only `allowed` patterns are
    used, each once before any comes back; with none allowed it stays on the set-up pattern."""
    start = slot_of(first)
    order = [s for s in ((start + n * _PATTERN_STRIDE) % PATTERN_COUNT for n in range(PATTERN_COUNT)) if s in allowed]
    slot = order[change % len(order)] if order else start
    return first if slot == start else slot * 5 + 2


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
        self.clock = BeatClock()
        self._quiet_for = 0.0
        self._shape_from: float | None = None  # clock position where the shape show started
        self._sweep_from: tuple[str, float] | None = None

    def step(self, features: AudioFeatures | None, dt: float, mode: str, setup: LaserSetup,
             dance: bool = False, sweep: str | None = None, bpm: float | None = None,
             allowed: frozenset[int] = ALL_PATTERNS) -> tuple[LaserSetup | None, int]:
        """(animated shape or None for the still set-up, sideways aim offset)."""
        dt = min(_MAX_DT, max(0.0, dt))
        position = self.clock.step(features is not None and features.beat, dt, bpm)
        if features is None:
            self._quiet_for = SILENCE_SECONDS
        elif max(features.bass, features.mid, features.high, features.energy) < SILENCE:
            self._quiet_for += dt
        else:
            self._quiet_for = 0.0
        if self._quiet_for >= SILENCE_SECONDS:  # no music: still shape, still beam
            self._shape_from = self._sweep_from = None
            return None, 0
        style = STYLES.get(mode, STYLES["auto"])
        return self._shape(position, style, setup, dance, allowed), self._aim(position, style, sweep)

    def _shape(self, position: float, style: ShowStyle, setup: LaserSetup, dance: bool,
               allowed: frozenset[int]) -> LaserSetup | None:
        if not dance:
            self._shape_from = None
            return None
        if self._shape_from is None:
            self._shape_from = math.floor(position)
        beat = position - self._shape_from
        done = lambda every: int(beat // every) if every else 0  # noqa: E731
        small = done(style.pulse_beats) % 2 == 1
        return dataclasses.replace(
            setup,
            pattern=pattern_at(done(style.pattern_beats), setup.pattern, allowed),
            colour=colour_at(done(style.colour_beats), setup.colour),
            size=round(setup.size + (SIZE_SMALLEST - setup.size) * PULSE_DEPTH) if small else setup.size,
            rotation=_glide(setup.rotation, beat, style.rotate_beats),
            h_flip=_glide(setup.h_flip, beat, style.h_flip_beats),
            v_flip=_glide(setup.v_flip, beat, style.v_flip_beats),
        )

    def _aim(self, position: float, style: ShowStyle, sweep: str | None) -> int:
        if sweep not in ("sweep", "fan"):
            self._sweep_from = None
            return 0
        if self._sweep_from is None or self._sweep_from[0] != sweep:
            self._sweep_from = (sweep, position if sweep == "sweep" else math.floor(position))
        beat = position - self._sweep_from[1]
        if sweep == "fan":
            return round(SWEEP_SPAN * FAN_STOPS[int(beat) % len(FAN_STOPS)]) if style.fan else 0
        return round(SWEEP_SPAN * math.sin(2 * math.pi * beat / style.sweep_beats))
