import dataclasses
import threading
import time

import pytest
from fastapi.testclient import TestClient

from dmxlights.control import ControlState
from dmxlights.patch import default_patch
from dmxlights.venue import (
    HeadConfig,
    LaserSetup,
    MovementWindow,
    VenueConfig,
    VenueStore,
    save_venue,
)
from dmxlights.web.app import DEFAULT_HOST, create_app

CLUB = VenueConfig(
    "club",
    MovementWindow(64, 192, 32, 96),
    {"head1": HeadConfig(), "head2": HeadConfig(invert_pan=True)},
    LaserSetup(pattern=3),
)


@pytest.fixture
def env(tmp_path):
    control = ControlState()
    store = VenueStore(tmp_path / "active.json")
    venues = tmp_path / "venues"
    venues.mkdir()
    status = {"audio": None, "adapter_reconnects": 0, "warning": None}
    app = create_app(control, store, default_patch(), venues, lambda: dict(status))
    return control, store, venues, TestClient(app, base_url="http://127.0.0.1")


def test_index_served(env):
    r = env[3].get("/")
    assert r.status_code == 200 and "Laser" in r.text


def test_state_fresh_is_laser_off(env):
    assert env[3].get("/api/state").json()["laser_on"] is False


def test_state_reflects_server_side_truth_after_reload(env):
    c = env[3]
    c.post("/api/laser", json={"on": True})
    assert c.get("/api/state").json()["laser_on"] is True
    assert c.get("/api/state").json()["laser_on"] is True  # a second page sees the same


def test_laser_refused_in_blackout(env):
    c = env[3]
    c.post("/api/blackout", json={"on": True})
    c.post("/api/laser", json={"on": True})
    s = c.get("/api/state").json()
    assert s["laser_on"] is False and s["blackout"] is True


def test_blackout_release(env):
    c = env[3]
    c.post("/api/blackout", json={"on": True})
    c.post("/api/blackout", json={"on": False})
    assert c.get("/api/state").json()["blackout"] is False


def test_mode_and_strobe(env):
    c = env[3]
    c.post("/api/mode", json={"mode": "calm"})
    c.post("/api/strobe", json={"on": True})
    s = c.get("/api/state").json()
    assert s["mode"] == "calm" and s["strobe_enabled"] is True
    assert c.post("/api/mode", json={"mode": "disco"}).status_code == 400


def test_state_includes_audio_and_adapter_status(env):
    s = env[3].get("/api/state").json()
    assert "audio" in s and "adapter_reconnects" in s and "venue" in s


def test_state_call_marks_page_alive(env):
    control, _, _, c = env
    assert control.snapshot()["page_seen"] is False
    c.get("/api/state")
    assert control.snapshot()["page_seen"] is True


def test_explorer_rejects_laser(env):
    c = env[3]
    r = c.post("/api/explorer", json={"fixture": "laser", "channel": "mode", "value": 200})
    assert r.status_code == 403
    assert env[0].overrides() == {}


def test_explorer_unknown_fixture_and_channel(env):
    c = env[3]
    assert c.post("/api/explorer", json={"fixture": "ghost", "channel": "pan", "value": 1}).status_code == 404
    assert c.post("/api/explorer", json={"fixture": "head1", "channel": "nope", "value": 1}).status_code == 404


def test_explorer_sets_and_clears_override(env):
    control, _, _, c = env
    assert c.post("/api/explorer", json={"fixture": "head1", "channel": "pan", "value": 77}).status_code == 200
    assert control.overrides() == {"head1": {"pan": 77}}
    c.post("/api/explorer/clear")
    assert control.overrides() == {}


WIN = {"pan_min": 70, "pan_max": 180, "tilt_min": 40, "tilt_max": 90}


def test_window_set_whole_and_persisted(env):
    _, store, _, c = env
    r = c.post("/api/venue/window", json=WIN)
    assert r.status_code == 200 and r.json()["window"] == WIN
    assert store.get().window == MovementWindow(70, 180, 40, 90)


@pytest.mark.parametrize("bad", [{"pan_min": 180}, {"pan_max": 256}, {"tilt_min": -1}, {"tilt_min": 90}])
def test_window_invalid_rejected_and_old_kept(env, bad):
    _, store, _, c = env
    store.update(CLUB)
    assert c.post("/api/venue/window", json={**WIN, **bad}).status_code == 400
    assert store.get().window == CLUB.window


def test_window_does_not_arm_laser_or_touch_overrides(env):
    control, _, _, c = env
    control.set_override("head1", "pan", 5)
    c.post("/api/venue/window", json=WIN)
    assert control.laser_on is False and control.overrides() == {"head1": {"pan": 5}}


def test_concurrent_venue_changes_are_not_lost(env, monkeypatch):
    _, store, _, c = env
    real = store.update

    def slow(cfg):
        time.sleep(0.05)
        real(cfg)

    monkeypatch.setattr(store, "update", slow)
    calls = [("/api/venue/window", WIN), ("/api/venue/laser", {"h_pos": 90}),
             ("/api/venue/invert", {"fixture": "head2", "pan": True})]
    threads = [threading.Thread(target=c.post, args=(u,), kwargs={"json": b}) for u, b in calls]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    v = store.get()
    assert v.window == MovementWindow(70, 180, 40, 90) and v.laser.h_pos == 90 and v.heads["head2"].invert_pan


