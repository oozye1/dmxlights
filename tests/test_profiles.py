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
