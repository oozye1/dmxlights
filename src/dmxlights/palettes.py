"""Colours by the mood of the music: soft ones for quiet parts, strong ones for the loudest."""
from __future__ import annotations

from .music import Music

# bass, mid, treble. Each mood goes round its own palettes.
PALETTES = {
    "chilled": (("#1a30ff", "#00a5ff", "#7a5cff"), ("#5a20ff", "#ff50b0", "#4080ff"), ("#00807f", "#0090ff", "#60ffc8")),
    "normal": (("#2040ff", "#ff00c0", "#00e0ff"), ("#ff6000", "#ff0080", "#ffb000"), ("#00ff60", "#0080ff", "#c0ff00")),
    "big": (("#ff0000", "#ff7000", "#ffffff"), ("#ff0080", "#00ffff", "#ffff00"), ("#ff0000", "#4000ff", "#00ffff")),
}
HOLD_BEATS = 64  # sixteen bars of one palette


class MoodColours:
    """Changes only on a bar line, so it can never flicker."""

    def __init__(self):
        self._mood = "normal"
        self._n = 0

    def step(self, music: Music, mood: str) -> dict[str, str]:
        if (mood != self._mood and music.every(4)) or music.drop:
            self._mood = mood
        elif music.every(HOLD_BEATS):
            self._n += 1
        choice = PALETTES[self._mood]
        return dict(zip(("bass", "mid", "high"), choice[self._n % len(choice)]))
