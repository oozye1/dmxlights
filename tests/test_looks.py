import random

from dmxlights.audio import AudioFeatures
from dmxlights.looks import LookEngine

DT = 1 / 30


def rand_feat(rng):
    return AudioFeatures(rng.random(), rng.random(), rng.random(), rng.random(), rng.random() < 0.2)


def test_intents_always_in_range():
    look, rng = LookEngine(seed=1), random.Random(2)
    for _ in range(2000):
        i = look.step(rand_feat(rng), DT, "auto")["head1"]
        assert all(0.0 <= v <= 1.0 for v in (i.pan, i.tilt, i.dimmer, i.red, i.green, i.blue, i.white, i.strobe))


def test_audio_lost_gives_calm():
    i = LookEngine(seed=1).step(None, DT, "auto")["head1"]
    assert (i.pan, i.tilt, i.dimmer, i.strobe) == (0.5, 0.5, 0.25, 0.0)


def test_calm_mode_ignores_audio():
    i = LookEngine(seed=1).step(AudioFeatures(1, 1, 1, 1, True), DT, "calm")["head1"]
    assert (i.dimmer, i.strobe) == (0.25, 0.0)


def test_movement_speed_limited():
    look = LookEngine(seed=3)
    beat = AudioFeatures(0.9, 0.5, 0.5, 0.8, True)
    quiet = AudioFeatures(0.1, 0.1, 0.1, 0.1, False)
    prev = look.step(quiet, DT, "auto")["head1"]
    for f in [beat] + [quiet] * 100:
        cur = look.step(f, DT, "auto")["head1"]
        assert abs(cur.pan - prev.pan) <= 1.5 / 30 + 1e-9
        assert abs(cur.tilt - prev.tilt) <= 1.5 / 30 + 1e-9
        prev = cur


def test_return_to_calm_is_also_speed_limited():
    look = LookEngine(seed=3)
    beat = AudioFeatures(0.9, 0.5, 0.5, 0.8, True)
    for _ in range(60):
        look.step(beat, DT, "auto")
    prev = look.step(beat, DT, "auto")["head1"]
    for _ in range(100):
        cur = look.step(None, DT, "auto")["head1"]
        assert abs(cur.pan - prev.pan) <= 1.5 / 30 + 1e-9
        prev = cur


def test_heads_get_identical_intents():
    s = LookEngine(seed=1).step(AudioFeatures(0.5, 0.5, 0.5, 0.5, True), DT, "auto")
    assert s["head1"] == s["head2"]
