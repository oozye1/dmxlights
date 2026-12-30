"""Sound to light: each light follows the bass, the mid, the treble, or any mix of them."""
from __future__ import annotations

import dataclasses
import json
import math
import re
import threading
from pathlib import Path
from typing import Mapping

from .audio import AudioFeatures

BANDS = ("bass", "mid", "high")
DEFAULTS = {"head1": ("mid", "high"), "head2": ("mid", "high"), "par2": ("bass",), "par3": ("bass",), "laser": ("bass",)}
COLOURS = {"bass": "#ff0000", "mid": "#00ff00", "high": "#0000ff"}
GLOW = 0.3  # brightness between hits while music plays: the lights never look dead
FALL = 0.25  # seconds for a hit to fade to about a third
HIT_GAP = 0.29  # seconds between hits on one light: at most 3.5 a second, whatever the hi-hats do
CREEP = 0.6  # how fast the brightness may rise between hits, per second


def full_colour(text) -> str:
    """#rrggbb at full strength (the hits set the brightness). Raises ValueError for black or nonsense."""
    if not isinstance(text, str) or not re.fullmatch(r"#[0-9a-fA-F]{6}", text):
        raise ValueError("colour must look like #ff8800")
    rgb = [int(text[i:i + 2], 16) for i in (1, 3, 5)]
    if max(rgb) == 0:
        raise ValueError("black would switch the light off: pick a brighter colour")
    return "#" + "".join(f"{round(c * 255 / max(rgb)):02x}" for c in rgb)


class BandLevels:
    """0-1 for each band against its own last few seconds, so quiet vocals still show beside a big bassline."""

    MEMORY = 8.0  # seconds
    SILENT = 0.004

    def __init__(self):
        self._high = dict.fromkeys(BANDS, 0.0)
        self._low: dict[str, float] = {}  # the steady level under the hits

    def step(self, f: AudioFeatures | None, dt: float) -> dict[str, float]:
        out = {}
        keep = math.exp(-max(0.0, dt) / self.MEMORY)
        for band in BANDS:
            v = min(1.0, max(0.0, getattr(f, band))) if f is not None else 0.0
            hi = self._high[band] = max(v, self._high[band] * keep)
            lo = self._low[band] = min(v, self._low.get(band, v) + (hi - self._low.get(band, v)) * (1 - keep))
            span = max(hi - lo, 0.4 * hi)  # a steady note is not a hit, and is not blown up into a flicker
            out[band] = 0.0 if v < self.SILENT or span <= 0 else min(1.0, max(0.0, (v - lo) / span))
        return out


class Punch:
    """One light's brightness: jumps up on a hit, fades down, and cannot be made to flash fast."""

    def __init__(self):
        self.level = 0.0
        self._since = HIT_GAP
        self.hit = False  # whether the last step was a hit

    def step(self, target: float, dt: float) -> float:
        self._since += dt
        self.hit = False
        self.level *= math.exp(-dt / FALL)
        if target > self.level:
            if target - self.level > 0.1 and self._since >= HIT_GAP:
                self.level, self._since, self.hit = target, 0.0, True
            else:
                self.level = min(target, self.level + CREEP * dt)
        return self.level


class BandChoice:
    """Which bands each light follows, and the colour of each band. Thread-safe and remembered between runs."""

    def __init__(self, path: Path | None = None):
        self._path = Path(path) if path else None
        self._lock = threading.Lock()  # writers only: the light engine reads without it, so a slow disk cannot stop the lights
        self._chosen = dict(DEFAULTS)
        self._colours = dict(COLOURS)
        self._coloured = True  # hits in the band's colour; off = colours change with the beat
        try:
            saved = json.loads(self._path.read_text(encoding="utf-8")) if self._path else {}
            for name, bands in saved.items():
                if name in DEFAULTS and isinstance(bands, list):
                    self._chosen[name] = tuple(b for b in BANDS if b in bands)
            self._coloured = saved.get("coloured", True) is not False
            for band, colour in saved.get("colours", {}).items():
                if band in COLOURS:
                    self._colours[band] = full_colour(colour)
        except (OSError, ValueError, AttributeError, TypeError):
            pass

    @property
    def coloured(self) -> bool:
        return self._coloured

    def colours(self) -> dict[str, str]:
        return dict(self._colours)

    def set_coloured(self, on: bool) -> None:
        with self._lock:
            self._coloured = bool(on)
            self._save()

    def set_colour(self, band: str, colour: str) -> None:
        if band not in COLOURS:
            raise ValueError(f"band must be one of {BANDS}")
        colour = full_colour(colour)
        with self._lock:
            self._colours[band] = colour
            self._save()

    def get(self) -> dict[str, tuple[str, ...]]:
        return dict(self._chosen)

    def set(self, light: str, bands) -> None:
        if light not in DEFAULTS:
            raise ValueError(f"{light} cannot follow the bands")
        if not set(bands) <= set(BANDS):
            raise ValueError(f"bands must be from {BANDS}")
        with self._lock:
            self._chosen[light] = tuple(b for b in BANDS if b in bands)
            self._save()

    def _save(self) -> None:
        if self._path is None:
            return
        try:
            self._path.parent.mkdir(parents=True, exist_ok=True)
            tmp = self._path.with_suffix(".tmp")
            tmp.write_text(json.dumps({**self._chosen, "colours": self._colours, "coloured": self._coloured}), encoding="utf-8")
            tmp.replace(self._path)
        except OSError:
            pass  # still changes for tonight, even if it cannot be remembered


class BandShow:
    def __init__(self, choice: BandChoice):
        self.choice = choice
        self.levels = dict.fromkeys(BANDS, 0.0)
        self._finder = BandLevels()
        self._punch = {name: Punch() for name in DEFAULTS}
        self._band: dict[str, str] = {}  # the band of each light's last hit

    def step(self, f: AudioFeatures | None, dt: float) -> dict[str, float]:
        """0-1 per light: the strongest of the bands it follows."""
        self.levels = self._finder.step(f, dt)
        out = {}
        for name, bands in self.choice.get().items():
            punch, top = self._punch[name], max(bands, key=self.levels.get, default=None)
            out[name] = punch.step(self.levels[top] if top else 0.0, dt)
            if top is None:
                self._band.pop(name, None)
            elif punch.hit or self._band.get(name) not in bands:  # only on a hit: colours must not flicker either
                self._band[name] = top
        return out

    def light(self, intents: Mapping, hits: Mapping[str, float], coloured: bool = True,
              palette: Mapping[str, str] | None = None) -> dict:
        """Positions stay as they are. Brightness, and the colour if wanted, come from each light's bands.
        `palette`: band colours to use instead of the DJ's own."""
        colours = {} if not coloured else palette or (self.choice.colours() if self.choice.coloured else {})
        out = {}
        for name, i in intents.items():
            if name in hits:
                i = dataclasses.replace(i, dimmer=GLOW + (1 - GLOW) * hits[name])
                colour = colours.get(self._band.get(name))
                if colour:
                    r, g, b = (int(colour[k:k + 2], 16) / 255 for k in (1, 3, 5))
                    i = dataclasses.replace(i, red=r, green=g, blue=b, white=0.0)
            out[name] = i
        return out
