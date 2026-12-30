"""The pretend laser reads the manual's channel table, not OutputStage: an independent safety check."""
import multiprocessing
import random
import time

import pytest

from dmxlights import sender
from dmxlights.audio import AudioFeatures
from dmxlights.control import SWEEPS, ControlState
from dmxlights.engine import Engine
from dmxlights.looks import LookEngine
from dmxlights.patch import default_patch
from dmxlights.sender import FrameBuffer
from dmxlights.simulator import SimulatedDriver, SimulatedLaser, find_laser
from dmxlights.stage import LASER_BUILTIN_MODE, LASER_ON_MODE, SWEEP_SPAN, OutputStage
from dmxlights.venue import LaserSetup, VenueConfig, VenueStore

DT = 1 / 30
SETUP = LaserSetup(pattern=47, size=20, colour=6, h_pos=64, v_pos=50)


class RandomAudio:
    def __init__(self):
        self.rng = random.Random(3)

    def latest(self, now):
        r = self.rng.random
        return AudioFeatures(r(), r(), r(), r(), r() < 0.3) if r() < 0.95 else None


def rig(tmp_path):
    patch, control, buf = default_patch(), ControlState(), FrameBuffer()
    store = VenueStore(tmp_path / "v.json")
    store.update(VenueConfig("t", None, {}, SETUP))
    eng = Engine(patch, store, control, OutputStage(patch), RandomAudio(), LookEngine(seed=1), buf)
    for slot in range(0, 51, 2):
        eng.patterns.mark(slot, True)
    laser = find_laser(patch)

    def step(i):
        eng.tick(i * DT, DT)
        d = laser.decode(buf.read()[0])
        return d, {c["channel"]: c for c in d["channels"]}
    return control, step


def test_all_zero_frame_is_off():
    d = find_laser(default_patch()).decode(bytes(512))
    assert d["emitting"] is False and d["mode"] == "off" and d["address"] == 21


def test_stage_values_mean_what_we_think():
    laser = find_laser(default_patch())
    for value, want in ((LASER_ON_MODE, "manual"), (LASER_BUILTIN_MODE["auto"], "auto"), (LASER_BUILTIN_MODE["sound"], "sound")):
        frame = bytearray(512)
        frame[20] = value
        assert laser.decode(bytes(frame))["mode"] == want


def test_no_effect_emits_without_arming(tmp_path):
    control, step = rig(tmp_path)
    control.set_dance(True)
    control.set_builtin("laser", "sound")
    for i in range(600):
        control.set_sweep(SWEEPS[i // 300])
        assert step(i)[0]["emitting"] is False


@pytest.mark.parametrize("sweep", [None, *SWEEPS])
@pytest.mark.parametrize("mode", ["auto", "calm"])
def test_armed_laser_stays_in_its_limits(tmp_path, sweep, mode):
    control, step = rig(tmp_path)
    control.set_mode(mode)
    control.set_laser(True)
    control.set_dance(True)
    control.set_sweep(sweep)
    for i in range(3000):
        d, ch = step(i)
        assert d["mode"] == "manual"
        assert abs(ch["h_pos"]["value"] - SETUP.h_pos) <= (SWEEP_SPAN if sweep else 0)
        assert ch["v_pos"]["value"] == SETUP.v_pos  # height never changes
        assert ch["h_pos"]["setting"] == ch["v_pos"]["setting"] == "position"  # never moving by itself
        assert ch["size"]["setting"] == "fixed" and ch["size"]["value"] >= SETUP.size  # never bigger
    control.engage_blackout()
    assert step(3001)[0]["emitting"] is False


def test_driver_logs_only_changes(tmp_path):
    log = tmp_path / "sub" / "sim.csv"
    d = SimulatedDriver(find_laser(default_patch()), log)
    with pytest.raises(OSError):
        d.send(bytes(46))
    d.open()
    on = bytearray(46)
    on[20] = LASER_ON_MODE
    for frame in (bytes(46), bytes(46), bytes(on), bytes(on), bytes(46)):
        d.send(frame)
    d.close()
    rows = log.read_text().splitlines()
    assert [r.split(",")[1] for r in rows] == ["emitting", "0", "1", "0"]


def test_only_a_laser_can_be_simulated():
    with pytest.raises(ValueError):
        SimulatedLaser(default_patch().fixture("head1"))


def test_simulated_sender_never_opens_the_adapter(tmp_path, monkeypatch):
    def boom(*a, **k):
        raise AssertionError("real adapter touched")
    monkeypatch.setattr(sender, "FtdiOpenDmxDriver", boom)
    monkeypatch.setattr(sender, "_load_ftd2xx", boom)
    stop, buf, log = multiprocessing.Event(), FrameBuffer(), tmp_path / "sim.csv"
    import threading
    t = threading.Thread(target=sender.sender_main, args=(buf, 46, stop, str(log)))
    t.start()
    time.sleep(0.3)
    stop.set()
    t.join(3)
    assert not t.is_alive() and log.read_text().count("\n") == 2  # heading + the dark start
