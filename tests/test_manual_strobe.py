import dataclasses

import pytest
from fastapi.testclient import TestClient

from dmxlights.audio import AudioFeatures
from dmxlights.control import STROBE_MAX_SECONDS, STROBE_REST_SECONDS, ControlState
from dmxlights.patch import default_patch
from dmxlights.stage import HeadIntent, OutputStage
from dmxlights.venue import VenueStore
from dmxlights.web.app import create_app
from test_engine import DT, make
from test_light_switches import STROBE_AT, VENUE

LOUD = AudioFeatures(0.8, 0.5, 0.5, 0.8, True)
DIMMER = {"head1": 3, "head2": 13, "par2": 50, "par3": 60}


def armed():
    c = ControlState()
    c.set_strobe(True)
    return c


def flash_starts(states):
    return sum(b is True and a is not True for a, b in zip([None, *states], states))


def test_needs_the_master_switch_and_no_blackout():
    c = ControlState()
    assert c.fire_strobe(0.0) is False and c.strobe_flash(0.0) is None
    c.set_strobe(True)
    c.engage_blackout()
    assert c.fire_strobe(0.0) is False


def test_a_held_burst_ends_by_itself_and_must_rest():
    c = armed()
    assert c.fire_strobe(10.0)
    states = [c.strobe_flash(10 + i * DT) for i in range(int(20 / DT))]
    assert flash_starts(states) == 11  # 3 seconds at 3.5 a second, then nothing for ever
    starts = [i * DT for i in range(1, len(states)) if states[i] and not states[i - 1]]
    assert min(b - a for a, b in zip(starts, starts[1:])) >= 0.25  # never faster than 4 a second
    assert states[-1] is None
    assert c.fire_strobe(10 + STROBE_MAX_SECONDS + STROBE_REST_SECONDS - 0.1) is False
    assert c.fire_strobe(10 + STROBE_MAX_SECONDS + STROBE_REST_SECONDS) is True


def test_hammering_the_button_cannot_beat_the_rest():
    c, states = armed(), []
    for i in range(int(60 / DT)):
        t = i * DT
        if i % 6 == 0:
            c.fire_strobe(t)
        if i % 6 == 3:
            c.stop_strobe(t)
        states.append(c.strobe_flash(t))
    assert flash_starts(states) <= 60 / STROBE_REST_SECONDS + 1


@pytest.mark.parametrize("stop", ["set_strobe", "blackout", "release"])
def test_stops_at_once(stop):
    c = armed()
    c.fire_strobe(0.0)
    {"set_strobe": lambda: c.set_strobe(False), "blackout": c.engage_blackout, "release": lambda: c.stop_strobe(0.5)}[stop]()
    assert c.strobe_flash(0.6) is None


def test_losing_the_page_stops_it():
    c = armed()
    c.touch(-4.5)
    c.fire_strobe(0.0)
    c.check_page(1.0)
    assert c.strobe_flash(1.1) is None


def render(flash, **kw):
    lit = {n: HeadIntent(dimmer=0.5, red=1.0) for n in DIMMER}
    return OutputStage(default_patch()).render(VENUE, lit, False, kw.pop("blackout", False), kw.pop("strobe", True), {}, flash=flash, **kw)


def test_all_lights_flash_together_with_the_dimmer():
    on, dark = render(True), render(False)
    assert all(on[i] == 255 and dark[i] == 0 for i in DIMMER.values())
    assert all(on[i] == dark[i] == 0 for i in STROBE_AT.values())  # never the lights' own strobe as well
    assert on[0:2] == render(None)[0:2] and on[9] == 0  # heads keep their aim; no self-drive or reset
    assert on[20:46] == render(None)[20:46]  # laser and old par take no part


def test_switched_off_lights_take_no_part():
    normal = render(None)
    f = render(True, no_strobe=frozenset(["head2"]), off=frozenset(["par3"]))
    assert f[10:20] == normal[10:20] and f[60:67] == bytes(7) and f[3] == 255
    assert render(True, strobe=False) == render(None, strobe=False)
    assert max(render(True, blackout=True)[50:67]) == 0


def test_no_movement_window_keeps_the_heads_dark():
    v = dataclasses.replace(VENUE, window=None)
    f = OutputStage(default_patch()).render(v, {}, False, False, True, {}, flash=True)
    assert f[3] == 0 and f[50] == 255


def test_engine_burst_reaches_the_lights_and_stops(tmp_path):
    eng, control, buf, _ = make(tmp_path, feats=LOUD)
    control.set_strobe(True)
    for i in range(100):
        eng.tick(i * DT, DT)
    control.fire_strobe(100 * DT)
    levels = []
    for i in range(100, 100 + int(6 / DT)):
        eng.tick(i * DT, DT)
        levels.append(tuple(buf.read()[0][i] for i in DIMMER.values()))
    burst = levels[: int(3 / DT)]
    assert (255,) * 4 in burst and (0,) * 4 in burst
    assert (0,) * 4 not in levels[int(3 / DT) + 2:]


def test_web_fire(tmp_path):
    control = ControlState()
    c = TestClient(create_app(control, VenueStore(tmp_path / "v.json"), default_patch(), tmp_path, dict), base_url="http://127.0.0.1")
    fire = lambda on: c.post("/api/strobe/fire", json={"on": on})
    assert fire(True).status_code == 409
    control.set_strobe(True)
    assert fire(True).status_code == 200 and fire(False).status_code == 200
    assert 0 < c.get("/api/state").json()["strobe_wait"] <= STROBE_REST_SECONDS
    assert fire(True).status_code == 409
