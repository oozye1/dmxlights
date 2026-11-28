"""Audio capture (WASAPI loopback) and analysis into bass / mid / high / beat."""
from __future__ import annotations

import dataclasses
import threading
import time
from dataclasses import dataclass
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


class AudioSource(Protocol):
    sample_rate: int

    def read_block(self) -> np.ndarray | None: ...


def list_loopback_devices() -> list[str]:
    try:
        import pyaudiowpatch as pyaudio
    except Exception:
        return []
    pa = pyaudio.PyAudio()
    try:
        return [d["name"] for d in pa.get_loopback_device_info_generator()]
    finally:
        pa.terminate()


class LoopbackSource:
    """WASAPI loopback of an output device (default output when device_name is None)."""

    def __init__(self, device_name: str | None = None, block: int = 1024):
        import pyaudiowpatch as pyaudio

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
            raw = self._stream.read(self._block, exception_on_overflow=False)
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
        self._last_attempt: float | None = None
        self._lock = threading.Lock()
        self._features: AudioFeatures | None = None
        self._features_at: float | None = None
        self._beat_pending = False  # held until read: blocks arrive faster than the engine ticks
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None

    def _drop_source(self) -> None:
        src, self._source, self._analyzer = self._source, None, None
        close = getattr(src, "close", None)
        if close:
            try:
                close()
            except Exception:
                pass

    def step(self) -> bool:
        """One iteration; returns True if a block was processed."""
        if self._source is None:
            now = self._clock()
            if self._last_attempt is not None and now - self._last_attempt < self._retry_every:
                return False
            self._last_attempt = now
            try:
                self._source = self._factory()
                self._analyzer = Analyzer(self._source.sample_rate)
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
        feats = self._analyzer.process(block)
        with self._lock:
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
