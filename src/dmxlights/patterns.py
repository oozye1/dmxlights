"""Which of the laser's 51 patterns a person has watched, moving, at a safe wall and passed.

The manual only says there are 51, not what they look like, so none is trusted until it has been
seen. A missing or damaged file therefore means "none passed", which is the safe answer.
"""
from __future__ import annotations

import json
import threading
from pathlib import Path

PATTERN_COUNT = 51  # over 0-255, so five values each


def slot_of(value: int) -> int:
    return min(PATTERN_COUNT - 1, max(0, int(value)) // 5)


class PatternMarks:
    def __init__(self, path: Path | None = None):
        self._path = Path(path) if path else None
        self._lock = threading.Lock()
        self._marks = self._load()

    def _load(self) -> dict[int, bool]:
        if self._path is None:
            return {}
        try:
            raw = json.loads(self._path.read_text(encoding="utf-8"))
            return {int(k): v for k, v in raw.items() if isinstance(v, bool) and 0 <= int(k) < PATTERN_COUNT}
        except (OSError, ValueError, AttributeError):
            return {}

    def mark(self, slot: int, ok: bool | None) -> None:
        """True: safe to use. False: never use. None: not checked."""
        if not 0 <= slot < PATTERN_COUNT:
            raise ValueError(f"pattern must be 0-{PATTERN_COUNT - 1}")
        with self._lock:
            marks = dict(self._marks)
            marks.pop(slot, None)
            if ok is not None:
                marks[slot] = bool(ok)
            self._save(marks)

    def clear(self) -> None:
        with self._lock:
            self._save({})

    def _save(self, marks: dict[int, bool]) -> None:
        if ok_removed := {s for s, ok in self._marks.items() if ok and not marks.get(s)}:
            self._marks = {s: ok for s, ok in self._marks.items() if s not in ok_removed}  # stops now, even if the disk fails
        if self._path is not None:
            self._path.parent.mkdir(parents=True, exist_ok=True)
            tmp = self._path.with_suffix(".tmp")
            tmp.write_text(json.dumps({str(k): marks[k] for k in sorted(marks)}), encoding="utf-8")
            tmp.replace(self._path)
        self._marks = marks

    @property
    def ok(self) -> frozenset[int]:
        with self._lock:
            return frozenset(s for s, ok in self._marks.items() if ok)

    @property
    def bad(self) -> frozenset[int]:
        with self._lock:
            return frozenset(s for s, ok in self._marks.items() if not ok)
