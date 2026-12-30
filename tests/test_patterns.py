"""Laser patterns are used only after a person has passed them, and a venue change never moves a live beam."""
import dataclasses

import pytest
from fastapi.testclient import TestClient

from dmxlights.audio import AudioFeatures
from dmxlights.control import ControlState
from dmxlights.engine import Engine
from dmxlights.laser_show import pattern_at
from dmxlights.looks import LookEngine
from dmxlights.patch import default_patch
from dmxlights.patterns import PATTERN_COUNT, PatternMarks, slot_of
from dmxlights.sender import FrameBuffer
from dmxlights.simulator import find_laser
from dmxlights.stage import OutputStage
from dmxlights.venue import LaserSetup, VenueConfig, VenueStore, default_venue, save_venue
from dmxlights.web.app import create_app

DT = 1 / 30
SETUP = LaserSetup(pattern=47, size=20, colour=6, rotation=3, h_flip=4, v_flip=5, h_pos=64, v_pos=50)


class Music:
    n = 0

    def latest(self, now):
        self.n += 1
        return AudioFeatures(0.8 if self.n % 15 < 2 else 0.1, 0.5, 0.5, 0.6, self.n % 15 == 0)


@pytest.fixture
def rig(tmp_path):
    patch, control, buf = default_patch(), ControlState(), FrameBuffer()
    store = VenueStore(tmp_path / "v.json")
    store.update(VenueConfig("t", None, {}, SETUP))
    eng = Engine(patch, store, control, OutputStage(patch), Music(), LookEngine(seed=1), buf)
    eng.patterns = PatternMarks(tmp_path / "p.json")
    laser = find_laser(patch)

    def run(seconds, start=0.0):
        out = []
        for i in range(int(seconds * 30)):
            eng.tick(start + i * DT, DT)
            out.append(laser.values(buf.read()[0]))
        return out
    return eng, control, run


def test_marks_are_saved_and_a_damaged_file_means_none_passed(tmp_path):
    p = tmp_path / "p.json"
    m = PatternMarks(p)
    m.mark(3, True), m.mark(4, False), m.mark(5, True), m.mark(5, None)
    again = PatternMarks(p)
    assert again.ok == {3} and again.bad == {4}
    for text in ("{", "[1]", '{"3": 1, "99": true, "x": true}'):
        p.write_text(text)
        assert PatternMarks(p).ok == frozenset()
    with pytest.raises(ValueError):
        m.mark(PATTERN_COUNT, True)


def test_a_rejected_pattern_stops_even_if_it_cannot_be_saved(tmp_path, monkeypatch):
    m = PatternMarks(tmp_path / "p.json")
    m.mark(3, True)
    monkeypatch.setattr("pathlib.Path.write_text", lambda *a, **k: (_ for _ in ()).throw(OSError("full")))
    with pytest.raises(OSError):
        m.mark(3, False)
    assert m.ok == frozenset()


def test_playlist_uses_only_passed_patterns():
    allowed = frozenset({1, 9, 30})
    seen = [slot_of(pattern_at(n, 47, allowed)) for n in range(9)]
    assert set(seen[:3]) == allowed and seen[:3] == seen[3:6]  # set-up pattern 9 comes first
    assert pattern_at(0, 47, allowed) == 47 and pattern_at(5, 47, frozenset()) == 47


def test_dance_with_nothing_passed_never_moves_the_beams(rig):
    _, control, run = rig
    control.set_laser(True), control.set_dance(True)
    frames = run(60)
    assert {(f["pattern"], f["rotation"], f["h_flip"], f["v_flip"], f["v_pos"]) for f in frames} == {(47, 3, 4, 5, 50)}
    assert min(f["size"] for f in frames) == 20  # it still pulses, never bigger than set up


def test_dance_shows_only_passed_patterns(rig):
    eng, control, run = rig
    for s in (2, 30):
        eng.patterns.mark(s, True)
    control.set_laser(True), control.set_dance(True)
    frames = run(60)[30:]  # the first frames may come before any beat
    assert {slot_of(f["pattern"]) for f in frames} == {2, 30} and len({f["rotation"] for f in frames}) > 50


def test_checking_shows_one_pattern_in_every_turn_without_arming(rig):
    eng, control, run = rig
    assert control.check_pattern(7, 0.0) is False and control.laser_on is False
    control.set_laser(True), control.set_sweep("sweep"), control.set_dance(True)
    assert control.check_pattern(7, 0.0)
    frames = run(17)
    assert {f["pattern"] for f in frames} == {37} and {f["size"] for f in frames} == {20}
    assert {(f["h_pos"], f["v_pos"]) for f in frames} == {(64, 50)}
    for ch in ("rotation", "h_flip", "v_flip"):
        v = [f[ch] for f in frames]
        assert min(v) <= 2 and 125 <= max(v) <= 127


@pytest.mark.parametrize("stop", [
    lambda c: c.set_laser(False), lambda c: c.engage_blackout(), lambda c: c.reset_laser(),
    lambda c: (c.touch(0.0), c.check_page(9.0)), lambda c: c.check_pattern(None, 1.0)])
def test_check_ends_when_the_laser_goes_off(stop):
    c = ControlState()
    c.set_laser(True), c.check_pattern(7, 0.0)
    stop(c)
    assert c.pattern_check(1.0) is None and c.snapshot()["checking"] is None


def test_new_venue_starts_at_the_smallest_pattern():
    assert default_venue().laser.size == 63


def test_api(tmp_path):
    control, store, marks = ControlState(), VenueStore(tmp_path / "v.json"), PatternMarks(tmp_path / "p.json")
    save_venue(tmp_path / "club.json", dataclasses.replace(default_venue(), name="club"))
    c = TestClient(create_app(control, store, default_patch(), tmp_path, dict, patterns=marks), base_url="http://127.0.0.1")
    post = lambda path, **body: c.post("/api/" + path, json=body).status_code  # noqa: E731
    assert post("patterns/check", pattern=3) == 409 and control.laser_on is False
    post("laser", on=True)
    assert post("patterns/check", pattern=51) == 400 and post("patterns/check", pattern=3) == 200
    assert post("patterns/mark", pattern=4, ok=True) == 409  # not the one on the wall
    assert post("patterns/mark", pattern=3, ok=True) == 200 and post("patterns/mark", pattern=4, ok=False) == 200
    s = c.get("/api/state").json()
    assert s["patterns"] == {"count": 51, "ok": [3], "bad": [4]} and s["checking"] == 3
    assert post("venues/load", name="club") == 200
    s = c.get("/api/state").json()
    assert s["laser_on"] is False and s["checking"] is None  # a venue change never moves a live beam
    assert post("patterns/clear") == 200 and marks.ok == marks.bad == frozenset()
