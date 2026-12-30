"""One musical position for every light: the beat count, the bar and the section of the track.

With VirtualDJ linked the place in the track is exact, and the saved analysis runs everything: beats,
bars, build-ups and drops. Without the link the analysis can only say roughly what is coming and the
live sound says when it lands. Music that was never analysed is followed by ear alone.
"""
from __future__ import annotations

import math
from collections import deque
from dataclasses import dataclass

from .audio import AudioFeatures

SECTIONS = ("groove", "breakdown", "build", "drop")
DROP_BEATS = 32  # how long the lights treat it as the drop
BUILD_BEATS = 16  # a build-up is at its height after this many
HINT_BEATS = 16  # an analysed drop this close turns a breakdown into a build-up
SHORT_BUILD = 8  # beats of build-up before a drop that has no quiet part in front of it
DUE = 2.5  # seconds either side of an analysed drop in which a smaller jump in the bass is believed


@dataclass(frozen=True)
class Plan:
    """What the saved analysis says about this moment, when the place in the track is known."""

    drop_in: float | None = None  # seconds to the nearest drop; below 0 it should just have landed
    buildup: bool = False
    quiet: bool = False  # in a breakdown or another quiet part
    exact: bool = False  # VirtualDJ gave the place in the track: no guessing needed
    bar_beat: float | None = None  # exact only: 0-4, where in the bar
    period: float | None = None  # exact only: seconds per beat as it sounds now


@dataclass(frozen=True)
class Music:
    position: float  # beats since the app started; never jumps back
    count: int  # whole beats since the last drop (or the start): multiples of 4 are bar lines
    ticks: int  # whole beats that passed in this step
    section: str = "groove"
    drop: bool = False  # True for the one step in which a drop lands
    build: float = 0.0  # 0-1, how far a build-up has got

    def every(self, beats: int) -> bool:
        """True in the step where another `beats` beats are complete. 0 = never."""
        return bool(beats) and self.ticks > 0 and self.count % beats < self.ticks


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

    def follow(self, bar_beat: float, period: float, dt: float) -> float:
        """The exact beat is known: glide onto it instead of learning from the sound."""
        self.period = period
        self._since = None
        self._gaps.clear()
        self.position += dt / period
        error = (bar_beat - self.position + 0.5) % 1.0 - 0.5
        self.position += 0.3 * error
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


