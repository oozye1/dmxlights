import dataclasses

import numpy as np
import pytest

from dmxlights.audio import AudioMonitor, AutoGain

SR, BLOCK = 44100, 1024


def track(seconds, level=1.0, bpm=120):
    """Kick drum over a steady tone; `level` is the volume knob."""
    t = np.arange(int(seconds * SR)) / SR
    since = t % (60 / bpm)
    return (level * (0.8 * np.sin(2 * np.pi * 55 * since) * np.exp(-since * 14)
                     + 0.1 * np.sin(2 * np.pi * 900 * t))).astype(np.float32)


class Source:
    sample_rate = SR

    def __init__(self, x):
        self.blocks = [x[i:i + BLOCK] for i in range(0, len(x) - BLOCK, BLOCK)]

    def read_block(self):
        return self.blocks.pop(0) if self.blocks else None


def listen(x):
    src = Source(x)
    mon, out = AudioMonitor(lambda: src, clock=lambda: 0.0), []
    while src.blocks:
        assert mon.step()
        out.append(mon.latest(0.0))
    return out


def loud(feats):
    return float(np.percentile([f.energy for f in feats], 95))


@pytest.mark.parametrize("level", [1.0, 0.05, 0.004])
def test_any_volume_gives_the_same_lights(level):
    ref, got = listen(track(20)), listen(track(20, level))
    assert sum(f.beat for f in got) == pytest.approx(40, abs=2)
    assert loud(got) == pytest.approx(loud(ref), rel=0.02) and 0.5 < loud(got) <= 1.0


def test_breakdown_still_looks_quieter_than_the_drop():
    x = np.concatenate([track(40), track(30, 0.2), track(10)]) * 0.02
    f = listen(x)
    per = SR / BLOCK
    drop, end_of_breakdown = f[int(30 * per):int(39 * per)], f[int(60 * per):int(69 * per)]
    assert loud(end_of_breakdown) < 0.35 * loud(drop)


def test_volume_changes_are_followed():
    per = SR / BLOCK
    up = listen(np.concatenate([track(30, 0.02), track(12, 0.5)]))
    assert up[-1].gain == pytest.approx(up[int(29 * per)].gain / 25, rel=0.1)
    down = listen(np.concatenate([track(30, 0.5), track(70, 0.02)]))
    assert down[-1].gain == pytest.approx(down[int(29 * per)].gain * 25, rel=0.1)


def test_silence_is_not_blown_up():
    f = listen(np.concatenate([track(10, 0.02), np.zeros(20 * SR, np.float32)]))
    assert f[-1].energy == 0.0 and f[-1].gain == pytest.approx(f[int(9.9 * SR / BLOCK)].gain, rel=0.05)


def test_gain_limits():
    g = AutoGain()
    assert g.step(1e-5, 0.02) == 1.0
    assert g.step(4e-4, 0.02) == AutoGain.HIGHEST
    assert AutoGain().step(50.0, 0.02) == AutoGain.LOWEST


def test_another_device_is_learned_afresh():
    srcs = [Source(track(5, 0.01)), Source(track(5, 1.0))]
    mon = AudioMonitor(lambda: srcs[0], clock=lambda: 0.0)
    for _ in range(100):
        mon.step()
    quiet = mon.latest(0.0).gain
    srcs.pop(0)
    mon.switch()
    mon.step()
    assert mon.latest(0.0).gain < quiet / 20


def test_track_matching_sees_the_original_level(tmp_path):
    from dmxlights.audio import AudioFeatures
    from dmxlights.nowplaying import HistoryReader, TrackFollower
    a, b = (TrackFollower(HistoryReader(tmp_path), tmp_path) for _ in range(2))
    f = AudioFeatures(0.02, 0.01, 0.005, 0.02, False)
    a.update(1.0, f)
    b.update(1.0, dataclasses.replace(f, bass=0.6, mid=0.3, high=0.15, energy=0.6, gain=30.0))
    la, lb = ([v for v in vars(x).values() if hasattr(v, "append") and len(v)] for x in (a, b))
    assert la and np.allclose(la[0][-1][1], lb[0][-1][1])
