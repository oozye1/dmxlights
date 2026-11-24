"""OutputStage: the only place DMX channel values are produced.

Every safety rule lives here so that no code path (audio looks, explorer sliders,
venue loading) can bypass it.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Mapping

from .patch import Patch
from .venue import HeadConfig, VenueConfig

LASER_ON_MODE = 96  # inside the laser's manual range (64-127)
HEAD_PAN_SPEED = 128
NO_WINDOW_POSE = (128, 128)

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
    ) -> bytes:
        frame = bytearray(512)
        for pf in self._patch.fixtures:
            base = pf.address - 1
            kind = pf.profile.kind
            if kind == "head":
                self._head(frame, base, pf, venue, heads, blackout, strobe_enabled, overrides)
            elif kind == "laser":
                self._laser(frame, base, pf, venue, laser_on and not blackout)
            elif not blackout:
                self._apply_overrides(frame, base, pf, overrides)
        return bytes(frame)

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

        self._apply_overrides(frame, base, pf, overrides)
        self._last_pose[name] = (frame[base + off("pan")], frame[base + off("tilt")])

    @staticmethod
    def _scale(lo: int, hi: int, v: float, invert: bool) -> int:
        span = (hi - lo) * v
        return _byte(hi - span if invert else lo + span)

    # -- laser ---------------------------------------------------------------
    def _laser(self, frame, base, pf, venue, on: bool):
        if not on:
            return  # every laser channel stays 0
        off = pf.profile.offset
        frame[base + off("mode")] = LASER_ON_MODE
        for ch, top in _LASER_MAX.items():
            frame[base + off(ch)] = min(top, _byte(getattr(venue.laser, ch)))

    # -- overrides (explorer / set-up sliders) -------------------------------
    @staticmethod
    def _apply_overrides(frame, base, pf, overrides):
        for ch, value in overrides.get(pf.name, {}).items():
            if pf.profile.kind == "head" and ch == "macro":
                continue
            try:
                frame[base + pf.profile.offset(ch)] = _byte(value)
            except KeyError:
                continue
