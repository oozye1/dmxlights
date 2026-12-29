"""Audio capture (WASAPI loopback) and analysis into bass / mid / high / beat."""
from __future__ import annotations

import dataclasses
import json
import threading
import time
from collections import deque
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Protocol

import numpy as np

BASS_MAX_HZ = 150.0
MID_MAX_HZ = 2000.0
BEAT_MIN_GAP = 0.25  # seconds
_MIN_FLUX = 0.02


@dataclass(frozen=True)
class AudioFeatures:
    bass: float
    mid: float
    high: float
    energy: float
    beat: bool
    gain: float = 1.0  # how much AutoGain scaled the sound before these were measured


class Analyzer:
    def __init__(self, sample_rate: int, block: int = 1024):
        self.sample_rate = sample_rate
        self.block = block
        self._prev_bass = 0.0
        self._flux_avg = 0.0
        self._t = 0.0
        self._last_beat = -1e9

    def process(self, samples: np.ndarray) -> AudioFeatures:
        x = np.nan_to_num(np.asarray(samples, dtype=np.float32).reshape(-1))
        n = len(x)
        if n == 0:
            return AudioFeatures(0.0, 0.0, 0.0, 0.0, False)
        win = np.hanning(n).astype(np.float32)
        # Amplitude of a full-scale sine in its bin is n/4 with a Hann window.
        spec = np.abs(np.fft.rfft(x * win)) / (n / 4.0)
        freqs = np.fft.rfftfreq(n, 1.0 / self.sample_rate)

        def band(lo: float, hi: float) -> float:
            sel = (freqs >= lo) & (freqs < hi)
            if not sel.any():
                return 0.0
            return float(min(1.0, np.sqrt(np.sum(spec[sel] ** 2))))

        bass = band(1.0, BASS_MAX_HZ)
        mid = band(BASS_MAX_HZ, MID_MAX_HZ)
        high = band(MID_MAX_HZ, self.sample_rate / 2 + 1)
        energy = float(min(1.0, np.sqrt(np.mean(x * x)) * 1.4142))

        self._t += n / self.sample_rate
        flux = max(0.0, bass - self._prev_bass)
        self._prev_bass = bass
        beat = (
            flux > _MIN_FLUX
            and flux > 1.5 * self._flux_avg
            and self._t - self._last_beat >= BEAT_MIN_GAP
        )
        self._flux_avg = 0.9 * self._flux_avg + 0.1 * flux
        if beat:
            self._last_beat = self._t
        return AudioFeatures(bass, mid, high, energy, beat)


class AutoGain:
    """Scales quiet or loud sources to one working level, so the lights react the same to both.

    The loud parts of the last minute are brought to TARGET. The memory is long on purpose: a
    breakdown must still look quieter than the drop. A rise in volume is followed in seconds.
    """

    TARGET = 0.75  # energy of the loud parts after scaling
    FLOOR = 3e-4  # quieter than this is silence: it is not learned from
    LOWEST, HIGHEST = 0.25, 400.0
    CHUNK = 0.5  # seconds
    LONG, SHORT = 120, 8  # chunks: one minute, four seconds
    SMOOTH = 1.0  # seconds to glide to a new gain, so a change never looks like a beat

    def __init__(self):
        self.gain = 1.0
        self._chunks: deque[float] = deque(maxlen=self.LONG)
        self._peak = self._time = 0.0

    @staticmethod
    def _loud_part(levels) -> float:
        return sorted(levels)[int(0.8 * (len(levels) - 1))]

    def step(self, energy: float, seconds: float) -> float:
        """Learn from one block's unscaled energy; returns the gain to use for it."""
        if energy < self.FLOOR:
            return self.gain
        first = not self._chunks
        self._peak = max(self._peak, energy)
        self._time += seconds
        if first or self._time >= self.CHUNK:
            self._chunks.append(self._peak)
            self._peak = self._time = 0.0
        recent = list(self._chunks)
        level = max(self._loud_part(recent), self._loud_part(recent[-self.SHORT:]))
        want = min(self.HIGHEST, max(self.LOWEST, self.TARGET / level))
        self.gain = want if first else self.gain + (want - self.gain) * min(1.0, seconds / self.SMOOTH)
        return self.gain


