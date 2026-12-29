"""Which track is playing, and where in it. Reads VirtualDJ's history and corrects the position by ear.

VirtualDJ logs each track it plays (file, size, start time). That names the track; the live sound then
fixes the position when the DJ pauses, cues or jumps, by lining up recent loudness with the saved map.
"""
from __future__ import annotations

import re
import time
from collections import deque
from dataclasses import dataclass
from pathlib import Path

import numpy as np

from . import analysis

_TAG = re.compile(r"<(\w+)>(.*?)</\1>")
LOCK_NEAR = 0.72  # match needed within NEAR seconds of where the history clock says we are
LOCK_FAR = 0.85  # match needed to jump somewhere else in the track (the DJ cued or seeked)
FAR_MARGIN = 0.1  # and it must beat the best match near the clock by this much
NEAR = 20
WINDOW = 30  # seconds of live sound compared
SEARCH_LOCKED = 15  # seconds either side of the current position once locked
BAND_KEYS = ("bass", "mid", "high", "energy")
EVAL_EVERY = 2.0


@dataclass(frozen=True)
class Played:
    path: str
    name: str
    size: int
    start: float  # epoch seconds
    artist: str
    title: str

    @property
    def key(self) -> str:
        return analysis.key_for(self.name, self.size)


def parse_history(text: str) -> list[Played]:
    out, meta = [], None
    for raw in text.splitlines():
        line = raw.strip().lstrip("\ufeff")
        if line.startswith("#EXTVDJ:"):
            meta = dict(_TAG.findall(line))
        elif line and not line.startswith("#"):
            if meta and meta.get("filesize", "").isdigit() and meta.get("lastplaytime", "").isdigit():
                out.append(Played(line, re.split(r"[\\/]", line)[-1], int(meta["filesize"]),
                                  float(meta["lastplaytime"]), meta.get("artist", ""), meta.get("title", "")))
            meta = None
    return out


class HistoryReader:
    def __init__(self, folder: Path):
        self._folder = Path(folder)
        self._cache: tuple | None = None

    def latest(self) -> list[Played]:
        try:
            files = sorted(self._folder.glob("*.m3u"))
            if not files:
                return []
            newest = files[-1]
            stamp = (newest.name, newest.stat().st_mtime_ns, newest.stat().st_size)
            if self._cache is None or self._cache[0] != stamp:
                self._cache = (stamp, parse_history(newest.read_text(encoding="utf-8", errors="replace")))
            return self._cache[1]
        except OSError:
            return []


def _corr(a: np.ndarray, b: np.ndarray) -> float:
    a, b = a - a.mean(), b - b.mean()
    d = float(np.sqrt((a * a).sum() * (b * b).sum()))
    return float((a * b).sum() / d) if d > 1e-9 else 0.0


