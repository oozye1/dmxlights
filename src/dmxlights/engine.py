"""Main loop: audio -> looks -> OutputStage -> shared frame buffer."""
from __future__ import annotations

import threading
import time

from .control import ControlState
from .looks import LookEngine
from .patch import Patch
from .sender import FrameBuffer
from .stage import OutputStage
from .venue import VenueStore


class Engine:
    def __init__(self, patch: Patch, store: VenueStore, control: ControlState, stage: OutputStage,
                 audio, look: LookEngine, buf: FrameBuffer):
        self.patch, self.store, self.control = patch, store, control
        self.stage, self.audio, self.look, self.buf = stage, audio, look, buf
        self._reconnects_seen = buf.reconnects
        self.last_features = None

    def tick(self, now: float, dt: float) -> None:
        self.control.check_page(now)
        if self.buf.reconnects != self._reconnects_seen:
            self._reconnects_seen = self.buf.reconnects
            self.control.reset_laser()  # adapter came back: the laser must be re-armed by hand
        feats = self.audio.latest(now)
        self.last_features = feats
        heads = self.look.step(feats, dt, self.control.mode)
        frame = self.stage.render(
            self.store.get(), heads, self.control.laser_on, self.control.blackout,
            self.control.strobe_enabled, self.control.overrides(),
        )
        self.buf.write(frame, now)

    def run(self, stop: threading.Event, fps: int = 30) -> None:
        period = 1.0 / fps
        last = time.monotonic()
        while not stop.is_set():
            now = time.monotonic()
            try:
                self.tick(now, now - last)
            except Exception:
                # never let a bug here leave stale lights on: stop writing, the sender's watchdog zeros the wire
                import traceback
                traceback.print_exc()
            last = now
            stop.wait(max(0.0, period - (time.monotonic() - now)))
