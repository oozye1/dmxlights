import pytest
from fastapi.testclient import TestClient

from dmxlights.control import ControlState
from dmxlights.patch import default_patch
from dmxlights.stage import HeadIntent, OutputStage
from dmxlights.venue import HeadConfig, LaserSetup, MovementWindow, VenueConfig, VenueStore
from dmxlights.web.app import create_app

VENUE = VenueConfig("t", MovementWindow(64, 192, 32, 96), {"head1": HeadConfig(), "head2": HeadConfig()}, LaserSetup())
BRIGHT = HeadIntent(pan=1.0, tilt=1.0, dimmer=1.0, red=1.0, white=1.0, strobe=1.0)
SPANS = {"head1": (0, 10), "head2": (10, 20), "laser": (20, 30), "par": (30, 46), "par2": (50, 57), "par3": (60, 67)}


def render(stage, off=(), **kw):
    lit = {n: BRIGHT for n in ("head1", "head2", "par2", "par3")}
    args = {"overrides": {}, "par_sound": True, "builtin": {"head": "random"}, **kw}
    return stage.render(VENUE, lit, True, False, True, off=frozenset(off), **args)


@pytest.mark.parametrize("name", SPANS)
def test_switching_one_light_off_darkens_it_and_nothing_else(name):
    stage = OutputStage(default_patch())
    on, off = render(stage), render(stage, [name])
    lo, hi = SPANS[name]
    assert on[:lo] == off[:lo] and on[hi:] == off[hi:] and on[lo:hi] != off[lo:hi]
    if name.startswith("head"):  # dark, not strobing, no self-drive, and it stays where it was
        assert off[lo:lo + 2] == on[lo:lo + 2] and list(off[lo + 3:hi]) == [0] * 7
    else:
        assert off[lo:hi] == bytes(hi - lo)


def test_sliders_cannot_light_a_switched_off_light():
    ov = {"head1": {"dimmer": 255}, "par": {"ch1": 255}, "par2": {"dimmer": 255}}
    f = render(OutputStage(default_patch()), ["head1", "par", "par2"], overrides=ov)
    assert f[3] == 0 and f[30:46] == bytes(16) and f[50:57] == bytes(7)


def test_control_switches():
    c = ControlState()
    assert c.off == frozenset()
    c.set_override("par2", "dimmer", 200)
    c.set_fixture("par2", False)
    assert c.off == {"par2"} and c.overrides() == {}
    c.engage_blackout()
    c.release_blackout()
    assert c.off == {"par2"}  # blackout does not bring a bad light back
    c.set_fixture("par2", True)
    assert c.off == frozenset()


def test_web_switches(tmp_path):
    control = ControlState()
    c = TestClient(create_app(control, VenueStore(tmp_path / "v.json"), default_patch(), tmp_path, dict), base_url="http://127.0.0.1")
    assert c.post("/api/fixture", json={"fixture": "head1", "on": False}).json()["off"] == ["head1"]
    assert c.get("/api/state").json()["off"] == ["head1"]
    assert c.post("/api/explorer", json={"fixture": "head1", "channel": "dimmer", "value": 9}).status_code == 409
    assert c.post("/api/fixture", json={"fixture": "head1", "on": True}).json()["off"] == []
    assert c.post("/api/fixture", json={"fixture": "laser", "on": True}).status_code == 400
    assert control.laser_on is False
    assert c.post("/api/fixture", json={"fixture": "nope", "on": True}).status_code == 404


STROBE_AT = {"head1": 4, "head2": 14, "par2": 54, "par3": 64}  # frame index of each strobe channel


@pytest.mark.parametrize("name", STROBE_AT)
def test_strobe_off_for_one_light_leaves_the_rest_alone(name):
    stage = OutputStage(default_patch())
    on, off = bytearray(render(stage)), render(stage, no_strobe=frozenset([name]))
    assert all(on[i] > 0 for i in STROBE_AT.values()) and off[STROBE_AT[name]] == 0
    on[STROBE_AT[name]] = 0
    assert bytes(on) == off


def test_a_strobe_slider_obeys_both_switches():
    stage, ov = OutputStage(default_patch()), {n: {"strobe": 200} for n in STROBE_AT}
    dark = stage.render(VENUE, {}, False, False, False, ov)  # master off
    assert [dark[i] for i in STROBE_AT.values()] == [0] * 4
    f = stage.render(VENUE, {}, False, False, True, ov, no_strobe=frozenset(["head2", "par3"]))
    assert [f[i] for i in STROBE_AT.values()] == [200, 0, 200, 0]


def test_web_strobe_switches(tmp_path):
    control = ControlState()
    c = TestClient(create_app(control, VenueStore(tmp_path / "v.json"), default_patch(), tmp_path, dict), base_url="http://127.0.0.1")
    strobe = lambda name, on: c.post("/api/fixture/strobe", json={"fixture": name, "on": on})
    assert strobe("par2", False).json()["no_strobe"] == ["par2"]
    assert control.strobe_enabled is False  # the master is a separate switch
    control.set_strobe(True)
    slider = {"fixture": "par2", "channel": "strobe", "value": 50}
    assert c.post("/api/explorer", json=slider).status_code == 409
    assert strobe("par2", True).json()["no_strobe"] == []
    assert c.post("/api/explorer", json=slider).status_code == 200
    assert strobe("laser", True).status_code == 400 and strobe("par", True).status_code == 400
