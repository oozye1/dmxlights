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


BEAT = AudioFeatures(0.9, 0.5, 0.5, 0.8, True)
QUIET = AudioFeatures(0.3, 0.3, 0.3, 0.5, False)


def play(seconds=60.0, beat_every=15, seed=1):
    look = LookEngine(seed=seed)
    return [look.step(BEAT if k % beat_every == 0 else QUIET, DT, "auto") for k in range(int(seconds / DT))]


def colours(i):
    return (i.red, i.green, i.blue, i.white)


def lit(i):
    return sum(v > 0.05 for v in colours(i))


def test_both_heads_always_in_range():
    look, rng = LookEngine(seed=4), random.Random(8)
    for _ in range(3000):
        for i in look.step(rand_feat(rng), DT, "auto").values():
            assert all(0.0 <= v <= 1.0 for v in (i.pan, i.tilt, i.dimmer, *colours(i), i.strobe))


def test_show_lights_all_four_colours_at_once_and_also_single_colours():
    counts = {lit(s["head1"]) for s in play()}
    assert {1, 4} <= counts


def test_heads_show_different_colours_at_times():
    frames = play()
    different = sum(colours(s["head1"]) != colours(s["head2"]) for s in frames)
    assert different > len(frames) * 0.2


def test_heads_mirror_and_also_move_together():
    frames = play()[60:]
    apart = sum(abs(s["head1"].pan - s["head2"].pan) > 0.2 for s in frames)
    together = sum(s["head1"].pan == s["head2"].pan for s in frames)
    assert apart > 30 and together > 30


def test_each_head_movement_speed_limited_through_scene_changes():
    frames = play(seconds=90)
    for a, b in zip(frames, frames[1:]):
        for h in ("head1", "head2"):
            assert abs(a[h].pan - b[h].pan) <= 1.5 * DT + 1e-9
            assert abs(a[h].tilt - b[h].tilt) <= 1.5 * DT + 1e-9


def test_strobe_hits_are_short_bursts():
    on = [s["head1"].strobe > 0 for s in play()]
    assert any(on) and sum(on) < len(on) * 0.25


def test_effects_keep_changing_without_beats():
    look = LookEngine(seed=1)
    seen = {lit(look.step(QUIET, DT, "auto")["head1"]) for _ in range(int(90 / DT))}
    assert {1, 4} <= seen


def test_quiet_music_never_strobes():
    look = LookEngine(seed=1)
    soft = AudioFeatures(0.2, 0.2, 0.2, 0.2, True)
    assert all(look.step(soft, DT, "auto")["head1"].strobe == 0 for _ in range(900))


def test_calm_heads_stay_identical_after_a_show():
    look = LookEngine(seed=1)
    for k in range(900):
        look.step(BEAT if k % 15 == 0 else QUIET, DT, "auto")
    for _ in range(200):
        s = look.step(None, DT, "auto")
    assert s["head1"] == s["head2"]
