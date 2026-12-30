"""VirtualDJ tells us which file is playing and exactly where in it.

VirtualDJ connects to us (its option os2lDirectIp = 127.0.0.1:9996). OS2L is its lighting link; the
"subscribe" message used here is VirtualDJ's own addition. We only ever ask, never control: nothing
sent from here can change what VirtualDJ plays.
"""
from __future__ import annotations

import codecs
import json
import re
import socket
import threading
import time
from dataclasses import dataclass

PORT = 9996
DECKS = (1, 2, 3, 4)
ASKED = ("get_filepath", "get_position", "play", "is_audible", "get_bpm")
STALE = 2.0  # seconds without a new position from a playing deck: do not trust it
_TRIGGER = re.compile(r"deck (\d) (\w+)")
_MAX_BUFFER = 1_000_000


@dataclass(frozen=True)
class Playing:
    deck: int
    path: str
    fraction: float  # 0-1 through the track, at time `at`
    at: float
    bpm: float | None  # as it sounds now, with the pitch slider


def _is_on(value) -> bool:
    return value.strip().lower() in ("on", "true", "yes", "1") if isinstance(value, str) else bool(value)


class DeckState:
    """What VirtualDJ last said about its decks. Thread-safe."""

    def __init__(self):
        self._lock = threading.Lock()
        self._decks: dict[int, dict] = {}
        self._current: int | None = None

    def reset(self) -> None:
        with self._lock:
            self._decks, self._current = {}, None

    def handle(self, message, now: float) -> None:
        if not isinstance(message, dict) or message.get("evt") != "subscribed":
            return
        m = _TRIGGER.fullmatch(str(message.get("trigger", "")).strip())
        if not m or "value" not in message:
            return
        value = message["value"]
        with self._lock:
            deck = self._decks.setdefault(int(m[1]), {})
            if m[2] in ("get_position", "get_bpm"):
                try:
                    value = float(value)
                except (TypeError, ValueError):
                    return
                if m[2] == "get_position":
                    if not 0.0 <= value <= 1.0:
                        return
                    deck["at"] = now
            elif m[2] == "get_filepath" and value != deck.get("get_filepath"):
                deck.pop("get_position", None)  # another track: the old place means nothing
            deck[m[2]] = value

    @property
    def known(self) -> bool:
        with self._lock:
            return bool(self._decks)

    def playing(self, now: float) -> Playing | None:
        """The deck the crowd hears. In a mix it stays with the old track until that is gone."""
        with self._lock:
            live = [n for n, d in sorted(self._decks.items())
                    if d.get("get_filepath") and "get_position" in d and _is_on(d.get("play", False))
                    and _is_on(d.get("is_audible", True)) and now - d["at"] <= STALE]
            if self._current not in live:
                self._current = live[0] if live else None
            if self._current is None:
                return None
            d = self._decks[self._current]
            return Playing(self._current, str(d["get_filepath"]), d["get_position"], d["at"], d.get("get_bpm") or None)


def split_messages(buffer: str) -> tuple[list, str]:
    """JSON objects arrive one after another with nothing agreed between them."""
    out, decoder = [], json.JSONDecoder()
    while True:
        start = buffer.find("{")
        if start < 0:
            return out, ""
        try:
            message, end = decoder.raw_decode(buffer, start)
        except ValueError:
            return out, buffer[start:] if len(buffer) - start < _MAX_BUFFER else ""
        out.append(message)
        buffer = buffer[end:]


class VirtualDjLink:
    def __init__(self, port: int = PORT, clock=time.monotonic):
        self.state, self._port, self._clock = DeckState(), port, clock
        self._stop = threading.Event()
        self._connected = False
        self.error: str | None = None

    @property
    def connected(self) -> bool:
        return self._connected and self.state.known

    def start(self) -> None:
        try:
            self._server = socket.create_server(("127.0.0.1", self._port))  # this PC only
        except OSError as e:
            self.error = f"VirtualDJ link is off: port {self._port} is in use ({e})"
            return
        self._port = self._server.getsockname()[1]
        self._server.settimeout(0.5)
        threading.Thread(target=self._serve, name="virtualdj", daemon=True).start()

    @property
    def port(self) -> int:
        return self._port

    def stop(self) -> None:
        self._stop.set()

    def _serve(self) -> None:
        with self._server:
            while not self._stop.is_set():
                try:
                    conn, _ = self._server.accept()
                except OSError:
                    continue
                try:
                    with conn:
                        self._talk(conn)
                except Exception:
                    pass  # whatever went wrong, the lights fall back to listening; wait for a new connection
                self._connected = False
                self.state.reset()

    def _talk(self, conn: socket.socket) -> None:
        conn.settimeout(0.5)
        ask = [f"deck {d} {what}" for d in DECKS for what in ASKED]  # must be one message
        conn.sendall(json.dumps({"evt": "subscribe", "trigger": ask}).encode())
        self._connected, buffer = True, ""
        decoder = codecs.getincrementaldecoder("utf-8")("replace")
        while not self._stop.is_set():
            try:
                data = conn.recv(65536)
            except socket.timeout:
                continue
            if not data:
                return
            messages, buffer = split_messages(buffer + decoder.decode(data))
            for message in messages:
                self.state.handle(message, self._clock())
