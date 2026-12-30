"""Main loop: audio -> looks -> OutputStage -> shared frame buffer."""
from __future__ import annotations

import dataclasses
import threading
import time

from .bands import BandChoice, BandShow
from .control import ControlState
from .laser_show import LaserShow, check_shape
from .looks import LookEngine, ParLook
from .music import DROP_BEATS, MoodFinder, MusicTracker
from .palettes import MoodColours
from .patch import Patch
from .patterns import PatternMarks
from .sender import FrameBuffer
from .shows import Shows
from .stage import OutputStage
from .venue import VenueStore


HOLD_SECONDS = 2.5


class Engine:
    def __init__(self, patch: Patch, store: VenueStore, control: ControlState, stage: OutputStage,
                 audio, look: LookEngine, buf: FrameBuffer):
        self.patch, self.store, self.control = patch, store, control
        self.stage, self.audio, self.look, self.buf = stage, audio, look, buf
        self._reconnects_seen = buf.reconnects
        self.last_features = None
        self.beats = 0  # beats heard so far, for the page's beat light
        self._hold_until: float | None = None
        self._window_seen = None
        self._errors = 0
        self._tracker = MusicTracker()  # the one beat and section that every light follows
        self.section: str | None = None
        self._big_until = 0.0  # beats: the DROP button holds the drop until here
        self._palettes = MoodColours()
        self._mood = MoodFinder()
        self._mood_by_hand: str | None = None
        self.bands = BandShow(BandChoice())  # how bright each light is
        self._show = LaserShow()
        self._pars = ParLook()
        self.patterns = PatternMarks()  # none passed until told otherwise
        self.shows = Shows()  # the saved show of each track
        self.follower = None  # optional: which track is playing and where (never allowed to stop the lights)

    def tick(self, now: float, dt: float) -> None:
        self.control.check_page(now)
        if self.buf.reconnects != self._reconnects_seen:
            self._reconnects_seen = self.buf.reconnects
            self.control.reset_laser()  # adapter came back: the laser must be re-armed by hand
            self._hold_until = now + HOLD_SECONDS
        venue = self.store.get()
        if self._hold_until is None or venue.window != self._window_seen:
            self._hold_until = now + HOLD_SECONDS  # first tick or window edited: head may be travelling
            self._window_seen = venue.window
        feats = self.audio.latest(now)
        self.last_features = feats
        self.beats += feats is not None and feats.beat
        bpm = plan = None
        if self.follower is not None:
            try:
                self.follower.update(now, feats)
                bpm = (self.follower.state() or {}).get("bpm")
                plan = self.follower.plan()
                self.shows.step(self.follower.place(), self.control, now)
            except Exception:
                pass
        hit = self.control.take_drop() and feats is not None
        music = self._tracker.step(feats, min(0.25, max(0.0, dt)), bpm, plan, hit)
        if not self.control.drops:
            music = dataclasses.replace(music, section="groove", drop=False, build=0.0)
        if hit:
            self._big_until = music.position + DROP_BEATS
        elif feats is None:
            self._big_until = 0.0
        by_button = music.position < self._big_until
        if by_button:
            music = dataclasses.replace(music, section="drop", drop=hit, build=0.0)
        self.section = music.section if feats is not None and (self.control.drops or by_button) else None
        mood = self._mood.step(feats, min(0.25, max(0.0, dt)))
        mood = {"breakdown": "chilled", "build": "normal", "drop": "big"}.get(music.section, mood)
        palette = self._palettes.step(music, mood)
        palette = palette if self.control.mood_colours else None
        hits = self.bands.step(feats, min(0.25, max(0.0, dt)))
        heads = self.look.step(feats, dt, self.control.mode, music, self.control.move)
        pars = self._pars.step(heads, feats, dt, self.control.mode, music)
        if feats is not None and self.control.mode == "auto" and music.section not in ("breakdown", "build"):
            dropping = music.section == "drop"
            if dropping:  # everything hits together, whatever band it follows
                hits = {name: max(h, heads["head1"].dimmer) for name, h in hits.items()}
            heads, pars = (self.bands.light(x, hits, not dropping, palette) for x in (heads, pars))
        if now < self._hold_until:  # dark while the heads travel to their pose
            heads = {k: dataclasses.replace(v, dimmer=0.0, strobe=0.0) for k, v in heads.items()}
        checked = self.patterns.ok
        by_hand = self.control.mood
        picked, self._mood_by_hand = by_hand is not None and by_hand != self._mood_by_hand, by_hand
        dance, sweep = self._show.step(feats, dt, self.control.mode, venue.laser,
                                       dance=self.control.dance, sweep=self.control.sweep, bpm=bpm, allowed=checked, music=music, pulse=hits["laser"],
                                       suited=self.patterns.suited(by_hand or mood), change=picked)
        checking = self.control.pattern_check(now)
        if checking is not None:  # a person is judging this pattern at a safe wall: show it and nothing else
            dance, sweep, checked = check_shape(venue.laser, *checking), 0, frozenset({checking[0]})
        frame = self.stage.render(
            venue, {**heads, **pars}, self.control.laser_on, self.control.blackout,
            self.control.strobe_enabled, self.control.overrides(), dance=dance,
            par_sound=self.control.mode == "auto", builtin=self.control.builtin(), sweep=sweep,
            off=self.control.off, no_strobe=self.control.no_strobe,
            flash=None if now < self._hold_until else self.control.strobe_flash(now),
            test=self.control.test_flash(now), checked=checked,
        )
        self.buf.write(frame, now)
        self.buf.ack_reconnects(self._reconnects_seen)

    def tick_safe(self, now: float, dt: float) -> None:
        try:
            self.tick(now, dt)
        except Exception:
            self._errors += 1
            if self._errors == 1:
                import traceback
                traceback.print_exc()
            self.control.reset_laser()
            self.buf.write(bytes(512), now)  # go dark now rather than leave the last frame up

    def warning(self) -> str | None:
        return f"Internal error in the light engine ({self._errors} so far): lights held dark." if self._errors else None

    def run(self, stop: threading.Event, fps: int = 30) -> None:
        period = 1.0 / fps
        last = time.monotonic()
        while not stop.is_set():
            now = time.monotonic()
            self.tick_safe(now, now - last)
            last = now
            stop.wait(max(0.0, period - (time.monotonic() - now)))
