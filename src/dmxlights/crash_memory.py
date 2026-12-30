"""Brings the DJ's live choices back after a crash. Never the laser or the strobe: those always come back off.

The crash guard names a temporary file that lives as long as it does, so an ordinary start finds nothing and
begins with everything normal. It is on the system drive and never touched by the light engine."""
from __future__ import annotations

import json
import os
import threading
from pathlib import Path

from .control import ControlState

VARIABLE = "DMXLIGHTS_LIVE"


def restore(control: ControlState, path: Path) -> bool:
    try:
        live = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(live, dict):
            return False
        control.restore(live)
        return True
    except (OSError, ValueError, TypeError):
        return False


def keep(control: ControlState, path: Path, stop: threading.Event, every: float = 0.2) -> None:
    """Write the choices down whenever they change, until `stop`."""
    saved = None
    while not stop.wait(every):
        live = control.live()
        if live != saved:
            try:
                tmp = path.with_suffix(".tmp")
                tmp.write_text(json.dumps(live), encoding="utf-8")
                os.replace(tmp, path)
                saved = live
            except OSError:
                pass  # try again next time round


def start(control: ControlState, stop: threading.Event) -> None:
    if name := os.environ.get(VARIABLE):
        restore(control, Path(name))
        threading.Thread(target=keep, args=(control, Path(name), stop), name="crash-memory", daemon=True).start()
