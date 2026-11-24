import dataclasses
import sys, os
sys.path.insert(0, os.path.dirname(__file__))

from fastapi.testclient import TestClient

from dmxlights.control import ControlState
from dmxlights.engine import Engine
from dmxlights.looks import LookEngine
from dmxlights.patch import default_patch
from dmxlights.sender import FakeDriver, FrameBuffer, frame_for_wire, run_sender
from dmxlights.stage import OutputStage
from dmxlights.venue import VenueStore
from dmxlights.web.app import create_app
from test_engine import LOUD, WINDOW, make, DT


def test_c1_wire_is_dark_until_engine_acks_reconnect(tmp_path):
    eng, control, buf, _ = make(tmp_path, feats=LOUD)
    control.set_laser(True)
    eng.tick(0, DT)
    assert frame_for_wire(buf, 0.1, 30)[20] == 96
    buf.note_reconnect()
    assert frame_for_wire(buf, 0.1, 30) == bytes(30)  # engine hasn't reset the laser yet
    eng.tick(0.2, DT)
    assert control.laser_on is False
    assert frame_for_wire(buf, 0.25, 30)[20] == 0


def test_i1_tick_crash_writes_dark_frame_and_warns(tmp_path):
    eng, control, buf, _ = make(tmp_path, feats=LOUD)
    control.set_laser(True)
    eng.tick(0, DT)
    eng.look.step = lambda *a, **k: (_ for _ in ()).throw(RuntimeError("boom"))
    eng.tick_safe(1, DT)
    assert buf.read()[0] == bytes(512)
    assert control.laser_on is False
    assert "error" in eng.warning().lower()


def test_i2_page_loss_clears_overrides():
    c = ControlState()
    c.touch(0)
    c.set_override("head1", "dimmer", 255)
    c.check_page(10)
    assert c.overrides() == {}


def test_i2_strobe_explorer_blocked_unless_enabled(tmp_path):
    control = ControlState()
    app = create_app(control, VenueStore(tmp_path / "a.json"), default_patch(), tmp_path, lambda: {}, )
    c = TestClient(app, base_url="http://127.0.0.1")
    r = c.post("/api/explorer", json={"fixture": "head1", "channel": "strobe", "value": 255})
    assert r.status_code == 403 and control.overrides() == {}
    control.set_strobe(True)
    assert c.post("/api/explorer", json={"fixture": "head1", "channel": "strobe", "value": 255}).status_code == 200


def test_i3_foreign_host_header_rejected(tmp_path):
    control = ControlState()
    app = create_app(control, VenueStore(tmp_path / "a.json"), default_patch(), tmp_path, lambda: {})
    c = TestClient(app, base_url="http://127.0.0.1")
    r = c.post("/api/laser", json={"on": True}, headers={"Host": "evil.example:8765"})
    assert r.status_code == 400 and control.laser_on is False


def test_m7_laser_switch_marks_page_alive(tmp_path):
    control = ControlState()
    app = create_app(control, VenueStore(tmp_path / "a.json"), default_patch(), tmp_path, lambda: {})
    TestClient(app, base_url="http://127.0.0.1").post("/api/laser", json={"on": True})
    assert control.snapshot()["page_seen"] is True


def test_i7_dimmer_held_dark_after_start_and_reconnect(tmp_path):
    eng, _, buf, _ = make(tmp_path, feats=LOUD)
    eng.tick(0, DT)
    assert buf.read()[0][3] == 0          # just started: head still travelling
    eng.tick(3, DT)
    assert buf.read()[0][3] > 0
    buf.note_reconnect()
    eng.tick(3.1, DT)
    assert buf.read()[0][3] == 0
    eng.tick(6, DT)
    assert buf.read()[0][3] > 0


def test_i7_dimmer_held_when_window_changes(tmp_path):
    eng, _, buf, _ = make(tmp_path, feats=LOUD)
    eng.tick(0, DT); eng.tick(3, DT)
    assert buf.read()[0][3] > 0
    eng.store.update(dataclasses.replace(WINDOW, window=dataclasses.replace(WINDOW.window, pan_min=10)))
    eng.tick(3.1, DT)
    assert buf.read()[0][3] == 0
