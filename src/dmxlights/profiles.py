"""Fixture profiles: named channel layouts loaded from JSON files."""
from __future__ import annotations

import json
import sys
from dataclasses import dataclass
from pathlib import Path


def profiles_dir() -> Path:
    if getattr(sys, "frozen", False):  # packaged .exe: unpacked beside the code
        return Path(sys._MEIPASS) / "profiles"
    return Path(__file__).resolve().parents[2] / "profiles"


@dataclass(frozen=True)
class FixtureProfile:
    id: str
    kind: str  # "head" | "laser" | "generic"
    channels: tuple[str, ...]

    def offset(self, name: str) -> int:
        """0-based channel offset within the fixture. KeyError if absent."""
        try:
            return self.channels.index(name)
        except ValueError:
            raise KeyError(name) from None


def load_profile(path: Path) -> FixtureProfile:
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    return FixtureProfile(data["id"], data["kind"], tuple(data["channels"]))


def builtin_profile(profile_id: str) -> FixtureProfile:
    return load_profile(profiles_dir() / f"{profile_id}.json")
