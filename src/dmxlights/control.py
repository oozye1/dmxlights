"""ControlState: the DJ's live switches. Thread-safe.

The laser is never armed by anything except set_laser(True) from the laser switch.
"""
from __future__ import annotations

import threading

from .looks import MOVES
from .patterns import MOODS

MODES = ("auto", "calm")
BUILTIN = {"head": ("random", "voice"), "laser": ("auto", "sound")}
SWEEPS = ("sweep", "fan")
# The strobe is manual, short and slow. Flashing can trigger seizures: do not loosen these lightly.
STROBE_MAX_SECONDS = 3.0  # one burst, however long the button is held
STROBE_REST_SECONDS = 5.0  # before the next burst
STROBE_HZ = 3.5  # flashes a second: event-safety guidance is 4 at most, and frames can land a little early
_NO_BUILTIN = {"head": None, "laser": None, "laser_programme": 0}

DROP_GAP = 2.0  # seconds between presses of DROP, so it cannot be used as a strobe
TEST_SECONDS = 3.0  # "Test" on the page: one light blinks white, slowly, for this long


class ControlState:
    def __init__(self):
        self._lock = threading.Lock()
        self._laser_on = False
        self._blackout = False
        self._mode = "auto"
        self._strobe = False
        self._strobe_from: float | None = None  # start of the burst now running
        self._strobe_ready = float("-inf")  # when the next burst may start
        self._mood: str | None = None  # laser patterns picked by hand; None = by the music. Never saved
        self._drops = False  # follow breakdowns, build-ups and drops: off at every start, never saved
        self._move: str | None = None  # head movement picked by hand; None = by the music. Never saved
        self._mood_colours = False  # colours by the mood of the music instead of the DJ's own: off at every start
        self._drop_pressed = False  # the DROP button, until the engine has acted on it
        self._drop_ready = float("-inf")
        self._dance = False  # laser dance: off at every start, never saved
        self._sweep: str | None = None  # laser aim effect: off at every start, never saved
        self._builtin = dict(_NO_BUILTIN)  # the devices' own modes: off at every start, never saved
        self._overrides: dict[str, dict[str, int]] = {}
        self._no_strobe: set[str] = set()  # lights that never strobe, even when strobe is allowed; never saved
        self._check: tuple[int, float] | None = None  # (laser pattern being checked, start)
        self._test: tuple[str, float] | None = None  # (light, start)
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
                self._check = None
                self._sweep = None  # re-arming always starts with a still beam
            return True

    def reset_laser(self) -> None:
        with self._lock:
            self._laser_on = False
            self._check = None
            self._sweep = None
            self._builtin["laser"] = None

    # -- blackout ------------------------------------------------------------
    def engage_blackout(self) -> None:
        with self._lock:
            self._blackout = True
            self._check = None
            self._test = None
            self._strobe_from = None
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
            if not on:
                self._strobe_from = None

    def fire_strobe(self, now: float) -> bool:
        """Start one burst. It ends by itself after STROBE_MAX_SECONDS, even if the page vanishes."""
        with self._lock:
            if not self._strobe or self._blackout or now < self._strobe_ready:
                return False
            self._strobe_from = now
            self._strobe_ready = now + STROBE_MAX_SECONDS + STROBE_REST_SECONDS
            return True

    def stop_strobe(self, now: float) -> None:
        with self._lock:
            if self._strobe_from is not None and now - self._strobe_from < STROBE_MAX_SECONDS:
                self._strobe_ready = now + STROBE_REST_SECONDS
            self._strobe_from = None

    def strobe_flash(self, now: float) -> bool | None:
        """None: no strobe. Otherwise whether the lights are lit at this moment of the burst."""
        with self._lock:
            start = self._strobe_from
            if start is None or not 0 <= now - start < STROBE_MAX_SECONDS:
                self._strobe_from = None
                return None
            return ((now - start) * STROBE_HZ) % 1.0 < 0.4

    def strobe_wait(self, now: float) -> float:
        """Seconds until the next burst may start."""
        with self._lock:
            return max(0.0, self._strobe_ready - now)

    def set_builtin(self, device: str, mode: str | None, programme: int = 0) -> None:
        if device not in BUILTIN or (mode is not None and mode not in BUILTIN[device]):
            raise ValueError(f"{device}: mode must be one of {BUILTIN.get(device)}")
        if not 0 <= programme <= 3:
            raise ValueError("programme must be 0-3")
        with self._lock:
            self._builtin[device] = mode  # never touches the laser switch
            if device == "laser":
                self._check = None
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

    # -- checking laser patterns at a safe wall --------------------------------
    def check_pattern(self, slot: int | None, now: float) -> bool:
        """Show one pattern on its own, moving, to be judged. Never arms the laser: it must be on already."""
        with self._lock:
            if slot is None:
                self._check = None
                return True
            if not self._laser_on:
                return False
            self._builtin["laser"] = None
            self._sweep = None
            self._check = (slot, now)
            return True

    def pattern_check(self, now: float) -> tuple[int, float] | None:
        """(pattern, seconds it has been showing) while one is being checked."""
        with self._lock:
            return None if self._check is None else (self._check[0], max(0.0, now - self._check[1]))

    @property
    def mood(self) -> str | None:
        with self._lock:
            return self._mood

    def set_mood(self, mood: str | None) -> None:
        if mood is not None and mood not in MOODS:
            raise ValueError(f"mood must be one of {MOODS}")
        with self._lock:
            self._mood = mood  # never touches the laser switch

    @property
    def drops(self) -> bool:
        with self._lock:
            return self._drops

    def set_drops(self, on: bool) -> None:
        with self._lock:
            self._drops = bool(on)

    @property
    def move(self) -> str | None:
        with self._lock:
            return self._move

    def set_move(self, move: str | None) -> None:
        if move is not None and move not in MOVES:
            raise ValueError(f"move must be one of {MOVES}")
        with self._lock:
            self._move = move

    @property
    def mood_colours(self) -> bool:
        with self._lock:
            return self._mood_colours

    def set_mood_colours(self, on: bool) -> None:
        with self._lock:
            self._mood_colours = bool(on)

    def hit_drop(self, now: float) -> bool:
        """The DROP button: everything big, now. Never touches the laser switch or the strobe."""
        with self._lock:
            if self._blackout or self._mode == "calm" or now < self._drop_ready:
                return False
            self._drop_pressed, self._drop_ready = True, now + DROP_GAP
            return True

    def take_drop(self) -> bool:
        """True once for each press."""
        with self._lock:
            pressed, self._drop_pressed = self._drop_pressed and not self._blackout, False
            return pressed

    # -- crash memory ----------------------------------------------------------
    def live(self) -> dict:
        """What a restart after a crash must bring back. The laser and the strobe are left out on purpose."""
        with self._lock:
            return {"blackout": self._blackout, "mode": self._mode, "drops": self._drops, "dance": self._dance,
                    "mood": self._mood, "move": self._move, "mood_colours": self._mood_colours,
                    "off": sorted(self._off), "no_strobe": sorted(self._no_strobe)}

    def restore(self, live: dict) -> None:
        for key, setter in (("mode", self.set_mode), ("drops", self.set_drops), ("dance", self.set_dance),
                            ("mood", self.set_mood), ("move", self.set_move), ("mood_colours", self.set_mood_colours)):
            try:
                if key in live:
                    setter(live[key])
            except (ValueError, TypeError):
                pass
        for key, setter in (("off", self.set_fixture), ("no_strobe", self.set_light_strobe)):
            for name in live.get(key) or ():
                setter(str(name), False)
        if live.get("blackout"):
            self.engage_blackout()

    # -- one light on or off (the laser has its own switch) --------------------
    def set_fixture(self, name: str, on: bool) -> None:
        with self._lock:
            if on:
                self._off.discard(name)
            else:
                self._off.add(name)
                self._overrides.pop(name, None)  # it must not come back on at an old slider

    def set_light_strobe(self, name: str, on: bool) -> None:
        """Whether this light may strobe. The master strobe switch must be on as well."""
        with self._lock:
            (self._no_strobe.discard if on else self._no_strobe.add)(name)

    @property
    def no_strobe(self) -> frozenset[str]:
        with self._lock:
            return frozenset(self._no_strobe)

    def test_light(self, name: str, now: float) -> bool:
        with self._lock:
            if self._blackout or name in self._off:
                return False
            self._test = (name, now)
            return True

    def test_flash(self, now: float) -> tuple[str, bool] | None:
        """The light being tested and whether it is lit just now: once a second, half on."""
        with self._lock:
            if self._test is None or not 0 <= now - self._test[1] < TEST_SECONDS:
                self._test = None
                return None
            return self._test[0], (now - self._test[1]) % 1.0 < 0.5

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
                self._check = None
                self._sweep = None
                self._builtin = dict(_NO_BUILTIN)
                self._strobe_from = None
                self._overrides = {}  # forgotten set-up sliders must not hold a head forever

    def snapshot(self) -> dict:
        with self._lock:
            return {
                "laser_on": self._laser_on,
                "blackout": self._blackout,
                "mode": self._mode,
                "strobe_enabled": self._strobe,
                "dance": self._dance,
                "drops": self._drops,
                "mood": self._mood,
                "move": self._move,
                "mood_colours": self._mood_colours,
                "sweep": self._sweep,
                "checking": None if self._check is None else self._check[0],
                "off": sorted(self._off),
                "no_strobe": sorted(self._no_strobe),
                "builtin": dict(self._builtin),
                "page_seen": self._page_seen_at is not None,
            }
