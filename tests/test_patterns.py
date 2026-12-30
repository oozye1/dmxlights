"""Laser patterns are used only after a person has passed them, and a venue change never moves a live beam."""
import dataclasses

import pytest
from fastapi.testclient import TestClient

from dmxlights.audio import AudioFeatures
from dmxlights.control import ControlState
from dmxlights.engine import Engine
from dmxlights.laser_show import LaserShow, next_pattern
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
    seen = [9]
    for _ in range(8):
        seen.append(next_pattern(seen[-1], allowed))
    assert set(seen[:3]) == allowed and seen[:3] == seen[3:6]
    assert next_pattern(9, frozenset()) == 9 and next_pattern(9, frozenset({9})) == 9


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
    assert s["patterns"] == {"count": 51, "ok": [3], "bad": [4], "moods": {"3": "normal"}} and s["checking"] == 3
    assert post("venues/load", name="club") == 200
    s = c.get("/api/state").json()
    assert s["laser_on"] is False and s["checking"] is None  # a venue change never moves a live beam
    assert post("patterns/clear") == 200 and marks.ok == marks.bad == frozenset()


# -- chilled, normal, big --------------------------------------------------------
def test_moods_are_saved_and_older_files_count_as_normal(tmp_path):
    p = tmp_path / "p.json"
    m = PatternMarks(p)
    m.mark(1, True, "chilled"), m.mark(2, True, "big"), m.mark(3, False)
    assert PatternMarks(p).moods() == {1: "chilled", 2: "big"} and PatternMarks(p).bad == {3}
    p.write_text('{"5": true, "6": false, "7": "huge", "8": ["big"]}')
    old = PatternMarks(p)
    assert old.moods() == {5: "normal"} and old.bad == {6}
    with pytest.raises(ValueError):
        m.mark(1, True, "huge")


def test_a_mood_without_patterns_borrows_from_the_others(tmp_path):
    m = PatternMarks()
    assert m.suited("big") == frozenset()
    m.mark(1, True, "chilled")
    assert m.suited("big") == {1}
    m.mark(2, True, "normal")
    assert m.suited("big") == {2} and m.suited("chilled") == {1}


def test_loudness_picks_the_pattern(rig):
    eng, control, run = rig
    for slot, mood in ((1, "chilled"), (2, "chilled"), (20, "normal"), (21, "normal"), (40, "big"), (41, "big")):
        eng.patterns.mark(slot, True, mood)

    class Loud:
        level = 0.4

        def latest(self, now):
            return AudioFeatures(0.3, 0.3, 0.3, self.level, False)
    eng.audio = ear = Loud()
    control.set_laser(True), control.set_dance(True)
    late = lambda frames: {slot_of(f["pattern"]) for f in frames[-300:]}  # noqa: E731
    assert late(run(40)) <= {20, 21}
    ear.level = 0.8
    assert late(run(20, 40)) <= {40, 41}
    ear.level = 0.1
    assert late(run(20, 60)) <= {1, 2}


def test_drop_and_breakdown_pick_their_own_patterns():
    from dmxlights.music import Music

    show, all_ok = LaserShow(), frozenset({1, 2, 40, 41, 20})
    feats = AudioFeatures(0.5, 0.5, 0.5, 0.5, False)
    step = lambda suited, **kw: slot_of(show.step(feats, DT, "auto", SETUP, dance=True, allowed=all_ok,  # noqa: E731
                                                  suited=frozenset(suited), music=Music(1.0, 1, 0, **kw))[0].pattern)
    step({20})
    assert step({1, 2}, section="breakdown") in (1, 2)
    held = step({1, 2}, section="breakdown")
    assert step({20}, section="build") == held  # no change until the drop
    assert step({40, 41}, section="drop", drop=True) in (40, 41)


def test_rejecting_the_showing_pattern_moves_on_at_once(rig):
    eng, control, run = rig
    eng.patterns.mark(9, True), eng.patterns.mark(30, True, "big")
    control.set_laser(True), control.set_dance(True)
    assert slot_of(run(1)[-1]["pattern"]) == 9
    eng.patterns.mark(9, False)
    assert {slot_of(f["pattern"]) for f in run(1, 1.0)} == {30}


def test_the_dj_can_pick_the_mood_and_it_changes_at_once(rig, tmp_path):
    eng, control, run = rig
    eng.patterns.mark(9, True, "normal"), eng.patterns.mark(1, True, "chilled"), eng.patterns.mark(40, True, "big")
    c = TestClient(create_app(control, VenueStore(tmp_path / "w.json"), default_patch(), tmp_path, dict), base_url="http://127.0.0.1")
    pick = lambda m: c.post("/api/mood", json={"mode": m}).status_code  # noqa: E731
    assert pick("big") == 200 and control.laser_on is False and pick("huge") == 400
    pick(None)
    control.set_laser(True), control.set_dance(True)
    now = lambda start: slot_of(run(0.1, start)[-1]["pattern"])  # noqa: E731
    assert now(0) == 9
    pick("big")
    assert now(1) == 40
    pick("chilled")
    assert now(2) == 1 and {slot_of(f["pattern"]) for f in run(30, 3)} == {1}  # stays until changed
    pick(None)
    assert 1 not in {slot_of(f["pattern"]) for f in run(30, 33)[-60:]}
