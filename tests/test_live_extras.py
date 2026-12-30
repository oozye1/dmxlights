"""DROP button, head movement, mood colours, crash memory, saved shows and the phone remote."""
import json
import threading
import time
import urllib.request

import pytest
from fastapi.testclient import TestClient

from dmxlights import crash_memory
from dmxlights.audio import AudioFeatures
from dmxlights.bands import BandChoice, BandShow
from dmxlights.control import ControlState
from dmxlights.engine import Engine
from dmxlights.looks import AUTO_MOVES, MAX_SPEED, MOVES, LookEngine, pose
from dmxlights.music import Music
from dmxlights.nowplaying import TrackFollower
from dmxlights.palettes import PALETTES, MoodColours
from dmxlights.patch import default_patch
from dmxlights.phone import PhoneRemote, create_phone_app
from dmxlights.sender import FrameBuffer
from dmxlights.shows import Desk, Place, Shows
from dmxlights.stage import OutputStage
from dmxlights.venue import LaserSetup, MovementWindow, VenueConfig, VenueStore
from dmxlights.web.app import create_app

DT = 1 / 30


class Beats:
    """120 BPM."""

    def __init__(self):
        self.n, self.on = 0, True

    def latest(self, now):
        self.n += 1
        hit = self.n % 15 == 0
        return AudioFeatures(0.8 if self.n % 15 < 2 else 0.1, 0.4, 0.4, 0.5, hit) if self.on else None


class Rig:
    def __init__(self, tmp_path):
        self.patch, self.control, self.buf, self.audio, self.t = default_patch(), ControlState(), FrameBuffer(), Beats(), 0.0
        store = VenueStore(tmp_path / "v.json")
        store.update(VenueConfig("t", MovementWindow(60, 200, 80, 160), {}, LaserSetup(size=20)))
        self.eng = Engine(self.patch, store, self.control, OutputStage(self.patch), self.audio, LookEngine(), self.buf)
        self.eng.bands = BandShow(BandChoice())

    def run(self, seconds):
        out = []
        for _ in range(round(seconds * 30)):
            self.eng.tick(self.t, DT)
            self.t += DT
            out.append(self.buf.read()[0])
        return out

    def laser(self, frame):
        return frame[20:30]


@pytest.fixture
def rig(tmp_path):
    return Rig(tmp_path)


# -- DROP ------------------------------------------------------------------------
def test_drop_button_goes_big_then_hands_back(rig):
    rig.run(6)
    assert rig.eng.section is None
    assert rig.control.hit_drop(rig.t)
    frame = rig.run(2 * DT)[-1]
    assert rig.eng.section == "drop"
    assert min(frame[3], frame[13], frame[50], frame[60]) > 200  # both heads and both pars bright
    assert min(frame[5:9]) == 255  # all four colours
    rig.run(17)  # 32 beats at 120 BPM is 16 s
    assert rig.eng.section is None


def test_drop_never_arms_the_laser_or_strobes(rig):
    rig.run(3)
    rig.control.set_strobe(True)
    rig.control.hit_drop(rig.t)
    for frame in rig.run(5):
        assert not any(rig.laser(frame))
        assert frame[4] == frame[14] == frame[54] == frame[64] == 0
    assert not rig.control.laser_on


def test_drop_cannot_be_hammered_and_respects_blackout_and_calm(rig):
    c = rig.control
    assert c.hit_drop(10.0) and not c.hit_drop(11.9) and c.hit_drop(12.0)
    c.engage_blackout()
    assert not c.take_drop() and not c.hit_drop(20.0)
    c.release_blackout()
    assert not c.take_drop()  # a press from before the blackout must not land after it
    c.set_mode("calm")
    assert not c.hit_drop(30.0)


def test_a_drop_pressed_in_a_breakdown_holds_with_drops_followed(rig):
    rig.control.set_drops(True)
    rig.run(4)
    rig.control.hit_drop(rig.t)
    rig.run(1)
    assert rig.eng.section == "drop"


