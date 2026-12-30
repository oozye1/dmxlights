import random

import pytest

from dmxlights import stage
from dmxlights.audio import AudioFeatures
from dmxlights.laser_show import PATTERN_COUNT, SWEEP_SPAN, LaserShow, colour_at, next_pattern
from dmxlights.music import BeatClock
from dmxlights.patterns import slot_of
from dmxlights.venue import LaserSetup

DT = 1 / 30
SETUP = LaserSetup(pattern=47, size=40, colour=6, rotation=10, h_flip=20, v_flip=30, h_pos=65, v_pos=66, dots_lines=9)
SILENT = AudioFeatures(0.0, 0.0, 0.0, 0.0, False)


def feats(beat):
    return AudioFeatures(0.8 if beat else 0.3, 0.5, 0.5, 0.6, beat)


def beats_at(bpm, seconds, miss=0.0, extra=0.0, seed=1):
    """One flag per 1/30 s tick: a beat detector that misses hits and adds stray ones."""
    rng, out, n = random.Random(seed), [], 0
    for i in range(int(seconds * 30)):
        hit = (i + 1) * DT >= n * 60 / bpm
        n += hit
        out.append((hit and rng.random() >= miss) or rng.random() < extra * DT)
    return out


def play(beats, show=None, **kw):
    show = show or LaserShow()
    kw = {"mode": "auto", "setup": SETUP, "dance": True, **kw}
    return [show.step(feats(b), DT, **kw) for b in beats]


# -- the beat clock --------------------------------------------------------------
@pytest.mark.parametrize("bpm", [90, 120, 128, 153, 174])
def test_clock_learns_the_tempo_without_help(bpm):
    clock = BeatClock()
    flags = beats_at(bpm, 60)
    at = [clock.step(b, DT) for b in flags]
    assert 60 / clock.period == pytest.approx(bpm, rel=0.02)
    assert at[-1] - at[900] == pytest.approx(bpm / 60 * (len(at) - 901) * DT, abs=0.5)


def test_clock_keeps_count_through_missed_and_stray_beats():
    clock = BeatClock()
    at = [clock.step(b, DT, bpm=128) for b in beats_at(128, 120, miss=0.4, extra=0.3)]
    assert at[-1] - at[300] == pytest.approx(128 / 60 * (len(at) - 301) * DT, abs=1.0)
    assert all(b >= a or int(b) == int(a) for a, b in zip(at, at[1:]))  # the count never goes back


def test_clock_follows_a_pitched_track():
    clock = BeatClock()
    for b in beats_at(128 * 1.06, 60):
        clock.step(b, DT, bpm=128)
    assert 60 / clock.period == pytest.approx(128 * 1.06, rel=0.01)


def test_clock_uses_the_analysed_tempo_when_no_beats_are_heard():
    clock = BeatClock()
    for _ in range(300):
        clock.step(False, DT, bpm=150)
    assert clock.position == pytest.approx(25, abs=0.1)


def test_clock_gets_back_in_step_after_a_jump():
    clock = BeatClock()
    flags = beats_at(120, 20) + [False] * 7 + beats_at(120, 20)
    at = [(clock.step(b, DT, bpm=120), b) for b in flags]
    late = [p for p, b in at[-300:] if b]
    assert all(abs(p - round(p)) < 0.15 for p in late)


# -- pattern and colour order ----------------------------------------------------
@pytest.mark.parametrize("first", [0, 47, 235, 255])
def test_every_pattern_is_shown_before_any_repeats(first):
    slots = [slot_of(first)]
    while len(slots) < PATTERN_COUNT:
        slots.append(next_pattern(slots[-1], frozenset(range(PATTERN_COUNT))))
    assert set(slots) == set(range(PATTERN_COUNT))


def test_colour_always_changes():
    seen = [colour_at(n, 6) for n in range(24)]
    assert all(a != b for a, b in zip(seen, seen[1:])) and len(set(seen)) == 6


# -- the show --------------------------------------------------------------------
def test_same_music_gives_the_same_show():
    beats = beats_at(128, 60, miss=0.2, extra=0.2)
    assert play(beats, sweep="sweep") == play(beats, sweep="sweep")


def test_changes_are_counted_in_beats():
    shapes = [s for s, _ in play(beats_at(120, 40), bpm=120)]  # 80 beats

    def changes(field):
        v = [getattr(s, field) for s in shapes]
        return [i * DT for i in range(1, len(v)) if v[i] != v[i - 1]]
    assert len(changes("pattern")) in (4, 5) and len(changes("colour")) in (9, 10)
    assert all(b - a == pytest.approx(8, abs=0.2) for a, b in zip(changes("pattern"), changes("pattern")[1:]))
    assert 75 <= len(changes("size")) <= 81
    assert {s.size for s in shapes} == {40, 49}  # only ever the set-up size or smaller
    assert all((s.h_pos, s.v_pos, s.dots_lines) == (65, 66, 9) for s in shapes)


def test_glides_are_smooth_and_stay_in_the_position_range():
    shapes = [s for s, _ in play(beats_at(128, 120))]
    for field in ("rotation", "h_flip", "v_flip"):
        v = [getattr(s, field) for s in shapes]
        assert 0 <= min(v) and max(v) <= 127 and len(set(v)) > 60
        assert max(abs(a - b) for a, b in zip(v, v[1:])) <= 3


def test_calm_only_turns_slowly():
    shapes = [s for s, _ in play(beats_at(128, 60), mode="calm")]
    assert len({s.rotation for s in shapes}) > 20
    assert {(s.pattern, s.colour, s.size, s.h_flip, s.v_flip) for s in shapes} == {(47, 6, 40, 20, 30)}


def test_sweep_starts_from_the_aim_and_stays_inside_the_span():
    offsets = [o for _, o in play(beats_at(128, 60), dance=False, sweep="sweep")]
    assert abs(offsets[0]) <= 2 and max(offsets) == SWEEP_SPAN and min(offsets) == -SWEEP_SPAN
    assert max(abs(a - b) for a, b in zip(offsets, offsets[1:])) <= 3
    assert SWEEP_SPAN == stage.SWEEP_SPAN


def test_fan_moves_one_blade_per_beat_and_holds_in_calm():
    offsets = [o for _, o in play(beats_at(120, 20), dance=False, sweep="fan", bpm=120)]
    assert set(offsets) == {-24, -12, 0, 12, 24}
    assert 36 <= sum(a != b for a, b in zip(offsets, offsets[1:])) <= 41
    assert {o for _, o in play(beats_at(120, 10), sweep="fan", mode="calm")} == {0}


def test_nothing_moves_when_switched_off():
    assert set(play(beats_at(120, 5), dance=False)) == {(None, 0)}


def test_no_music_means_a_still_laser():
    show = LaserShow()
    play(beats_at(128, 20), show, sweep="sweep")
    assert show.step(None, DT, "auto", SETUP, dance=True, sweep="sweep") == (None, 0)
    play(beats_at(128, 5), show, sweep="sweep")
    out = [show.step(SILENT, DT, "auto", SETUP, dance=True, sweep="sweep") for _ in range(90)]
    assert out[10] != (None, 0) and out[-1] == (None, 0)  # a short gap is ridden through


def test_switching_off_and_on_starts_from_the_set_up_shape():
    show = LaserShow()
    play(beats_at(128, 40), show)
    play([False], show, dance=False)
    assert play([False], show)[0][0].pattern == 47
