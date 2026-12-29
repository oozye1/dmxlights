"""A pretend laser, for development and testing: nothing here can reach real hardware.

SimulatedLaser reads a DMX frame the way the laser's manual says the laser would. It knows
nothing about OutputStage, so it is an independent check on what the app sends.
SimulatedDriver takes the place of the DMX adapter and logs the laser's channels.
"""
from __future__ import annotations

import time
from pathlib import Path

from .patch import Patch, PatchedFixture


class SimulatedLaser:
    def __init__(self, fixture: PatchedFixture):
        if fixture.profile.kind != "laser":
            raise ValueError(f"{fixture.name} is not a laser")
        self.fixture = fixture

    def values(self, frame: bytes) -> dict[str, int]:
        base = self.fixture.address - 1
        return {ch: frame[base + i] for i, ch in enumerate(self.fixture.profile.channels)}

    def decode(self, frame: bytes) -> dict:
        """What the laser would be doing with this frame."""
        profile, values = self.fixture.profile, self.values(frame)
        found = profile.lookup("mode", values["mode"])
        mode = found.name if found else "unknown"
        channels = []
        for i, (ch, value) in enumerate(values.items()):
            r = profile.lookup(ch, value, mode)
            channels.append({"dmx": self.fixture.address + i, "channel": ch, "value": value,
                             "setting": r.name if r else None, "meaning": r.label if r else ""})
        return {"address": self.fixture.address, "profile": profile.id, "mode": mode,
                "emitting": mode != "off", "channels": channels}


class SimulatedDriver:
    """Stands in for the DMX adapter. Writes a CSV row whenever the laser's channels change."""

    def __init__(self, laser: SimulatedLaser, log: Path):
        self._laser, self._path = laser, Path(log)
        self._file = None
        self._last: tuple | None = None

    def open(self) -> None:
        self._path.parent.mkdir(parents=True, exist_ok=True)
        self._file = self._path.open("w", encoding="utf-8")
        self._file.write("time,emitting," + ",".join(self._laser.fixture.profile.channels) + "\n")

    def send(self, frame: bytes) -> None:
        if self._file is None:
            raise OSError("simulated adapter not open")
        row = tuple(self._laser.values(frame).values())
        if row != self._last:
            self._last = row
            on = int(self._laser.decode(frame)["emitting"])
            self._file.write(f"{time.time():.3f},{on}," + ",".join(map(str, row)) + "\n")
            self._file.flush()

    def close(self) -> None:
        if self._file is not None:
            self._file.close()
            self._file = None


def find_laser(patch: Patch) -> SimulatedLaser | None:
    return next((SimulatedLaser(f) for f in patch.fixtures if f.profile.kind == "laser"), None)
