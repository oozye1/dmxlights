"""Patch: which fixture sits at which DMX address."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Sequence

from .profiles import FixtureProfile, builtin_profile


class PatchError(ValueError):
    pass


@dataclass(frozen=True)
class PatchedFixture:
    name: str
    profile: FixtureProfile
    address: int  # 1-512


class Patch:
    def __init__(self, fixtures: Sequence[PatchedFixture]):
        used: dict[int, str] = {}
        names: set[str] = set()
        for f in fixtures:
            if f.name in names:
                raise PatchError(f"duplicate fixture name {f.name!r}")
            names.add(f.name)
            last = f.address + len(f.profile.channels) - 1
            if f.address < 1 or last > 512:
                raise PatchError(f"{f.name}: channels {f.address}-{last} outside 1-512")
            for ch in range(f.address, last + 1):
                if ch in used:
                    raise PatchError(f"{f.name} overlaps {used[ch]} at channel {ch}")
                used[ch] = f.name
        self._fixtures = tuple(fixtures)
        self._by_name = {f.name: f for f in fixtures}

    @property
    def fixtures(self) -> tuple[PatchedFixture, ...]:
        return self._fixtures

    def fixture(self, name: str) -> PatchedFixture:
        return self._by_name[name]

    def channel(self, fixture: str, channel_name: str) -> int:
        """1-based DMX channel number."""
        f = self._by_name[fixture]
        return f.address + f.profile.offset(channel_name)

    @property
    def channels_used(self) -> int:
        return max(f.address + len(f.profile.channels) - 1 for f in self._fixtures)


def default_patch() -> Patch:
    gwong = builtin_profile("gwong_80w")
    return Patch(
        [
            PatchedFixture("head1", gwong, 1),
            PatchedFixture("head2", gwong, 11),
            PatchedFixture("laser", builtin_profile("alien_laser"), 21),
            # par can: only its sound mode (ch6) is known; the rest is for the channel explorer
            PatchedFixture("par", builtin_profile("generic16"), 31),
            PatchedFixture("par2", builtin_profile("aimkap_par"), 51),
            PatchedFixture("par3", builtin_profile("aimkap_par"), 61),
        ]
    )