def test_invert_updates_store(env):
    _, store, _, c = env
    assert c.post("/api/venue/invert", json={"fixture": "head2", "pan": True}).status_code == 200
    assert store.get().heads["head2"].invert_pan is True
    assert c.post("/api/venue/invert", json={"fixture": "ghost", "pan": True}).status_code == 404


def test_laser_setup_validated(env):
    _, store, _, c = env
    assert c.post("/api/venue/laser", json={"pattern": 9, "h_pos": 90}).status_code == 200
    assert store.get().laser.pattern == 9 and store.get().laser.h_pos == 90
    assert c.post("/api/venue/laser", json={"h_pos": 200}).status_code == 400
    assert store.get().laser.h_pos == 90


def test_save_list_load_venue(env):
    control, store, venues, c = env
    store.update(CLUB)
    assert c.post("/api/venues/save", json={"name": "club"}).status_code == 200
    assert "club" in c.get("/api/venues").json()["venues"]
    store.update(dataclasses.replace(CLUB, window=None))
    assert c.post("/api/venues/load", json={"name": "club"}).status_code == 200
    assert store.get().window == CLUB.window


def test_load_venue_does_not_arm_laser(env):
    control, _, venues, c = env
    save_venue(venues / "club.json", CLUB)
    c.post("/api/venues/load", json={"name": "club"})
    assert control.laser_on is False


def test_load_venue_leaves_armed_laser_unchanged_and_clears_overrides(env):
    control, _, venues, c = env
    save_venue(venues / "club.json", CLUB)
    control.set_laser(True)
    control.set_override("head1", "pan", 5)
    c.post("/api/venues/load", json={"name": "club"})
    assert control.laser_on is True and control.overrides() == {}


def test_load_missing_and_corrupt_venue(env):
    _, _, venues, c = env
    assert c.post("/api/venues/load", json={"name": "nope"}).status_code == 404
    (venues / "bad.json").write_text("{nope")
    assert c.post("/api/venues/load", json={"name": "bad"}).status_code == 400


def test_bad_venue_names_rejected(env):
    c = env[3]
    for name in ("../x", "a/b", "", "x" * 41, "a.b"):
        assert c.post("/api/venues/load", json={"name": name}).status_code == 400
        assert c.post("/api/venues/save", json={"name": name}).status_code == 400


def test_default_host_is_localhost():
    assert DEFAULT_HOST == "127.0.0.1"


def test_pads_script_served(env):
    r = env[3].get("/pads.js")
    assert r.status_code == 200 and r.headers["content-type"].startswith("text/javascript")
    assert "moveCorner" in r.text


def test_index_has_head_pad(env):
    html = env[3].get("/").text
    for marker in ('id="headPad"', 'id="testLimits"', 'id="done"', 'src="/pads.js"'):
        assert marker in html
    assert "data-edge" not in html


def test_index_has_laser_pad_and_save_message(env):
    html = env[3].get("/").text
    for marker in ('id="laserPad"', 'id="laserSize"', 'id="shapePrev"', 'id="shapeNext"', 'id="saveMsg"'):
        assert marker in html
    assert "laserApply" not in html


def test_dance_switch(env):
    c = env[3]
    assert c.get("/api/state").json()["dance"] is False
    c.post("/api/dance", json={"on": True})
    s = c.get("/api/state").json()
    assert s["dance"] is True and s["laser_on"] is False
    assert 'id="dance"' in c.get("/").text


def test_state_includes_the_playing_track(tmp_path):
    control = ControlState()
    track = {"artist": "A", "title": "T", "analysed": True, "position": 12.0, "confidence": 0.8,
             "bpm": 128.0, "next_event": {"type": "drop", "in": 9.5}}
    app = create_app(control, VenueStore(tmp_path / "a.json"), default_patch(), tmp_path, lambda: {"track": track})
    http = TestClient(app, base_url="http://127.0.0.1")
    assert http.get("/api/state").json()["track"] == track
    assert 'id="track"' in http.get("/").text


def test_laser_monitor_and_simulation_flag(env, tmp_path):
    from dmxlights.simulator import find_laser
    assert env[3].get("/api/laser/monitor").status_code == 404
    assert env[3].get("/api/state").json()["simulated"] is False
    patch = default_patch()
    app = create_app(ControlState(), VenueStore(tmp_path / "b.json"), patch, tmp_path, lambda: {"simulated": True},
                     monitor=lambda: find_laser(patch).decode(bytes(512)))
    c = TestClient(app, base_url="http://127.0.0.1")
    m = c.get("/api/laser/monitor").json()
    assert m["emitting"] is False and len(m["channels"]) == 10
    assert c.get("/api/state").json()["simulated"] is True


def test_levels_feed_does_not_count_as_the_page_being_alive(tmp_path):
    control = ControlState()
    app = create_app(control, VenueStore(tmp_path / "c.json"), default_patch(), tmp_path, dict,
                     levels=lambda: {"audio": [0.1, 0.2, 0.3], "beats": 7})
    c = TestClient(app, base_url="http://127.0.0.1")
    assert c.get("/api/levels").json() == {"audio": [0.1, 0.2, 0.3], "beats": 7}
    assert control.snapshot()["page_seen"] is False


def test_every_element_the_page_script_uses_exists(env):
    import re
    html = env[3].get("/").text
    used = set(re.findall(r'\$\("([A-Za-z]+)"\)', html)) | set(re.findall(r'chip\("([A-Za-z]+)"', html))
    assert len(used) > 40 and not {i for i in used if f'id="{i}"' not in html}
    assert re.search(r"\.pad \{ position:relative", html)  # the aiming pads need their own frame