class TrackFollower:
    def __init__(self, reader: HistoryReader, analysis_dir: Path, epoch_clock=time.time):
        self._reader, self._dir, self._epoch = reader, Path(analysis_dir), epoch_clock
        self._key = None
        self._played: Played | None = None
        self._data: dict | None = None
        self._offset: float | None = None  # track position minus monotonic time, once locked
        self._corr = 0.0
        self._pending: float | None = None  # a lock candidate waiting for a second agreeing look
        self._live: deque[tuple[float, tuple]] = deque()  # (mono time, bass/mid/high/overall level in dB)
        self._last_eval = -1e9
        self._now = 0.0

    # -- feeding ---------------------------------------------------------------
    def update(self, now: float, features) -> None:
        self._now = now
        history = self._reader.latest()
        played = history[-1] if history else None
        key = played.key if played else None
        if key != self._key or (played and played.start != self._played.start if self._played else False):
            self._key, self._played = key, played
            self._data = analysis.load_by_key(self._dir, key) if key else None
            self._offset, self._corr, self._pending, self._live = None, 0.0, None, deque()
            self._last_eval = -1e9
        if features is not None:
            db = tuple(20 * np.log10(max(float(getattr(features, k)) / features.gain, 1e-4)) for k in BAND_KEYS)
            self._live.append((now, db))
        while self._live and now - self._live[0][0] > WINDOW + 8:
            self._live.popleft()
        if self._data and now - self._last_eval >= EVAL_EVERY:
            self._last_eval = now
            self._align(now)

    def _clock_position(self, now: float) -> float:
        return self._epoch() - self._played.start

    def _map(self) -> np.ndarray:
        """The saved map as channels x seconds (dB bands), or the 0-1 energy curve for older analysis files."""
        bands = self._data.get("bands")
        if bands and all(k in bands for k in BAND_KEYS):
            return np.array([bands[k] for k in BAND_KEYS], dtype=np.float64)
        return np.asarray(self._data["energy"], dtype=np.float64)[None, :]

    def _align(self, now: float) -> None:
        saved = self._map()
        if len(self._live) < 10 or now - self._live[0][0] < WINDOW - 2:
            return
        secs = np.floor(np.array([t for t, _ in self._live]) - (now - WINDOW)).astype(int)
        raw = np.array([v for _, v in self._live])  # samples x 4
        live = np.full((4, WINDOW), np.nan)
        for sec in range(1, WINDOW + 1):
            m = secs == sec
            if m.any():
                live[:, sec - 1] = raw[m].mean(axis=0)
        if np.isnan(live[0]).sum() > 3:
            return
        for row in live:  # fill the odd missing second
            bad = np.isnan(row)
            if bad.any():
                row[bad] = np.interp(np.flatnonzero(bad), np.flatnonzero(~bad), row[~bad])
        if saved.shape[0] == 1:
            live = live[3:4]  # older analysis files only have the overall level
        if live.std(axis=1).max() < 1.0:
            return  # silence or a flat signal cannot be lined up
        locked = self._offset is not None
        centre = (self._offset + now) if locked else self._clock_position(now)
        scores = {}
        for q in range(WINDOW - 1, saved.shape[1]):
            seg = saved[:, q - WINDOW + 1:q + 1]
            scores[q] = float(np.mean([_corr(live[c], seg[c]) for c in range(live.shape[0])]))
        if not scores:
            return
        reach = SEARCH_LOCKED if locked else NEAR
        near = {q: c for q, c in scores.items() if abs(q - centre) <= reach}
        if not near:
            return
        near_q = max(near, key=near.get)
        far_q = max((q for q in scores if abs(q - centre) > reach), key=scores.get, default=None)
        median = float(np.median(list(scores.values())))
        choice = None
        if near[near_q] >= (0.6 if locked else LOCK_NEAR) and near[near_q] - median >= 0.3:
            choice = near_q
        if far_q is not None and scores[far_q] >= LOCK_FAR and scores[far_q] - near[near_q] >= FAR_MARGIN \
                and scores[far_q] - median >= 0.3:
            choice = far_q
        if choice is not None:
            offset = choice - now
            if locked and choice == near_q:
                self._offset, self._corr, self._pending = offset, scores[choice], None
            elif self._pending is not None and abs(offset - self._pending) <= 2.0:
                self._offset, self._corr, self._pending = offset, scores[choice], None
            else:
                self._pending = offset  # needs the next look to agree
        else:
            self._pending = None
            if locked:
                self._corr = max(0.0, self._corr - 0.05)  # trust fades while nothing agrees
                if self._corr < 0.3:
                    self._offset = None

    # -- reading ---------------------------------------------------------------
    def state(self) -> dict | None:
        if self._played is None:
            return None
        p = self._played
        out = {"artist": p.artist, "title": p.title, "analysed": self._data is not None,
               "position": None, "confidence": 0.0, "bpm": None, "next_event": None}
        if self._data is None:
            return out
        locked = self._offset is not None
        position = (self._offset + self._now) if locked else self._clock_position(self._now)
        out.update(position=round(float(position), 2), confidence=round(self._corr if locked else 0.0, 2),
                   bpm=self._data.get("bpm"))
        upcoming = [e for e in self._data.get("events", [])
                    if e["type"] in ("drop", "breakdown", "buildup") and e["start"] > position]
        if upcoming:
            e = min(upcoming, key=lambda e: e["start"])
            out["next_event"] = {"type": e["type"], "in": round(e["start"] - position, 1)}
        return out
