"""OutputStage: the only place DMX channel values are produced.

Every safety rule lives here so that no code path (audio looks, explorer sliders,
venue loading) can bypass it.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Mapping

from .patch import Patch
from .patterns import slot_of
from .venue import HeadConfig, LaserSetup, VenueConfig

LASER_ON_MODE = 96  # inside the laser's manual range (64-127)
HEAD_PAN_SPEED = 128
NO_WINDOW_POSE = (128, 128)
# The par can's built-in sound-to-light mode (found with the channel explorer).
PAR_SOUND_CHANNEL, PAR_SOUND_VALUE = "ch6", 255
# Built-in modes the DJ can switch on from the page. The head reset range (251-255) is never used.
HEAD_MACRO = {"random": 100, "voice": 200}
LASER_BUILTIN_MODE = {"auto": 160, "sound": 224}  # inside the manual's auto (128-191) and sound (192-255) ranges

# Sideways aim sweep: never further than this many steps from the set-up aim point.
SWEEP_SPAN = 24

# The only laser channels dance mode may change. Mode, aim and dots always come from the set-up.
_LASER_DANCE = ("pattern", "rotation", "h_flip", "v_flip", "size", "colour")
# These change where the beams go, so they only move for a pattern someone has checked at a safe wall.
_NEEDS_CHECK = ("pattern", "rotation", "h_flip", "v_flip")

# Per-channel upper limits for the laser while it is "on" (manual mode).
_LASER_MAX = {
    "pattern": 255,
    "rotation": 127,
    "h_flip": 127,
    "v_flip": 127,
    "h_pos": 127,
    "v_pos": 127,
    "size": 63,
    "colour": 127,
    "dots_lines": 255,
}


@dataclass(frozen=True)
class HeadIntent:
    """Look for one head. All values 0.0-1.0; pan/tilt are positions inside the window."""

    pan: float = 0.5
    tilt: float = 0.5
    dimmer: float = 0.0
    red: float = 0.0
    green: float = 0.0
    blue: float = 0.0
    white: float = 0.0
    strobe: float = 0.0


def _unit(x: float) -> float:
    if x != x:  # NaN
        return 0.5
    return min(1.0, max(0.0, float(x)))


def _byte(x) -> int:
    return int(min(255, max(0, round(x))))


class OutputStage:
    def __init__(self, patch: Patch):
        self._patch = patch
        self._last_pose: dict[str, tuple[int, int]] = {}

    def render(
        self,
        venue: VenueConfig,
        heads: Mapping[str, HeadIntent],
        laser_on: bool,
        blackout: bool,
        strobe_enabled: bool,
        overrides: Mapping[str, Mapping[str, int]],
        dance: LaserSetup | None = None,
        par_sound: bool = False,
        builtin: Mapping | None = None,
        sweep: int = 0,
        off: frozenset[str] = frozenset(),
        no_strobe: frozenset[str] = frozenset(),
        flash: bool | None = None,
        test: tuple[str, bool] | None = None,
        checked: frozenset[int] = frozenset(),
    ) -> bytes:
        builtin = builtin or {}
        frame = bytearray(512)
        for pf in self._patch.fixtures:
            base = pf.address - 1
            kind = pf.profile.kind
            dark = blackout or pf.name in off
            may_strobe = strobe_enabled and pf.name not in no_strobe
            if kind == "head":
                self._head(frame, base, pf, venue, heads, dark, may_strobe, overrides)
                if not dark and builtin.get("head") in HEAD_MACRO:
                    frame[base + pf.profile.offset("macro")] = HEAD_MACRO[builtin["head"]]
            elif kind == "laser":
                self._laser(frame, base, pf, venue, laser_on and not dark, dance, builtin, sweep, checked)
            elif kind == "par":
                if not dark:
                    self._par(frame, base, pf, heads.get(pf.name, HeadIntent()), may_strobe)
                    self._apply_overrides(frame, base, pf, overrides, may_strobe)
            elif not dark:
                if par_sound and pf.name == "par":
                    frame[base + pf.profile.offset(PAR_SOUND_CHANNEL)] = PAR_SOUND_VALUE
                self._apply_overrides(frame, base, pf, overrides)
            if flash is not None and may_strobe and not dark and kind in ("head", "par"):
                if kind == "par" or (venue.window is not None and not builtin.get("head")):
                    self._flash(frame, base, pf, flash)
            if test is not None and test[0] == pf.name and not dark and kind in ("head", "par"):
                self._flash(frame, base, pf, test[1])
        return bytes(frame)

    @staticmethod
    def _flash(frame, base, pf, lit: bool) -> None:
        """Full white or dark, for one moment of the manual strobe or a light test. Done with the dimmer, not the
        lights' own strobe, so every light flashes together and at a known, safe speed."""
        for ch in ("dimmer", "red", "green", "blue", "white"):
            if ch in pf.profile.channels:
                frame[base + pf.profile.offset(ch)] = 255 if lit else 0
        frame[base + pf.profile.offset("strobe")] = 0

    # -- heads ---------------------------------------------------------------
    def _head(self, frame, base, pf, venue, heads, blackout, strobe_enabled, overrides):
        off = pf.profile.offset
        name = pf.name
        cfg = venue.heads.get(name, HeadConfig())
        intent = heads.get(name, HeadIntent())

        if blackout:
            pan, tilt = self._last_pose.get(name, NO_WINDOW_POSE)
            frame[base + off("pan")] = pan
            frame[base + off("tilt")] = tilt
            frame[base + off("pan_speed")] = HEAD_PAN_SPEED
            return  # dimmer, colours, strobe, macro stay 0; overrides ignored

        frame[base + off("pan_speed")] = HEAD_PAN_SPEED
        w = venue.window
        if w is None:
            pan, tilt = NO_WINDOW_POSE
        else:
            pan = self._scale(w.pan_min, w.pan_max, _unit(intent.pan), cfg.invert_pan)
            tilt = self._scale(w.tilt_min, w.tilt_max, _unit(intent.tilt), cfg.invert_tilt)
            frame[base + off("dimmer")] = _byte(_unit(intent.dimmer) * 255)
            frame[base + off("red")] = _byte(_unit(intent.red) * 255)
            frame[base + off("green")] = _byte(_unit(intent.green) * 255)
            frame[base + off("blue")] = _byte(_unit(intent.blue) * 255)
            frame[base + off("white")] = _byte(_unit(intent.white) * 255)
            if strobe_enabled:
                s = _unit(intent.strobe)
                frame[base + off("strobe")] = 0 if s == 0 else _byte(10 + s * 245)
        frame[base + off("pan")] = pan
        frame[base + off("tilt")] = tilt

        self._apply_overrides(frame, base, pf, overrides, strobe_enabled)
        self._last_pose[name] = (frame[base + off("pan")], frame[base + off("tilt")])

    @staticmethod
    def _scale(lo: int, hi: int, v: float, invert: bool) -> int:
        span = (hi - lo) * v
        return _byte(hi - span if invert else lo + span)

    # -- LED pars ------------------------------------------------------------
    @staticmethod
    def _par(frame, base, pf, intent: HeadIntent, strobe_enabled: bool) -> None:
        """Colour and brightness only; the mode channel stays 0, so the par never runs its own show."""
        off = pf.profile.offset
        frame[base + off("dimmer")] = _byte(_unit(intent.dimmer) * 255)
        for colour in ("red", "green", "blue"):  # no white LEDs: white is all three
            frame[base + off(colour)] = _byte(_unit(getattr(intent, colour) + intent.white) * 255)
        s = _unit(intent.strobe)
        if strobe_enabled and s > 0:
            frame[base + off("strobe")] = _byte(8 + s * 247)

    # -- laser ---------------------------------------------------------------
    def _laser(self, frame, base, pf, venue, on: bool, dance: LaserSetup | None, builtin: Mapping, sweep: int = 0,
               checked: frozenset[int] = frozenset()):
        if not on:
            return  # every laser channel stays 0
        off = pf.profile.offset
        frame[base + off("mode")] = LASER_ON_MODE
        for ch, top in _LASER_MAX.items():
            value = getattr(venue.laser, ch)
            if dance is not None and ch in _LASER_DANCE and (ch not in _NEEDS_CHECK or slot_of(dance.pattern) in checked):
                value = getattr(dance, ch)
                if ch == "size":
                    value = max(value, venue.laser.size)  # larger value = smaller pattern: never bigger than set up
            if ch == "h_pos":  # the one aim channel that may swing, and only a little
                value += max(-SWEEP_SPAN, min(SWEEP_SPAN, int(sweep)))
            frame[base + off(ch)] = min(top, _byte(value))
        mode = builtin.get("laser")
        if mode in LASER_BUILTIN_MODE:  # the laser's own programmes; aim stays in the position range
            frame[base + off("mode")] = LASER_BUILTIN_MODE[mode]
            frame[base + off("pattern")] = int(builtin.get("laser_programme", 0)) * 64 + 10

    # -- overrides (explorer / set-up sliders) -------------------------------
    @staticmethod
    def _apply_overrides(frame, base, pf, overrides, may_strobe: bool = False):
        for ch, value in overrides.get(pf.name, {}).items():
            if pf.profile.kind == "head" and ch == "macro":
                continue
            if ch == "strobe" and not may_strobe:  # a slider left up must not outlive the strobe switch
                continue
            try:
                frame[base + pf.profile.offset(ch)] = _byte(value)
            except KeyError:
                continue