class MoodFinder:
    """Chilled, normal or big: the last few seconds' loudness against the last minute's."""

    CHUNK, RECENT, MEMORY = 0.5, 8, 120  # seconds; chunks (4 s); chunks (one minute)
    CHILLED, BIG = 0.75, 1.12

    def __init__(self):
        self._chunks: deque[float] = deque(maxlen=self.MEMORY)
        self._sum = self._n = self._time = 0.0
        self.mood = "normal"

    def step(self, f: AudioFeatures | None, dt: float) -> str:
        if f is None:
            self.__init__()
            return self.mood
        self._sum, self._n, self._time = self._sum + f.energy / (f.gain or 1.0), self._n + 1, self._time + dt
        if self._time >= self.CHUNK:
            self._chunks.append(self._sum / self._n)
            self._sum = self._n = self._time = 0.0
            if len(self._chunks) >= 3 * self.RECENT:
                recent = list(self._chunks)[-self.RECENT:]
                usual = sorted(self._chunks)[len(self._chunks) // 2]
                ratio = sum(recent) / len(recent) / usual if usual > 0 else 1.0
                self.mood = "chilled" if ratio < self.CHILLED else "big" if ratio > self.BIG else "normal"
        return self.mood


class SectionFinder:
    """Breakdown, build-up and drop, from how the bass and the rest compare with the last minute."""

    CHUNK = 0.25  # seconds
    KICK = 0.6  # seconds: always holds at least one kick at 100 BPM or more
    MEMORY = 240  # chunks: one minute
    BEFORE = 16  # chunks (4 s) that must have been without the bass for a drop
    LOW, BACK, JUMP = 0.5, 0.7, 2.0
    DUE_BEFORE, DUE_BACK, DUE_JUMP = 6, 0.6, 1.35  # the same, when the analysis says a drop is due
    RISE = 1.25
    GAP = 8.0  # seconds between drops, at least

    def __init__(self):
        self._t = 0.0
        self._recent: deque[tuple[float, float]] = deque()  # (time, bass) over KICK seconds
        self._bass: deque[float] = deque(maxlen=self.MEMORY)  # one kick level per chunk
        self._top: deque[float] = deque(maxlen=self.MEMORY)  # one mid + high level per chunk
        self._sum = self._n = 0.0
        self._next = self.CHUNK
        self._last_drop = -1e9
        self.section = "groove"
        self._build_top = 0.0

    def step(self, f: AudioFeatures, dt: float, drop_soon: bool = False, due: bool = False) -> bool:
        """Returns True at the moment a drop lands."""
        self._t += dt
        gain = f.gain or 1.0
        bass, top = f.bass / gain, (f.mid + f.high) / gain
        self._recent.append((self._t, bass))
        while self._t - self._recent[0][0] > self.KICK:
            self._recent.popleft()
        kick = max(b for _, b in self._recent)
        self._sum, self._n = self._sum + top, self._n + 1
        dropped = self._is_drop(bass, due)
        if self._t >= self._next:
            self._next = self._t + self.CHUNK
            self._bass.append(kick)
            self._top.append(self._sum / self._n)
            self._sum = self._n = 0.0
            if not dropped:
                self._find_section(kick, drop_soon)
        if dropped:
            self._last_drop, self.section = self._t, "drop"
        return dropped

    def dropped_now(self) -> None:
        self._last_drop = self._t

    def _loud(self) -> float:
        return sorted(self._bass)[int(0.7 * (len(self._bass) - 1))]

    def _is_drop(self, bass: float, due: bool) -> bool:
        if len(self._bass) < self.BEFORE + 4 or self._t - self._last_drop < self.GAP:
            return False
        chunks, back, jump = ((self.DUE_BEFORE, self.DUE_BACK, self.DUE_JUMP) if due
                              else (self.BEFORE, self.BACK, self.JUMP))
        before = max(list(self._bass)[-chunks:])
        return before > 0 and bass >= jump * before and bass >= back * self._loud()

    def _find_section(self, kick: float, drop_soon: bool) -> None:
        n = 12  # chunks: three seconds
        if len(self._bass) < n + 4:
            return
        if self.section in ("groove", "drop"):
            if max(list(self._bass)[-n:]) < self.LOW * self._loud():
                self.section = "breakdown"
            return
        if kick >= self.BACK * self._loud():
            self.section = "groove"  # the bass came back without a jump
            return
        top = list(self._top)
        now = sum(top[-8:]) / 8
        if self.section == "breakdown":
            earlier = top[-32:-16]
            rising = len(earlier) == 16 and now >= self.RISE * sum(earlier) / 16 > 0
            if rising or drop_soon:
                self.section, self._build_top = "build", now
        else:
            self._build_top = max(self._build_top, now)
            if now < 0.5 * self._build_top and not drop_soon:
                self.section = "breakdown"


class MusicTracker:
    def __init__(self):
        self.clock = BeatClock()
        self._finder = SectionFinder()
        self._anchor = 0  # the clock's count at beat 1 of the bar
        self._whole = 0
        self._since = 0.0  # position where the current section began
        self._section = "groove"
        self._t, self._dropped = 0.0, -1e9

    def step(self, features: AudioFeatures | None, dt: float, bpm: float | None = None,
             plan: Plan | None = None, hit: bool = False) -> Music:
        """`hit`: the DJ pressed DROP, so this is the drop whatever the music or the plan says."""
        exact = plan is not None and plan.exact
        if exact and plan.bar_beat is not None and plan.period:
            position = self.clock.follow(plan.bar_beat, plan.period, dt)
            out = round(plan.bar_beat - (position - self._anchor)) % 4
            self._anchor -= out  # the bar line is known too
        else:
            position = self.clock.step(features is not None and features.beat, dt, bpm)
        ticks = max(0, math.floor(position) - self._whole)
        self._whole = max(self._whole, math.floor(position))
        self._t += dt
        if features is None:
            self._finder, drop, section = SectionFinder(), False, "groove"  # judge what comes next afresh
        elif exact:
            drop, section = self._from_plan(plan, position)
            self._finder = SectionFinder()
        else:
            drop, section = self._by_ear(features, dt, plan, position)
        if hit:
            drop = True
            section = self._finder.section = "drop"
            self._finder.dropped_now()
        if drop:
            self._anchor = round(position)  # a drop lands on beat 1, which is how the bar is found
            self._dropped = self._t
            if self._whole < self._anchor:  # the drop is the beat: it must not be counted again next step
                ticks, self._whole = ticks + self._anchor - self._whole, self._anchor
        if drop or section != self._section:
            self._section, self._since = section, position
        build = min(1.0, (position - self._since) / BUILD_BEATS) if section == "build" else 0.0
        if section == "build" and exact and plan.drop_in is not None:
            build = min(1.0, max(0.0, 1 - plan.drop_in / (BUILD_BEATS * self.clock.period)))
        return Music(position, max(0, self._whole - self._anchor), ticks, section, drop, build)

    def _in_drop(self, position: float) -> bool:
        return self._section == "drop" and position - self._since < DROP_BEATS

    def _from_plan(self, plan: Plan, position: float) -> tuple[bool, str]:
        near = plan.drop_in
        if near is not None and -0.5 < near <= 0.02 and self._t - self._dropped > 2.0:
            return True, "drop"
        beats_left = near / self.clock.period if near is not None and near > 0 else None
        if beats_left is not None and beats_left <= (BUILD_BEATS if plan.quiet or plan.buildup else SHORT_BUILD):
            return False, "build"
        if plan.quiet:
            return False, "breakdown"
        return False, "drop" if self._in_drop(position) else "groove"

    def _by_ear(self, features: AudioFeatures, dt: float, plan: Plan | None, position: float) -> tuple[bool, str]:
        finder, near = self._finder, plan.drop_in if plan else None
        soon = near is not None and 0 <= near <= HINT_BEATS * self.clock.period
        drop = finder.step(features, dt, soon, near is not None and abs(near) <= DUE)
        if not drop:
            if soon and plan.buildup and finder.section in ("groove", "breakdown"):
                finder.section = "build"  # some build-ups keep their bass: only the analysis sees them
            elif finder.section == "drop" and self._section == "drop" and not self._in_drop(position):
                finder.section = "groove"
        return drop, finder.section
