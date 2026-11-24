import dataclasses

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


def _edge(c, control, edge, fixture, channel, value):
    control.set_override(fixture, channel, value)
    return c.post("/api/venue/window", json={"edge": edge, "fixture": fixture})


def test_window_needs_all_four_edges_then_is_recorded(env):
    control, store, _, c = env
    _edge(c, control, "left", "head1", "pan", 180)
    _edge(c, control, "right", "head1", "pan", 70)       # order doesn't matter
    _edge(c, control, "bottom", "head1", "tilt", 40)
    assert store.get().window is None                      # not all four yet
    r = _edge(c, control, "top", "head1", "tilt", 90)
    assert r.status_code == 200
    assert store.get().window == MovementWindow(70, 180, 40, 90)


def test_zero_range_window_rejected(env):
    control, store, _, c = env
    for edge, ch, v in (("left", "pan", 100), ("right", "pan", 100), ("bottom", "tilt", 10), ("top", "tilt", 90)):
        r = _edge(c, control, edge, "head1", ch, v)
    assert r.status_code == 400 and store.get().window is None


def test_window_edge_without_slider_move_is_400(env):
    assert env[3].post("/api/venue/window", json={"edge": "left", "fixture": "head1"}).status_code == 400


def test_window_edge_on_laser_rejected(env):
    assert env[3].post("/api/venue/window", json={"edge": "left", "fixture": "laser"}).status_code == 400


def test_centre_shifts_existing_window(env):
    control, store, _, c = env
    store.update(CLUB)
    control.set_override("head1", "pan", 100)
    control.set_override("head1", "tilt", 100)
    r = c.post("/api/venue/window", json={"edge": "centre", "fixture": "head1"})
    assert r.status_code == 200
    w = store.get().window
    assert (w.pan_max - w.pan_min, w.tilt_max - w.tilt_min) == (128, 64)
    assert abs((w.pan_min + w.pan_max) / 2 - 100) <= 1


def test_centre_without_window_is_400(env):
    control, _, _, c = env
    control.set_override("head1", "pan", 100)
    control.set_override("head1", "tilt", 100)
    assert c.post("/api/venue/window", json={"edge": "centre", "fixture": "head1"}).status_code == 400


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