class AudioSource(Protocol):
    sample_rate: int

    def read_block(self) -> np.ndarray | None: ...


_PA_LOCK = threading.Lock()  # PortAudio start-up and shut-down are not thread-safe
REOPEN_AFTER_SILENCE = 5.0


def read_available(stream, frames: int, timeout: float = 0.1) -> bytes:
    """One block if it arrives within `timeout`, else b"". A silent loopback never delivers,
    so a plain read would hang and the DJ could not switch away from it."""
    deadline = time.monotonic() + timeout
    while stream.get_read_available() < frames:
        if time.monotonic() >= deadline:
            return b""
        time.sleep(0.003)
    return stream.read(frames, exception_on_overflow=False)


class AudioChoice:
    """Which output to listen to. None means the Windows default. Remembered between runs."""

    def __init__(self, path: Path, lister: Callable[[], list[str]], override: str | None = None):
        self._path = Path(path)
        self._lister = lister
        self._lock = threading.Lock()
        self.on_change: Callable[[], None] | None = None
        self._selected = override or self._load()

    def _load(self) -> str | None:
        try:
            device = json.loads(self._path.read_text(encoding="utf-8"))["device"]
        except (OSError, ValueError, KeyError, TypeError):
            return None
        return device if isinstance(device, str) and device else None

    @property
    def selected(self) -> str | None:
        with self._lock:
            return self._selected

    def devices(self) -> list[str]:
        return self._lister()

    def select(self, device: str | None) -> None:
        if device is not None and device not in self.devices():
            raise ValueError(f"no audio device named {device!r}")
        with self._lock:
            self._selected = device
            try:
                self._path.parent.mkdir(parents=True, exist_ok=True)
                self._path.write_text(json.dumps({"device": device}), encoding="utf-8")
            except OSError:
                pass  # still switch for tonight, even if it cannot be remembered
        if self.on_change:
            self.on_change()


def list_loopback_devices() -> list[str]:
    try:
        import pyaudiowpatch as pyaudio
    except Exception:
        return []
    with _PA_LOCK:
        pa = pyaudio.PyAudio()
        try:
            return [d["name"] for d in pa.get_loopback_device_info_generator()]
        finally:
            pa.terminate()


