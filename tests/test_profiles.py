import pytest

from dmxlights.profiles import FixtureProfile, builtin_profile, load_profile


def test_gwong_profile():
    p = builtin_profile("gwong_80w")
    assert len(p.channels) == 10
    assert p.offset("macro") == 9
    assert p.offset("pan") == 0
    assert p.kind == "head"


def test_alien_profile():
    p = builtin_profile("alien_laser")
    assert len(p.channels) == 10
    assert p.offset("mode") == 0
    assert p.offset("h_pos") == 5
    assert p.kind == "laser"


def test_generic_profile():
    p = builtin_profile("generic16")
    assert len(p.channels) == 16
    assert p.kind == "generic"


def test_offset_missing_raises():
    with pytest.raises(KeyError):
        builtin_profile("gwong_80w").offset("nope")


def test_load_profile_from_file(tmp_path):
    f = tmp_path / "x.json"
    f.write_text('{"id": "x", "kind": "head", "channels": ["a", "b"]}')
    assert load_profile(f) == FixtureProfile("x", "head", ("a", "b"))


def test_alien_ranges_match_the_manual():
    p = builtin_profile("alien_laser")
    assert {k.split("@")[0] for k in p.ranges} == set(p.channels)  # every channel is described
    assert [p.lookup("mode", v).name for v in (0, 63, 64, 127, 128, 191, 192, 255)] == [
        "off", "off", "manual", "manual", "auto", "auto", "sound", "sound"]
    assert p.lookup("h_pos", 127).name == "position" and p.lookup("h_pos", 128).name == "speed"
    assert p.lookup("pattern", 70).name == "pattern" and p.lookup("pattern", 70, "auto").name == "2"
    assert builtin_profile("generic16").lookup("ch1", 5) is None


@pytest.mark.parametrize("ranges", [
    '{"a": [[0, 100, "x", ""]]}',                          # stops short
    '{"a": [[0, 100, "x", ""], [102, 255, "y", ""]]}',     # gap
    '{"a": [[0, 100, "x", ""], [90, 255, "y", ""]]}',      # overlap
    '{"zzz": [[0, 255, "x", ""]]}',                        # no such channel
])
def test_bad_ranges_are_refused(tmp_path, ranges):
    f = tmp_path / "x.json"
    f.write_text('{"id": "x", "kind": "laser", "channels": ["a"], "ranges": %s}' % ranges)
    with pytest.raises(ValueError):
        load_profile(f)
