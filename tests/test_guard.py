"""Crash guard, adapter state, light test and the page's colour preview."""
import threading

import pytest
from fastapi.testclient import TestClient

from dmxlights import launcher
from dmxlights.control import TEST_SECONDS, ControlState
from dmxlights.patch import default_patch
from dmxlights.preview import preview
from dmxlights.sender import FakeDriver, FrameBuffer, run_sender
from dmxlights.stage import HeadIntent, OutputStage
from dmxlights.venue import VenueStore, default_venue
from dmxlights.web.app import create_app


def test_restarts_after_crashes_until_closed_on_purpose():
    codes, t = [1, 3, 1, 0], [0.0]
    assert launcher.keep_running(lambda: codes.pop(0), clock=lambda: t[0], sleep=lambda s: None) == 0 and not codes


def test_gives_up_only_when_it_crashes_over_and_over():
    t, runs = [0.0], []

    def crash(gap, stop_after):
        def run():
            t[0] += gap
            runs.append(1)
            return 0 if len(runs) >= stop_after else 7
        return run
    assert launcher.keep_running(crash(1, 999), clock=lambda: t[0], sleep=lambda s: None) == 7
    assert len(runs) == launcher.MAX_CRASHES + 1
    runs.clear()
    assert launcher.keep_running(crash(30, 40), clock=lambda: t[0], sleep=lambda s: None) == 0  # now and then: always restart


class Looks:
    """A stop event that never fires but allows only so many looks."""

    def __init__(self, n):
        self.n = n

    def wait(self, _):
        self.n -= 1
        return self.n < 0


def test_stuck_engine_or_dead_sender_ends_the_process():
    left = []
    launcher.exit_if_stuck(lambda: 5.0, lambda: True, Looks(50), leave=left.append)
    beat = iter(range(100))
    launcher.exit_if_stuck(lambda: next(beat), lambda: False, Looks(50), leave=left.append)
    assert left == [launcher.STUCK_EXIT] * 2


def test_a_healthy_engine_is_left_alone():
    beat, left = iter(range(100)), []
    launcher.exit_if_stuck(lambda: next(beat) // 3, lambda: True, Looks(60), leave=left.append)
    assert left == []


def test_adapter_state_follows_the_lead():
    buf, seen, calls = FrameBuffer(), [], [0]
    good = FakeDriver(fail_on_send={4})
    drivers = [None, good, None, FakeDriver()]

    def factory():
        d = drivers.pop(0)
        if d is None:
            raise OSError("not plugged in")
        return d

    class Stop:
        def is_set(self):
            seen.append(buf.connected)
            calls[0] += 1
            return calls[0] > 10
    run_sender(buf, 10, factory, Stop(), clock=lambda: 0.0, sleep=lambda s: None)
    assert seen[:2] == [False, False] and True in seen[2:5] and False in seen[4:7] and seen[-1] is True
    assert buf.connected is False  # closed down


def test_light_test_blinks_one_light_slowly_then_stops():
    c = ControlState()
    assert c.test_light("par2", 10.0)
    states = [c.test_flash(10 + i / 30) for i in range(120)]
    lit = [s is not None and s[1] for s in states]
    assert sum(b and not a for a, b in zip([False, *lit], lit)) == int(TEST_SECONDS) and states[-1] is None
    c.set_fixture("par2", False)
    assert c.test_light("par2", 20.0) is False
    c.test_light("head1", 30.0)
    c.engage_blackout()
    assert c.test_flash(30.1) is None and c.test_light("head1", 31.0) is False


@pytest.mark.parametrize("name,at", [("head1", 3), ("head2", 13), ("par2", 50), ("par3", 60)])
def test_only_the_tested_light_changes(name, at):
    stage = OutputStage(default_patch())
    base = stage.render(default_venue(), {}, False, False, False, {})
    f = stage.render(default_venue(), {}, False, False, False, {}, test=(name, True))
    assert f[at] == 255 and {i for i in range(512) if f[i] != base[i]} <= set(range(at, at + 7))


def test_web_light_test(tmp_path):
    c = TestClient(create_app(ControlState(), VenueStore(tmp_path / "v.json"), default_patch(), tmp_path, lambda: {"adapter": True}),
                   base_url="http://127.0.0.1")
    test = lambda name: c.post("/api/fixture/test", json={"fixture": name}).status_code
    assert (test("head1"), test("laser"), test("par"), test("nope")) == (200, 400, 400, 404)
    s = c.get("/api/state").json()
    assert s["adapter"] is True and {f["name"]: f["address"] for f in s["fixtures"]}["par3"] == 61


def test_preview_shows_what_is_sent():
    patch = default_patch()
    f = OutputStage(patch).render(default_venue(), {"par2": HeadIntent(dimmer=0.5, red=1.0)}, False, False, False, {}, par_sound=True)
    p = preview(patch, f)
    assert p["par2"] == [128, 0, 0] and p["laser"] == [0, 0, 0] and p["par"] is None and p["head1"] == [0, 0, 0]
    assert preview(patch, OutputStage(patch).render(default_venue(), {}, True, False, False, {}))["laser"][0] == 255