class LoopbackSource:
    """WASAPI loopback of an output device (default output when device_name is None)."""

    def __init__(self, device_name: str | None = None, block: int = 1024):
        import pyaudiowpatch as pyaudio

        with _PA_LOCK:
            self._pa = pyaudio.PyAudio()
        try:
            dev = self._find(pyaudio, device_name)
            self.sample_rate = int(dev["defaultSampleRate"])
            self._channels = int(dev["maxInputChannels"])
            self._block = block
            self._stream = self._pa.open(
                format=pyaudio.paFloat32,
                channels=self._channels,
                rate=self.sample_rate,
                input=True,
                input_device_index=dev["index"],
                frames_per_buffer=block,
            )
        except Exception:
            with _PA_LOCK:
                self._pa.terminate()
            raise

    def _find(self, pyaudio, device_name):
        loopbacks = list(self._pa.get_loopback_device_info_generator())
        if device_name:
            for d in loopbacks:
                if device_name.lower() in d["name"].lower():
                    return d
            raise RuntimeError(f"no loopback device matching {device_name!r}")
        default_out = self._pa.get_device_info_by_index(
            self._pa.get_host_api_info_by_type(pyaudio.paWASAPI)["defaultOutputDevice"]
        )
        for d in loopbacks:
            if default_out["name"] in d["name"]:
                return d
        if loopbacks:
            return loopbacks[0]
        raise RuntimeError("no WASAPI loopback devices found")

    def read_block(self) -> np.ndarray | None:
        try:
            raw = read_available(self._stream, self._block)
        except Exception:
            return None
        data = np.frombuffer(raw, dtype=np.float32)
        if self._channels > 1:
            data = data[: len(data) // self._channels * self._channels].reshape(-1, self._channels).mean(axis=1)
        return data

    def close(self) -> None:
        try:
            self._stream.stop_stream()
            self._stream.close()
        finally:
            with _PA_LOCK:
                self._pa.terminate()


class AudioMonitor:
    """Reads blocks on a background thread; reports None when audio is missing."""

    def __init__(
        self,
        source_factory: Callable[[], AudioSource],
        stale_after: float = 1.0,
        retry_every: float = 2.0,
        clock: Callable[[], float] = time.monotonic,
    ):
        self._factory = source_factory
        self._stale_after = stale_after
        self._retry_every = retry_every
        self._clock = clock
        self._source: AudioSource | None = None
        self._analyzer: Analyzer | None = None
        self._gain = AutoGain()
        self._last_attempt: float | None = None
        self._lock = threading.Lock()
        self._features: AudioFeatures | None = None
        self._features_at: float | None = None
        self._beat_pending = False  # held until read: blocks arrive faster than the engine ticks
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self._switch = False
        self._heard_at = 0.0

    def _drop_source(self) -> None:
        src, self._source, self._analyzer = self._source, None, None
        close = getattr(src, "close", None)
        if close:
            try:
                close()
            except Exception:
                pass

    def switch(self) -> None:
        """Reopen with the factory's current device (safe to call from any thread)."""
        with self._lock:
            self._switch = True
            self._features, self._features_at, self._beat_pending = None, None, False

    def step(self) -> bool:
        """One iteration; returns True if a block was processed."""
        with self._lock:
            switching, self._switch = self._switch, False
        if switching:
            self._drop_source()
            self._last_attempt = None
        if self._source is None:
            now = self._clock()
            if self._last_attempt is not None and now - self._last_attempt < self._retry_every:
                return False
            self._last_attempt = now
            try:
                self._source = self._factory()
                self._analyzer = Analyzer(self._source.sample_rate)
                if switching:
                    self._gain = AutoGain()  # another device: learn its level afresh
                self._heard_at = now
            except Exception:
                self._source = None
                self._analyzer = None
                return False
        try:
            block = self._source.read_block()
        except Exception:
            block = None
        if block is None:
            self._drop_source()
            return False
        if len(block) == 0:  # nothing playing
            if self._clock() - self._heard_at > REOPEN_AFTER_SILENCE:
                self._drop_source()
                self._last_attempt = None
            return False
        self._heard_at = self._clock()
        x = np.nan_to_num(np.asarray(block, dtype=np.float32))
        gain = self._gain.step(float(np.sqrt(np.mean(x * x)) * 1.4142), len(x) / self._source.sample_rate)
        feats = dataclasses.replace(self._analyzer.process(x * gain), gain=gain)
        with self._lock:
            if self._switch:
                return False  # this block came from the device just switched away from
            self._features, self._features_at = feats, self._clock()
            self._beat_pending = self._beat_pending or feats.beat
        return True

    def latest(self, now: float) -> AudioFeatures | None:
        with self._lock:
            if self._features is None or self._features_at is None:
                return None
            if now - self._features_at > self._stale_after:
                self._beat_pending = False
                return None
            beat, self._beat_pending = self._beat_pending, False
            return dataclasses.replace(self._features, beat=beat)

    def _run(self) -> None:
        while not self._stop.is_set():
            if not self.step():
                self._stop.wait(0.05)

    def start(self) -> None:
        if self._thread is None:
            self._stop.clear()
            self._thread = threading.Thread(target=self._run, name="audio", daemon=True)
            self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        if self._thread:
            self._thread.join(timeout=2)
            self._thread = None
        self._drop_source()