# -- movement ----------------------------------------------------------------------
def test_every_move_stays_inside_the_window():
    for move in MOVES:
        for i in range(200):
            for pan, tilt in pose(move, i / 100).values():
                assert 0 <= pan <= 1 and 0 <= tilt <= 1


def test_moves_change_on_a_bar_line_and_all_get_a_turn():
    look, seen, before = LookEngine(), [], None
    for i in range(30 * 60 * 2):
        beat = i // 15
        look.step(AudioFeatures(.5, .5, .5, .5, False), DT, "auto", Music(i / 15, beat, int(i % 15 == 0 and i > 0)))
        if look._move_now != before:
            before = look._move_now
            seen.append(before)
            assert beat % 4 == 0
    assert set(seen) == set(AUTO_MOVES)


def test_a_picked_move_stays_and_never_jumps():
    look, last = LookEngine(), None
    for i in range(3000):
        move = list(MOVES)[i // 300 % len(MOVES)]
        out = look.step(AudioFeatures(.5, .5, .5, .5, False), DT, "auto",
                        Music(i / 12, i // 12, int(i % 12 == 0), "drop" if i > 1500 else "groove"), move)
        assert look._move_now == move
        for head, h in out.items():
            if last:
                assert abs(h.pan - last[head].pan) <= MAX_SPEED * DT + 1e-9
                assert abs(h.tilt - last[head].tilt) <= MAX_SPEED * DT + 1e-9
        last = out


# -- colours -----------------------------------------------------------------------
def test_mood_colours_change_only_on_a_bar_line():
    m = MoodColours()
    first = m.step(Music(1, 1, 1), "normal")
    assert m.step(Music(2, 2, 1), "big") == first
    assert tuple(m.step(Music(4, 4, 1), "big").values()) in PALETTES["big"]


def test_mood_colours_reach_the_lights_and_can_be_switched_off(rig):
    rig.run(4)
    own = rig.run(1)[-1][51:54]
    rig.control.set_mood_colours(True)
    assert rig.run(2)[-1][51:54] != own
    rig.control.set_mood_colours(False)
    assert rig.run(2)[-1][51:54] == own


# -- crash memory --------------------------------------------------------------------
def test_a_crash_brings_back_everything_but_the_laser_and_strobe(tmp_path):
    a, stop, path = ControlState(), threading.Event(), tmp_path / "live.json"
    t = threading.Thread(target=crash_memory.keep, args=(a, path, stop, 0.01), daemon=True)
    t.start()
    a.set_mode("calm"); a.set_drops(True); a.set_dance(True); a.set_mood("big"); a.set_move("fan")
    a.set_mood_colours(True); a.set_fixture("head1", False); a.set_light_strobe("par2", False)
    a.set_strobe(True); a.set_laser(True); a.set_builtin("laser", "auto"); a.set_sweep("fan")
    for _ in range(300):
        if path.exists() and json.loads(path.read_text()) == a.live():
            break
        time.sleep(0.01)
    stop.set(); t.join()
    b = ControlState()
    assert crash_memory.restore(b, path)
    s = b.snapshot()
    assert (s["mode"], s["drops"], s["dance"], s["mood"], s["move"], s["mood_colours"]) == ("calm", True, True, "big", "fan", True)
    assert s["off"] == ["head1"] and s["no_strobe"] == ["par2"]
    assert not s["laser_on"] and not s["strobe_enabled"] and s["sweep"] is None and s["builtin"]["laser"] is None


def test_a_blackout_survives_a_crash_and_damage_is_ignored(tmp_path):
    a, path = ControlState(), tmp_path / "live.json"
    a.engage_blackout()
    path.write_text(json.dumps({**a.live(), "laser_on": True, "strobe": True, "mood": "nonsense", "move": 7}))
    b = ControlState()
    assert crash_memory.restore(b, path)
    assert b.blackout and not b.laser_on and not b.strobe_enabled and b.mood is None and b.move is None
    path.write_text("{broken")
    assert not crash_memory.restore(ControlState(), path)
    assert not crash_memory.restore(ControlState(), tmp_path / "missing")


# -- saved shows ---------------------------------------------------------------------
def at(seconds, key="k"):
    return Place(key, "Song", seconds)


def recorded(tmp_path):
    c, here = ControlState(), [at(10)]
    desk = Desk(c, Shows(tmp_path / "s.json"), lambda: here[0])
    desk.shows.recording = True
    desk.press("move", "fan")
    here[0] = at(20); desk.press("mood", "big")
    here[0] = at(30); desk.press("drop")
    here[0] = at(40); desk.press("move", None)
    return Shows(tmp_path / "s.json")


def test_a_recorded_show_plays_back_from_the_file_and_hands_back(tmp_path):
    shows, c = recorded(tmp_path), ControlState()
    c.set_move("nod")
    log, t = {}, 0.0
    while t < 45:
        shows.step(at(t), c, t)
        log[round(t)] = (c.move, c.mood, c.take_drop() or log.get(round(t), (0, 0, False))[2])
        t += 0.1
    assert log[5] == ("nod", None, False) and log[12][0] == "fan" and log[22][1] == "big" and log[42][0] is None
    assert [s for s, v in log.items() if v[2]] == [30]
    shows.step(None, c, t)
    assert c.move == "nod" and c.mood is None


def test_jumping_in_the_track_sets_the_look_but_fires_no_old_drop(tmp_path):
    shows, c = recorded(tmp_path), ControlState()
    shows.step(at(1), c, 0)
    shows.step(at(35), c, 1)
    assert c.move == "fan" and c.mood == "big" and not c.take_drop()
    shows.step(at(1.0), c, 2)
    assert c.move is None and c.mood is None


def test_what_the_dj_does_by_hand_stays_after_the_track(tmp_path):
    shows, c = recorded(tmp_path), ControlState()
    desk = Desk(c, shows, lambda: at(12))
    shows.step(at(12), c, 0)
    desk.press("move", "still")
    shows.step(at(12.1), c, 0.1)
    assert c.move == "still" and len(shows.cues("k")) == 4
    shows.step(at(1, "other"), c, 1)
    assert c.move == "still"


def test_a_show_file_can_never_arm_the_laser(tmp_path):
    bad = [{"at": 1, "action": a, "value": True} for a in ("laser", "laser_on", "strobe", "fire_strobe", "blackout", "__class__")]
    bad += [{"at": -1, "action": "drop"}, {"at": "x", "action": "drop"}, 5, {"at": 2, "action": "move", "value": "wild"}]
    (tmp_path / "s.json").write_text(json.dumps({"tracks": {"k": {"title": "Song", "cues": bad}}}))
    assert Shows(tmp_path / "s.json").cues("k") == []


class Deck:
    connected = True

    class state:
        @staticmethod
        def playing(now):
            from dmxlights.os2l import Playing
            return Playing(1, "F:\\m\\one.mp3", 0.5, now, 128.0)


def test_the_place_needs_the_link_and_a_scan(tmp_path, monkeypatch):
    from dmxlights import analysis
    scan = {"bpm": 128.0, "duration": 200.0, "energy": [0.5] * 200}
    monkeypatch.setattr(analysis, "load_by_key", lambda folder, key: scan)
    f = TrackFollower(None, tmp_path, link=Deck())
    f.update(5.0, None)
    assert f.place().at == pytest.approx(100.0) and f.place().title == "one"
    monkeypatch.setattr(analysis, "load_by_key", lambda folder, key: None)
    g = TrackFollower(None, tmp_path, link=Deck())
    g.update(5.0, None)
    assert g.place() is None
    assert TrackFollower(None, tmp_path).place() is None


def test_page_can_record_edit_and_delete(tmp_path):
    here = [None]
    desk = Desk(ControlState(), Shows(), lambda: here[0])
    c = TestClient(create_app(desk.control, VenueStore(tmp_path / "v.json"), default_patch(), tmp_path, dict, desk=desk),
                   base_url="http://127.0.0.1")
    assert c.post("/api/shows/record", json={"on": True}).status_code == 409
    here[0] = at(10)
    assert c.post("/api/shows/record", json={"on": True}).status_code == 200
    assert c.post("/api/move", json={"mode": "fan"}).status_code == 200
    assert c.post("/api/move", json={"mode": "wild"}).status_code == 400
    assert c.post("/api/drop", json={}).status_code == 200 and c.post("/api/drop", json={}).status_code == 409
    assert [x["action"] for x in c.get("/api/state").json()["shows"]["cues"]] == ["move", "drop"]
    assert c.post("/api/shows/cue", json={"title": "Song", "index": 0, "at": 50}).json()["cues"][1]["at"] == 50
    assert c.post("/api/shows/cue", json={"title": "Other", "index": 0}).status_code == 409
    assert c.post("/api/shows/cue", json={"title": "Song", "index": 9}).status_code == 400
    assert c.post("/api/shows/clear", json={"name": "Song"}).json()["cues"] == []


# -- phone ---------------------------------------------------------------------------
@pytest.fixture
def phone():
    control, now = ControlState(), [0.0]
    app = create_phone_app(Desk(control), BandChoice(), "123456", ["10.0.0.5"], clock=lambda: now[0])
    return TestClient(app, base_url="http://10.0.0.5"), control, now


def test_phone_needs_the_pin(phone):
    c, control, now = phone
    for path, body in (("/press", {"action": "drop"}), ("/blackout", {"on": True}), ("/laser/off", {}), ("/drops", {"on": True}),
                       ("/colour", {"band": "bass", "colour": "#ff0000"})):
        assert c.post(path, json=body).status_code == 401
    assert c.get("/state").status_code == 401 and not control.blackout
    for _ in range(5):
        assert c.post("/login", json={"pin": "000000"}).status_code == 403
    assert c.post("/login", json={"pin": "123456"}).status_code == 429  # no guessing
    now[0] = 61.0
    assert c.post("/login", json={"pin": "123456"}).status_code == 200
    assert c.get("/state").status_code == 200
    assert c.get("/state", headers={"host": "evil.example"}).status_code == 400


def test_phone_controls_the_show_but_never_arms_the_laser(phone):
    c, control, _ = phone
    c.post("/login", json={"pin": "123456"})
    assert c.post("/press", json={"action": "move", "value": "fan"}).status_code == 200 and control.move == "fan"
    assert c.post("/press", json={"action": "mood_colours", "value": True}).status_code == 200 and control.mood_colours
    for action in ("laser", "laser_on", "strobe", "fire", "sweep", "builtin", "dance"):
        assert c.post("/press", json={"action": action, "value": True}).status_code == 400
    for path in ("/api/laser", "/api/strobe", "/api/strobe/fire", "/api/builtin", "/api/state", "/laser/on", "/laser", "/docs"):
        assert c.post(path, json={"on": True}).status_code in (404, 405)
    assert not control.laser_on and not control.strobe_enabled
    control.set_laser(True)
    assert c.post("/laser/off", json={}).status_code == 200 and not control.laser_on
    c.post("/blackout", json={"on": True})
    assert control.blackout


def test_a_phone_does_not_keep_the_laser_armed(phone):
    c, control, _ = phone
    c.post("/login", json={"pin": "123456"})
    control.touch(0.0)
    control.set_laser(True)
    c.get("/state")
    control.check_page(6.0)
    assert not control.laser_on


def test_phone_server_starts_and_stops_with_a_new_pin():
    remote = PhoneRemote(Desk(ControlState()), BandChoice(), port=18766, find=lambda: ["127.0.0.1"])
    assert remote.state() == {"on": False, "pin": "", "links": []} and remote.qr() is None
    remote.start()
    try:
        link = remote.state()["links"][0]
        for _ in range(100):
            try:
                assert b"DJ Lights" in urllib.request.urlopen(link, timeout=2).read()
                break
            except OSError:
                time.sleep(0.05)
        else:
            pytest.fail("never answered")
        assert "<svg" in remote.qr() and remote.qr(5) is None
    finally:
        remote.stop()
    with pytest.raises(OSError):
        urllib.request.urlopen(link, timeout=1)


def test_phone_without_a_network_says_so():
    with pytest.raises(OSError, match="network"):
        PhoneRemote(Desk(ControlState()), BandChoice(), find=list).start()
