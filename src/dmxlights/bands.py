"""Sound to light: each light follows the bass, the mid, the treble, or any mix of them."""
from __future__ import annotations

import dataclasses
import json
import math
import threading
from pathlib import Path
from typing import Mapping

from .audio import AudioFeatures

BANDS = ("bass", "mid", "high")
DEFAULTS = {"head1": ("mid", "high"), "head2": ("mid", "high"), "par2": ("bass",), "par3": ("bass",), "laser": ("bass",)}
GLOW = 0.3  # brightness between hits while music plays: the lights never look dead
FALL = 0.25  # seconds for a hit to fade to about a third
HIT_GAP = 0.29  # seconds between hits on one light: at most 3.5 a second, whatever the hi-hats do
CREEP = 0.6  # how fast the brightness may rise between hits, per second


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

    def step(self, target: float, dt: float) -> float:
        self._since += dt
        self.level *= math.exp(-dt / FALL)
        if target > self.level:
            if target - self.level > 0.1 and self._since >= HIT_GAP:
                self.level, self._since = target, 0.0
            else:
                self.level = min(target, self.level + CREEP * dt)
        return self.level


class BandChoice:
    """Which bands each light follows. Thread-safe and remembered between runs."""

    def __init__(self, path: Path | None = None):
        self._path = Path(path) if path else None
        self._lock = threading.Lock()
        self._chosen = dict(DEFAULTS)
        try:
            saved = json.loads(self._path.read_text(encoding="utf-8")) if self._path else {}
            for name, bands in saved.items():
                if name in DEFAULTS and isinstance(bands, list):
                    self._chosen[name] = tuple(b for b in BANDS if b in bands)
        except (OSError, ValueError, AttributeError, TypeError):
            pass

    def get(self) -> dict[str, tuple[str, ...]]:
        with self._lock:
            return dict(self._chosen)

    def set(self, light: str, bands) -> None:
        if light not in DEFAULTS:
            raise ValueError(f"{light} cannot follow the bands")
        if not set(bands) <= set(BANDS):
            raise ValueError(f"bands must be from {BANDS}")
        with self._lock:
            self._chosen[light] = tuple(b for b in BANDS if b in bands)
            if self._path is None:
                return
            try:
                self._path.parent.mkdir(parents=True, exist_ok=True)
                tmp = self._path.with_suffix(".tmp")
                tmp.write_text(json.dumps(self._chosen), encoding="utf-8")
                tmp.replace(self._path)
            except OSError:
                pass  # still changes for tonight, even if it cannot be remembered


class BandShow:
    def __init__(self, choice: BandChoice):
        self.choice = choice
        self.levels = dict.fromkeys(BANDS, 0.0)
        self._finder = BandLevels()
        self._punch = {name: Punch() for name in DEFAULTS}

    def step(self, f: AudioFeatures | None, dt: float) -> dict[str, float]:
        """0-1 per light: the strongest of the bands it follows."""
        self.levels = self._finder.step(f, dt)
        return {name: self._punch[name].step(max((self.levels[b] for b in bands), default=0.0), dt)
                for name, bands in self.choice.get().items()}

    @staticmethod
    def light(intents: Mapping, hits: Mapping[str, float]) -> dict:
        """Keeps every light's colour and position; its brightness comes from its bands."""
        return {name: dataclasses.replace(i, dimmer=GLOW + (1 - GLOW) * hits[name]) if name in hits else i
                for name, i in intents.items()}
