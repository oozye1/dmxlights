import numpy as np

from dmxlights.audio import Analyzer, AudioMonitor

SR = 44100


def sine(freq, n=1024, amp=0.5):
    t = np.arange(n) / SR
    return (amp * np.sin(2 * np.pi * freq * t)).astype(np.float32)


def kick_train(bpm, seconds):
    n = int(SR * seconds)
    out = np.zeros(n, dtype=np.float32)
    period = int(SR * 60 / bpm)
    k = np.arange(int(SR * 0.12))
    kick = (0.9 * np.sin(2 * np.pi * 60 * k / SR) * np.exp(-k / (SR * 0.04))).astype(np.float32)
    for start in range(0, n - len(kick), period):
        out[start : start + len(kick)] += kick
    return out


def count_beats(analyzer, signal, block=1024):
    return sum(analyzer.process(signal[i : i + block]).beat for i in range(0, len(signal) - block, block))


class FakeSource:
    sample_rate = SR

    def __init__(self, blocks):
        self.blocks = list(blocks)

    def read_block(self):
        return self.blocks.pop(0) if self.blocks else None


class Clock:
    def __init__(self):
        self.t = 0.0

    def __call__(self):
        return self.t


def test_bass_tone_is_bass_dominant():
    f = Analyzer(SR).process(sine(60))
    assert f.bass > f.mid and f.bass > f.high


def test_high_tone_is_high_dominant():
    f = Analyzer(SR).process(sine(5000))
    assert f.high > f.bass


def test_silence_is_quiet_and_beatless():
    f = Analyzer(SR).process(np.zeros(1024))
    assert f.energy < 0.01 and not f.beat


def test_kicks_at_120bpm_produce_beats():
    assert 12 <= count_beats(Analyzer(SR), kick_train(120, 8)) <= 18


def test_garbage_input_is_safe():
    f = Analyzer(SR).process(np.full(1024, np.nan))
    assert 0 <= f.bass <= 1 and not f.beat


def test_latest_none_when_source_returns_none():
    clock = Clock()
    m = AudioMonitor(lambda: FakeSource([None] * 5), clock=clock)
    for _ in range(5):
        m.step()
    assert m.latest(now=10) is None


def test_latest_features_when_fresh_then_stale():
    clock = Clock()
    m = AudioMonitor(lambda: FakeSource([sine(60)] * 3), clock=clock, stale_after=1.0)
    assert m.step() is True
    assert m.latest(now=0.5) is not None
    assert m.latest(now=5.0) is None


def test_monitor_recovers_when_source_returns():
    clock = Clock()
    calls = []

    def factory():
        calls.append(1)
        if len(calls) == 1:
            raise RuntimeError("device gone")
        return FakeSource([sine(60)] * 3)

    m = AudioMonitor(factory, retry_every=2.0, clock=clock)
    assert m.step() is False
    clock.t = 1.0
    assert m.step() is False and len(calls) == 1  # still backing off
    clock.t = 2.5
    assert m.step() is True
    assert m.latest(now=2.6) is not None


def test_monitor_survives_factory_exception():
    clock = Clock()

    def factory():
        raise RuntimeError("no device")

    m = AudioMonitor(factory, clock=clock)
    m.step()
    clock.t = 3
    m.step()
    assert m.latest(now=3) is None


def test_beat_is_reported_exactly_once_even_if_later_blocks_arrive_first():
    import numpy as np

    from dmxlights.audio import AudioFeatures, AudioMonitor

    class Source:
        sample_rate = 48000

        def read_block(self):
            return np.zeros(1024, dtype=np.float32)

    class Scripted:
        beats = [True, False]

        def process(self, block):
            return AudioFeatures(0.1, 0.1, 0.1, 0.1, self.beats.pop(0))

    mon = AudioMonitor(Source, clock=lambda: 0.0)
    mon.step()
    mon._analyzer = Scripted()
    mon.step()  # beat
    mon.step()  # arrives before the engine reads
    assert mon.latest(0.0).beat is True
    assert mon.latest(0.0).beat is False
