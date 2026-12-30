"""A saved light show for each track: the DJ's own button presses, played back at the same places.

It needs the exact place in the track, so it only works while VirtualDJ is linked and the track is scanned.
A show can never hold the laser switch, the strobe or the blackout: only what is in ACTIONS."""
from __future__ import annotations

import json
import threading
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

from .control import ControlState

ACTIONS = ("mode", "mood", "move", "mood_colours", "drop")
JUMP = 2.0  # seconds: a bigger step than this is the DJ moving in the track, not playing it
SAME = 0.5  # seconds: two presses of the same control this close are one


@dataclass(frozen=True)
class Place:
    key: str
    title: str
    at: float  # seconds into the track


def apply(control: ControlState, action: str, value, now: float) -> bool:
    """Raises ValueError for anything a show or a phone may not do."""
    if action == "drop":
        return control.hit_drop(now)
    if action == "mood_colours":
        if not isinstance(value, bool):
            raise ValueError("mood_colours must be true or false")
        control.set_mood_colours(value)
    elif action in ("mode", "mood", "move"):
        if value is not None and not isinstance(value, str):
            raise ValueError(f"{action} must be text")
        getattr(control, "set_" + action)(value)
    else:
        raise ValueError(f"action must be one of {ACTIONS}")
    return True


def _good_cue(c) -> dict | None:
    try:
        at, action, value = float(c["at"]), c["action"], c.get("value")
        apply(ControlState(), action, value, 0.0)
        return {"at": at, "action": action, "value": value} if 0 <= at < 36000 else None
    except (KeyError, TypeError, ValueError, AttributeError):
        return None


class Shows:
    def __init__(self, path: Path | None = None):
        self._path = Path(path) if path else None
        self._lock = threading.Lock()  # writers only: the light engine reads without it
        self._tracks: dict[str, dict] = {}  # key: {title, cues}. Replaced whole, never changed in place
        self.play = True
        self.recording = False  # off at every start
        self._key: str | None = None
        self._last: float | None = None
        self._before: dict | None = None  # the DJ's own choices, to go back to when the track ends
        try:
            saved = json.loads(self._path.read_text(encoding="utf-8")) if self._path else {}
            self.play = saved.get("play", True) is not False
            for key, track in saved.get("tracks", {}).items():
                cues = [good for c in track.get("cues", []) if (good := _good_cue(c))]
                self._tracks[key] = {"title": str(track.get("title", "")), "cues": sorted(cues, key=lambda c: c["at"])}
        except (OSError, ValueError, AttributeError, TypeError):
            pass

    # -- playing back (light engine) --------------------------------------------
    def step(self, place: Place | None, control: ControlState, now: float) -> None:
        cues = self._tracks.get(place.key, {}).get("cues") if place and self.play else None
        if not cues or place.key != self._key:
            self._leave(control, now)
        if not cues:
            return
        self._key = place.key
        if self._before is None:
            live = control.live()
            self._before = {a: live[a] for a in ACTIONS if a != "drop"}
        last, self._last = self._last, place.at
        if last is None or not 0 <= place.at - last <= JUMP:  # starting, or moved: be as the show would be here
            wanted = dict(self._before)
            wanted.update({c["action"]: c["value"] for c in cues if c["at"] <= place.at and c["action"] != "drop"})
            for action, value in wanted.items():
                apply(control, action, value, now)
            return
        for c in cues:
            if last < c["at"] <= place.at:
                apply(control, c["action"], c["value"], now)

    def _leave(self, control: ControlState, now: float) -> None:
        before, self._before, self._key, self._last = self._before, None, None, None
        for action, value in (before or {}).items():
            apply(control, action, value, now)

    # -- recording and editing (page) -------------------------------------------
    def pressed(self, action: str, value, place: Place | None) -> None:
        """The DJ used a control by hand."""
        before = self._before
        if before is not None and action in before and not self.recording:
            before[action] = value  # their choice, so it stays when the track ends
        if not self.recording or place is None:
            return
        at = round(place.at, 2)
        cues = [c for c in self.cues(place.key) if c["action"] != action or abs(c["at"] - at) > SAME]
        self._store(place.key, place.title, cues + [{"at": at, "action": action, "value": value}])

    def cues(self, key: str | None) -> list[dict]:
        return [dict(c) for c in self._tracks.get(key, {}).get("cues", [])]

    def move_cue(self, key: str, index: int, at: float | None) -> None:
        """`at`: its new place in seconds; None deletes it."""
        cues = self.cues(key)
        if not 0 <= index < len(cues):
            raise ValueError("that cue is not there any more")
        cue = cues.pop(index)
        if at is not None:
            if not 0 <= at < 36000:
                raise ValueError("the time must be inside the track")
            cues.append({**cue, "at": round(at, 2)})
        self._store(key, self._tracks[key]["title"], cues)

    def clear(self, key: str) -> None:
        self._store(key, "", [])

    def set_play(self, on: bool) -> None:
        with self._lock:
            self.play = bool(on)
            self._save()

    def _store(self, key: str, title: str, cues: list[dict]) -> None:
        with self._lock:
            tracks = dict(self._tracks)
            tracks.pop(key, None)
            if cues:
                tracks[key] = {"title": title, "cues": sorted(cues, key=lambda c: c["at"])}
            self._tracks = tracks
            self._save()

    def _save(self) -> None:
        if self._path is None:
            return
        try:
            self._path.parent.mkdir(parents=True, exist_ok=True)
            tmp = self._path.with_suffix(".tmp")
            tmp.write_text(json.dumps({"play": self.play, "tracks": self._tracks}), encoding="utf-8")
            tmp.replace(self._path)
        except OSError:
            pass  # still works tonight, even if it cannot be remembered


class Desk:
    """Every live button that a show can record comes through here, from the page or the phone."""

    def __init__(self, control: ControlState, shows: Shows | None = None,
                 place: Callable[[], Place | None] = lambda: None):
        self.control, self.shows, self.place = control, shows or Shows(), place

    def press(self, action: str, value=None) -> bool:
        done = apply(self.control, action, value, time.monotonic())
        if done:
            self.shows.pressed(action, value, self.place())
        return done

    def state(self) -> dict:
        place = self.place()
        return {"recording": self.shows.recording, "play": self.shows.play,
                "at": None if place is None else round(place.at, 1), "title": place.title if place else None,
                "cues": self.shows.cues(place.key) if place else []}
