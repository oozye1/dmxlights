"""Venue configuration: movement window, head inverts, laser set-up.

The laser on/off state is deliberately NOT part of this config and is never saved.
"""
from __future__ import annotations

import dataclasses
import json
import threading
from dataclasses import dataclass, field
from pathlib import Path
from typing import Mapping


class VenueError(ValueError):
    pass


@dataclass(frozen=True)
class MovementWindow:
    pan_min: int
    pan_max: int
    tilt_min: int
    tilt_max: int


@dataclass(frozen=True)
class HeadConfig:
    invert_pan: bool = False
    invert_tilt: bool = False


@dataclass(frozen=True)
class LaserSetup:
    pattern: int = 0
    size: int = 63  # the smallest: on this laser a larger value is a smaller pattern
    colour: int = 0
    rotation: int = 0
    h_flip: int = 0
    v_flip: int = 0
    h_pos: int = 64
    v_pos: int = 64
    dots_lines: int = 0


@dataclass(frozen=True)
class VenueConfig:
    name: str
    window: MovementWindow | None
    heads: Mapping[str, HeadConfig] = field(default_factory=dict)
    laser: LaserSetup = field(default_factory=LaserSetup)


def default_venue() -> VenueConfig:
    return VenueConfig("default", None, {"head1": HeadConfig(), "head2": HeadConfig()}, LaserSetup())


# (field, max) for the laser; all minimums are 0.
_LASER_LIMITS = {
    "pattern": 255,
    "size": 63,
    "colour": 127,
    "rotation": 127,
    "h_flip": 127,
    "v_flip": 127,
    "h_pos": 127,
    "v_pos": 127,
    "dots_lines": 255,
}


def _is_byte(v) -> bool:
    return isinstance(v, int) and not isinstance(v, bool) and 0 <= v <= 255


def validate(cfg: VenueConfig) -> None:
    if not isinstance(cfg.name, str) or not cfg.name:
        raise VenueError("venue name must be a non-empty string")
    w = cfg.window
    if w is not None:
        if not all(_is_byte(v) for v in (w.pan_min, w.pan_max, w.tilt_min, w.tilt_max)):
            raise VenueError("window values must be integers 0-255")
        if not (w.pan_min < w.pan_max and w.tilt_min < w.tilt_max):
            raise VenueError("window min must be less than max")
    for name, hc in cfg.heads.items():
        if not isinstance(hc.invert_pan, bool) or not isinstance(hc.invert_tilt, bool):
            raise VenueError(f"head {name}: invert flags must be booleans")
    for fname, top in _LASER_LIMITS.items():
        v = getattr(cfg.laser, fname)
        if not (isinstance(v, int) and not isinstance(v, bool) and 0 <= v <= top):
            raise VenueError(f"laser {fname} must be an integer 0-{top}")


def _to_dict(cfg: VenueConfig) -> dict:
    return {
        "name": cfg.name,
        "window": dataclasses.asdict(cfg.window) if cfg.window else None,
        "heads": {k: dataclasses.asdict(v) for k, v in cfg.heads.items()},
        "laser": dataclasses.asdict(cfg.laser),
    }


def _from_dict(d: dict) -> VenueConfig:
    window = MovementWindow(**d["window"]) if d.get("window") else None
    heads = {k: HeadConfig(**v) for k, v in d.get("heads", {}).items()}
    laser = LaserSetup(**d.get("laser", {}))
    return VenueConfig(d["name"], window, heads, laser)


def save_venue(path: Path, cfg: VenueConfig) -> None:
    validate(cfg)
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(_to_dict(cfg), indent=2), encoding="utf-8")
    tmp.replace(path)


def load_venue(path: Path) -> VenueConfig:
    try:
        cfg = _from_dict(json.loads(Path(path).read_text(encoding="utf-8")))
    except (OSError, ValueError, KeyError, TypeError, AttributeError) as e:
        raise VenueError(f"cannot read venue {path}: {e}") from e
    validate(cfg)
    return cfg


def load_venue_or_default(path: Path) -> tuple[VenueConfig, str | None]:
    try:
        return load_venue(path), None
    except VenueError as e:
        return default_venue(), f"Using default venue (no movement window set): {e}"


class VenueStore:
    """Thread-safe holder of the active venue, persisted to one file."""

    def __init__(self, path: Path):
        self._path = Path(path)
        self._lock = threading.Lock()  # writers only: the light engine reads without it, so a slow disk cannot stop the lights
        self._cfg, self.warning = load_venue_or_default(self._path)

    def get(self) -> VenueConfig:
        return self._cfg

    def update(self, cfg: VenueConfig) -> None:
        validate(cfg)
        with self._lock:
            save_venue(self._path, cfg)
            self._cfg = cfg
            self.warning = None
