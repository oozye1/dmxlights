import pytest
from fastapi.testclient import TestClient

from dmxlights.control import ControlState
from dmxlights.engine import Engine
from dmxlights.looks import LookEngine
from dmxlights.patch import default_patch
from dmxlights.sender import FrameBuffer
from dmxlights.stage import OutputStage
from dmxlights.venue import HeadConfig, LaserSetup, MovementWindow, VenueConfig, VenueStore
from dmxlights.web.app import create_app

VENUE = VenueConfig("t", MovementWindow(64, 192, 32, 96), {"head1": HeadConfig(), "head2": HeadConfig()},
                    LaserSetup(pattern=5, size=10, colour=20, h_pos=70, v_pos=80))


def render(builtin=None, laser_on=False, blackout=False):
    return OutputStage(default_patch()).render(VENUE, {}, laser_on, blackout, False, {}, builtin=builtin)


# -- stage ---------------------------------------------------------------------
def test_head_macro_random_and_voice_values():
    for mode, value in (("random", 100), ("voice", 200)):
        f = render({"head": mode})
        assert f[9] == value and f[19] == value


def test_head_macro_never_reset_range_and_zero_by_default():
    assert render()[9] == 0 and render(None)[19] == 0
    for mode in ("random", "voice", "off", "reset"):
        assert render({"head": mode})[9] < 251


def test_head_macro_zero_in_blackout():
    f = render({"head": "random"}, blackout=True)
    assert f[9] == 0 and f[19] == 0


def test_laser_auto_and_sound_modes_only_when_armed():
    assert render({"laser": "auto"}, laser_on=False)[20:30] == bytes(10)
    assert render({"laser": "auto"}, laser_on=True, blackout=True)[20:30] == bytes(10)
    assert render({"laser": "auto"}, laser_on=True)[20] == 160
    assert render({"laser": "sound"}, laser_on=True)[20] == 224


def test_laser_builtin_keeps_position_channels_in_position_range():
    f = render({"laser": "auto", "laser_programme": 2}, laser_on=True)
    assert all(f[20 + i] <= 127 for i in (2, 3, 4, 5, 6))
    assert 128 <= f[21] < 192  # programme 3 of 4


# -- control -------------------------------------------------------------------
def test_builtin_off_at_start_and_never_arms_laser():
    c = ControlState()
    assert c.builtin() == {"head": None, "laser": None, "laser_programme": 0}
    c.set_builtin("laser", "auto")
    assert c.laser_on is False


def test_builtin_validation():
    c = ControlState()
    for args in (("toaster", "auto"), ("head", "auto"), ("laser", "random"), ("laser", "auto", 4)):
        with pytest.raises(ValueError):
            c.set_builtin(*args)


def test_blackout_laser_off_and_page_loss_clear_builtin():
    c = ControlState()
    c.set_builtin("head", "random")
    c.set_builtin("laser", "sound")
    c.engage_blackout()
    assert c.builtin() == {"head": None, "laser": None, "laser_programme": 0}
    c.release_blackout()
    c.set_builtin("laser", "auto")
    c.reset_laser()
    assert c.builtin()["laser"] is None
    c.set_builtin("head", "voice")
    c.touch(0)
    c.check_page(10)
    assert c.builtin()["head"] is None


# -- web -----------------------------------------------------------------------
@pytest.fixture
def web(tmp_path):
    control = ControlState()
    app = create_app(control, VenueStore(tmp_path / "a.json"), default_patch(), tmp_path, dict)
    return control, TestClient(app, base_url="http://127.0.0.1")


def test_web_requires_confirmation(web):
    control, http = web
    assert http.post("/api/builtin", json={"device": "head", "mode": "random"}).status_code == 400
    assert control.builtin()["head"] is None
    assert http.post("/api/builtin", json={"device": "head", "mode": "random", "confirm": True}).status_code == 200
    assert http.get("/api/state").json()["builtin"]["head"] == "random"
    assert http.post("/api/builtin", json={"device": "head", "mode": None}).status_code == 200  # turning off needs no tick
    assert control.builtin()["head"] is None


def test_web_rejects_bad_mode_and_page_has_panel(web):
    _, http = web
    assert http.post("/api/builtin", json={"device": "laser", "mode": "random", "confirm": True}).status_code == 400
    assert 'id="builtin"' in http.get("/").text


# -- engine --------------------------------------------------------------------
def test_engine_drives_the_modes(tmp_path):
    patch, store, control, buf = default_patch(), VenueStore(tmp_path / "a.json"), ControlState(), FrameBuffer()
    store.update(VENUE)

    class Audio:
        def latest(self, now):
            return None

    eng = Engine(patch, store, control, OutputStage(patch), Audio(), LookEngine(seed=1), buf)
    control.set_laser(True)
    control.set_builtin("head", "voice")
    control.set_builtin("laser", "auto")
    eng.tick(0, 1 / 30)
    f = buf.read()[0]
    assert (f[9], f[19], f[20]) == (200, 200, 160)
