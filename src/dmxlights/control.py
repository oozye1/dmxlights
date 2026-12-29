"""ControlState: the DJ's live switches. Thread-safe.

The laser is never armed by anything except set_laser(True) from the laser switch.
"""
from __future__ import annotations

import threading

MODES = ("auto", "calm")
BUILTIN = {"head": ("random", "voice"), "laser": ("auto", "sound")}
SWEEPS = ("sweep", "fan")
_NO_BUILTIN = {"head": None, "laser": None, "laser_programme": 0}


class ControlState:
    def __init__(self):
        self._lock = threading.Lock()
        self._laser_on = False
        self._blackout = False
        self._mode = "auto"
        self._strobe = False
        self._dance = False  # laser dance: off at every start, never saved
        self._sweep: str | None = None  # laser aim effect: off at every start, never saved
        self._builtin = dict(_NO_BUILTIN)  # the devices' own modes: off at every start, never saved
        self._overrides: dict[str, dict[str, int]] = {}
        self._off: set[str] = set()  # lights switched off by hand: all on at every start, never saved
        self._page_seen_at: float | None = None

    # -- read-only views -----------------------------------------------------
    @property
    def laser_on(self) -> bool:
        with self._lock:
            return self._laser_on

    @property
    def blackout(self) -> bool:
        with self._lock:
            return self._blackout

    @property
    def mode(self) -> str:
        with self._lock:
            return self._mode

    @property
    def strobe_enabled(self) -> bool:
        with self._lock:
            return self._strobe

    @property
    def dance(self) -> bool:
        with self._lock:
            return self._dance

    # -- laser ---------------------------------------------------------------
    def set_laser(self, on: bool) -> bool:
        with self._lock:
            if on and self._blackout:
                return False
            self._laser_on = bool(on)
            if not on:
                self._sweep = None  # re-arming always starts with a still beam
            return True

    def reset_laser(self) -> None:
        with self._lock:
            self._laser_on = False
            self._sweep = None
            self._builtin["laser"] = None

    # -- blackout ------------------------------------------------------------
    def engage_blackout(self) -> None:
        with self._lock:
            self._blackout = True
            self._laser_on = False
            self._sweep = None
            self._builtin = dict(_NO_BUILTIN)

    def release_blackout(self) -> None:
        with self._lock:
            self._blackout = False  # laser stays off; the DJ must arm it again

    # -- look settings -------------------------------------------------------
    def set_mode(self, mode: str) -> None:
        if mode not in MODES:
            raise ValueError(f"mode must be one of {MODES}")
        with self._lock:
            self._mode = mode

    def set_strobe(self, on: bool) -> None:
        with self._lock:
            self._strobe = bool(on)

    def set_builtin(self, device: str, mode: str | None, programme: int = 0) -> None:
        if device not in BUILTIN or (mode is not None and mode not in BUILTIN[device]):
            raise ValueError(f"{device}: mode must be one of {BUILTIN.get(device)}")
        if not 0 <= programme <= 3:
            raise ValueError("programme must be 0-3")
        with self._lock:
            self._builtin[device] = mode  # never touches the laser switch
            if device == "laser":
                self._builtin["laser_programme"] = programme

    def builtin(self) -> dict:
        with self._lock:
            return dict(self._builtin)

    @property
    def sweep(self) -> str | None:
        with self._lock:
            return self._sweep

    def set_sweep(self, mode: str | None) -> None:
        if mode is not None and mode not in SWEEPS:
            raise ValueError(f"sweep must be one of {SWEEPS}")
        with self._lock:
            self._sweep = mode  # never touches the laser switch

    def set_dance(self, on: bool) -> None:
        with self._lock:
            self._dance = bool(on)  # never touches the laser switch

    # -- one light on or off (the laser has its own switch) --------------------
    def set_fixture(self, name: str, on: bool) -> None:
        with self._lock:
            if on:
                self._off.discard(name)
            else:
                self._off.add(name)
                self._overrides.pop(name, None)  # it must not come back on at an old slider

    @property
    def off(self) -> frozenset[str]:
        with self._lock:
            return frozenset(self._off)

    # -- overrides (explorer / set-up sliders) -------------------------------
    def set_override(self, fixture: str, channel: str, value: int) -> None:
        v = int(min(255, max(0, value)))
        with self._lock:
            self._overrides.setdefault(fixture, {})[channel] = v

    def clear_overrides(self) -> None:
        with self._lock:
            self._overrides = {}

    def overrides(self) -> dict[str, dict[str, int]]:
        with self._lock:
            return {k: dict(v) for k, v in self._overrides.items()}

    # -- control page liveness -----------------------------------------------
    def touch(self, now: float) -> None:
        with self._lock:
            self._page_seen_at = now

    def check_page(self, now: float, timeout: float = 5.0) -> None:
        """Switch the laser off if the page was seen before but has gone quiet."""
        with self._lock:
            if self._page_seen_at is not None and now - self._page_seen_at > timeout:
                self._laser_on = False
                self._sweep = None
                self._builtin = dict(_NO_BUILTIN)
                self._overrides = {}  # forgotten set-up sliders must not hold a head forever

    def snapshot(self) -> dict:
        with self._lock:
            return {
                "laser_on": self._laser_on,
                "blackout": self._blackout,
                "mode": self._mode,
                "strobe_enabled": self._strobe,
                "dance": self._dance,
                "sweep": self._sweep,
                "off": sorted(self._off),
                "builtin": dict(self._builtin),
                "page_seen": self._page_seen_at is not None,
            }
