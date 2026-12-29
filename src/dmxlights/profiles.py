"""Fixture profiles: named channel layouts loaded from JSON files."""
from __future__ import annotations

import json
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Mapping


def profiles_dir() -> Path:
    if getattr(sys, "frozen", False):  # packaged .exe: unpacked beside the code
        return Path(sys._MEIPASS) / "profiles"
    return Path(__file__).resolve().parents[2] / "profiles"


@dataclass(frozen=True)
class ValueRange:
    """What a stretch of one channel's values does, from the fixture's manual."""

    lo: int
    hi: int
    name: str
    label: str


@dataclass(frozen=True)
class FixtureProfile:
    id: str
    kind: str  # "head" | "laser" | "generic"
    channels: tuple[str, ...]
    # "channel" or "channel@mode" (when the meaning depends on the mode channel) -> its ranges
    ranges: Mapping[str, tuple[ValueRange, ...]] = field(default_factory=dict, hash=False)

    def lookup(self, channel: str, value: int, mode: str | None = None) -> ValueRange | None:
        """What `value` does on `channel`; None if the profile does not say."""
        ranges = self.ranges.get(f"{channel}@{mode}") or self.ranges.get(channel, ())
        return next((r for r in ranges if r.lo <= value <= r.hi), None)

    def offset(self, name: str) -> int:
        """0-based channel offset within the fixture. KeyError if absent."""
        try:
            return self.channels.index(name)
        except ValueError:
            raise KeyError(name) from None


def load_profile(path: Path) -> FixtureProfile:
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    channels = tuple(data["channels"])
    ranges = {key: tuple(ValueRange(*r) for r in rows) for key, rows in data.get("ranges", {}).items()}
    for key, rows in ranges.items():
        if key.split("@")[0] not in channels:
            raise ValueError(f"{path}: ranges given for unknown channel {key!r}")
        edges = [0] + [r.hi + 1 for r in rows]
        if [r.lo for r in rows] != edges[:-1] or edges[-1] != 256 or any(r.hi < r.lo for r in rows):
            raise ValueError(f"{path}: ranges for {key!r} must cover 0-255 in order, without gaps")
    return FixtureProfile(data["id"], data["kind"], channels, ranges)


def builtin_profile(profile_id: str) -> FixtureProfile:
    return load_profile(profiles_dir() / f"{profile_id}.json")
