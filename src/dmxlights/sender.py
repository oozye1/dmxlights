"""DMX output: driver protocol, shared frame buffer and the sender loop.

The sender runs in its own process. If the controller stops writing frames (crash,
hang), the buffer goes stale and the sender puts zeros on the wire.
"""
from __future__ import annotations

import multiprocessing
import time
from typing import Callable, Protocol

DMX_BAUD = 250000


class AdapterUnavailable(RuntimeError):
    pass


class DmxDriver(Protocol):
    def open(self) -> None: ...
    def send(self, frame: bytes) -> None: ...
    def close(self) -> None: ...


class FakeDriver:
    """Test driver: records frames; can raise OSError on chosen send call numbers."""

    def __init__(self, fail_on_send: set[int] | None = None):
        self.frames: list[bytes] = []
        self.fail_on_send = fail_on_send or set()
        self.send_calls = 0
        self.opens = 0
        self.closes = 0

    def open(self) -> None:
        self.opens += 1

    def send(self, frame: bytes) -> None:
        self.send_calls += 1
        if self.send_calls in self.fail_on_send:
            raise OSError("fake send failure")
        self.frames.append(bytes(frame))

    def close(self) -> None:
        self.closes += 1


def _load_ftd2xx():
    try:
        import ftd2xx  # lazy: needs the FTDI D2XX driver DLL, which may not be installed
    except (ImportError, OSError) as e:
        raise AdapterUnavailable(
            f"FTDI D2XX driver not available ({e}). Install the FTDI D2XX driver and plug in the adapter."
        ) from e
    return ftd2xx


class FtdiOpenDmxDriver:
    """Open DMX style FTDI adapter: 250000 baud, 8 data bits, 2 stop bits, no parity."""

    def __init__(self, index: int = 0):
        self._index = index
        self._dev = None

    def open(self) -> None:
        ftd = _load_ftd2xx()
        try:
            dev = ftd.open(self._index)
            dev.resetDevice()
            dev.setBaudRate(DMX_BAUD)
            dev.setDataCharacteristics(8, 2, 0)
            dev.setFlowControl(0, 0, 0)
            dev.clrRts()
            dev.purge(3)
        except Exception as e:  # ftd2xx.DeviceError and friends
            raise OSError(f"cannot open FTDI adapter {self._index}: {e}") from e
        self._dev = dev

    def send(self, frame: bytes) -> None:
        dev = self._dev
        if dev is None:
            raise OSError("adapter not open")
        try:
            dev.setBreakOn()
            time.sleep(0.001)  # break >= 88 us; Windows sleep granularity makes it longer, which DMX tolerates
            dev.setBreakOff()
            dev.write(b"\x00" + bytes(frame))  # start code 0 + channel data
        except Exception as e:
            raise OSError(f"adapter write failed: {e}") from e

    def close(self) -> None:
        dev, self._dev = self._dev, None
        if dev is not None:
            try:
                dev.close()
            except Exception:
                pass


def probe_adapters() -> list[str]:
    """Descriptions of attached D2XX devices. Raises AdapterUnavailable if the driver is missing."""
    ftd = _load_ftd2xx()
    try:
        devices = ftd.listDevices(2) or ()  # 2 = by description
    except Exception as e:
        raise AdapterUnavailable(f"could not list FTDI devices: {e}") from e
    return [d.decode(errors="replace") if isinstance(d, bytes) else str(d) for d in devices]


class FrameBuffer:
    """512-byte frame plus heartbeat time, shared between processes."""

    def __init__(self):
        self._data = multiprocessing.RawArray("B", 512)
        self._heartbeat = multiprocessing.RawValue("d", float("-inf"))
        self._reconnects = multiprocessing.RawValue("i", 0)
        self._acked = multiprocessing.RawValue("i", 0)
        self._connected = multiprocessing.RawValue("i", 0)

    def write(self, frame: bytes, now: float) -> None:
        n = min(len(frame), 512)
        self._data[:n] = frame[:n]
        self._heartbeat.value = now

    def read(self) -> tuple[bytes, float]:
        return bytes(self._data), self._heartbeat.value

    @property
    def connected(self) -> bool:
        """Whether the sender has a working DMX adapter right now."""
        return bool(self._connected.value)

    def set_connected(self, on: bool) -> None:
        self._connected.value = int(on)

    @property
    def reconnects(self) -> int:
        return self._reconnects.value

    def note_reconnect(self) -> None:
        self._reconnects.value += 1

    @property
    def acked(self) -> int:
        return self._acked.value

    def ack_reconnects(self, n: int) -> None:
        """Engine calls this once it has reset the laser for reconnect count n."""
        self._acked.value = n


def frame_for_wire(buf: FrameBuffer, now: float, channels_used: int, stale_after: float = 1.0) -> bytes:
    data, heartbeat = buf.read()
    if buf.reconnects != buf.acked or now - heartbeat > stale_after:
        return bytes(channels_used)
    return data[:channels_used]


def run_sender(
    buf: FrameBuffer,
    channels_used: int,
    driver_factory: Callable[[], DmxDriver],
    stop,
    fps: int = 30,
    clock: Callable[[], float] = time.monotonic,
    sleep: Callable[[float], None] = time.sleep,
) -> None:
    """Send frames until `stop.is_set()`. Zeros first, zeros on stop, reconnect on error."""
    period = 1.0 / fps
    zeros = bytes(channels_used)
    driver: DmxDriver | None = None
    had_failure = False
    try:
        while not stop.is_set():
            started = clock()
            if driver is None:
                try:
                    candidate = driver_factory()
                    candidate.open()
                    candidate.send(zeros)  # always start dark
                    driver = candidate
                    buf.set_connected(True)
                    if had_failure:
                        buf.note_reconnect()
                        had_failure = False
                except Exception:
                    had_failure = True
                    sleep(0.5)
                    continue
            try:
                driver.send(frame_for_wire(buf, clock(), channels_used))
            except Exception:
                had_failure = True
                buf.set_connected(False)
                try:
                    driver.close()
                except Exception:
                    pass
                driver = None
                sleep(0.5)
                continue
            sleep(max(0.0, period - (clock() - started)))
    finally:
        buf.set_connected(False)
        if driver is not None:
            try:
                driver.send(zeros)
            except Exception:
                pass
            try:
                driver.close()
            except Exception:
                pass


def sender_main(buf: FrameBuffer, channels_used: int, stop, simulate_log: str | None = None) -> None:
    """Entry point for the sender process (must be importable for Windows spawn).

    With `simulate_log` the DMX adapter is never opened: frames go to a pretend laser.
    """
    parent = multiprocessing.parent_process()

    class _Stop:
        def is_set(self) -> bool:
            return stop.is_set() or (parent is not None and not parent.is_alive())

    factory: Callable[[], DmxDriver] = FtdiOpenDmxDriver
    if simulate_log is not None:
        from .patch import default_patch
        from .simulator import SimulatedDriver, find_laser

        factory = lambda: SimulatedDriver(find_laser(default_patch()), simulate_log)  # noqa: E731
    run_sender(buf, channels_used, factory, _Stop())
