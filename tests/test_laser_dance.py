from dmxlights.audio import AudioFeatures
from dmxlights.laser_dance import PATTERNS, LaserDance
from dmxlights.venue import LaserSetup

DT = 1 / 30
SETUP = LaserSetup(pattern=47, size=40, colour=6, rotation=10, h_flip=20, v_flip=30, h_pos=65, v_pos=66, dots_lines=9)
BEAT = AudioFeatures(0.9, 0.5, 0.5, 0.8, True)
QUIET = AudioFeatures(0.3, 0.5, 0.5, 0.5, False)


def play(n_beats=40, mode="auto"):
    dance, out = LaserDance(), []
    for _ in range(n_beats):
        out.append(("beat", dance.step(BEAT, DT, mode, SETUP)))
        out += [("quiet", dance.step(QUIET, DT, mode, SETUP)) for _ in range(14)]
    return out


def on_beats(n, field):
    return [getattr(s, field) for kind, s in play(n) if kind == "beat"]


def test_no_audio_is_the_still_setup_shape():
    assert LaserDance().step(None, DT, "auto", SETUP) == SETUP


def test_aim_and_dots_never_animated():
    for _, s in play():
        assert (s.h_pos, s.v_pos, s.dots_lines) == (65, 66, 9)


def test_values_stay_in_position_ranges():
    for _, s in play(200):
        assert all(0 <= v <= 127 for v in (s.rotation, s.h_flip, s.v_flip, s.colour))
        assert 0 <= s.pattern <= 255


def test_size_jumps_on_beats_and_never_makes_the_pattern_bigger():
    sizes = on_beats(40, "size")  # larger value = smaller pattern on this laser
    assert min(sizes) == 40 and max(sizes) > 40 and max(sizes) <= 63
    assert all(a != b for a, b in zip(sizes, sizes[1:]))


def test_pattern_changes_every_eight_beats_from_the_spread():
    beats = on_beats(24, "pattern")
    assert beats[:7] == [47] * 7
    assert len(set(beats[7:15])) == 1 and beats[7] in PATTERNS
    assert beats[15] != beats[14]


def test_colour_changes_every_four_beats():
    beats = on_beats(12, "colour")
    assert beats[:3] == [6] * 3
    assert len(set(beats[3:7])) == 1 and beats[7] != beats[6]


def test_rotation_and_flips_sweep_smoothly():
    frames = [s for _, s in play()]
    for field in ("rotation", "h_flip", "v_flip"):
        values = [getattr(s, field) for s in frames]
        assert len(set(values)) > 20
        assert max(abs(a - b) for a, b in zip(values, values[1:])) <= 8


def test_calm_only_rotates_slowly():
    frames = [s for _, s in play(mode="calm")]
    assert len({s.rotation for s in frames}) > 5
    for s in frames:
        assert (s.pattern, s.colour, s.size, s.h_flip, s.v_flip) == (47, 6, 40, 20, 30)


def test_reset_returns_to_setup():
    dance = LaserDance()
    for _ in range(20):
        dance.step(BEAT, DT, "auto", SETUP)
    dance.reset()
    assert dance.step(QUIET, 0.0, "auto", SETUP).pattern == 47


def test_sweep_stays_inside_the_span_and_is_off_when_not_asked():
    from dmxlights.laser_dance import SWEEP_SPAN, LaserSweep
    sw = LaserSweep()
    assert sw.step(BEAT, DT, None) == 0 and sw.step(None, DT, "sweep") == 0
    seen = [sw.step(BEAT, DT, kind) for kind in ("sweep", "fan") for _ in range(2000)]
    assert max(map(abs, seen)) <= SWEEP_SPAN and len(set(seen)) > 5
