import random

from dmxlights.audio import AudioFeatures
from dmxlights.control import ControlState
from dmxlights.engine import Engine
from dmxlights.looks import LookEngine
from dmxlights.patch import default_patch
from dmxlights.sender import FrameBuffer
from dmxlights.stage import OutputStage
from dmxlights.venue import HeadConfig, LaserSetup, MovementWindow, VenueConfig, VenueStore

DT = 1 / 30
WINDOW = VenueConfig("t", MovementWindow(64, 192, 32, 96), {"head1": HeadConfig(), "head2": HeadConfig()}, LaserSetup())


class FakeAudio:
    def __init__(self, feats=None):
        self.feats = feats

    def latest(self, now):
        return self.feats


def make(tmp_path, window=True, feats=None):
    patch = default_patch()
    store = VenueStore(tmp_path / "active.json")
    if window:
        store.update(WINDOW)
    control, buf, audio = ControlState(), FrameBuffer(), FakeAudio(feats)
    eng = Engine(patch, store, control, OutputStage(patch), audio, LookEngine(seed=1), buf)
    return eng, control, buf, audio


LOUD = AudioFeatures(0.8, 0.5, 0.5, 0.8, True)


def test_engine_no_window_dark_heads(tmp_path):
    eng, _, buf, _ = make(tmp_path, window=False, feats=LOUD)
    eng.tick(0, DT)
    assert buf.read()[0][3] == 0 and buf.read()[0][13] == 0


def test_engine_lights_heads_with_window_and_audio(tmp_path):
    eng, _, buf, _ = make(tmp_path, feats=LOUD)
    eng.tick(0, DT)
    eng.tick(3, DT)
    assert buf.read()[0][3] > 0


def test_engine_blackout_zero_light_and_laser(tmp_path):
    eng, control, buf, _ = make(tmp_path, feats=LOUD)
    control.set_laser(True)
    control.engage_blackout()
    eng.tick(0, DT)
    f = buf.read()[0]
    assert f[20] == 0 and f[3] == 0


def test_engine_resets_laser_on_adapter_reconnect(tmp_path):
    eng, control, buf, _ = make(tmp_path)
    control.set_laser(True)
    buf.note_reconnect()
    eng.tick(0, DT)
    assert control.laser_on is False
    assert buf.read()[0][20] == 0


def test_engine_survives_audio_loss(tmp_path):
    eng, _, buf, audio = make(tmp_path, feats=LOUD)
    eng.tick(0, DT)
    audio.feats = None
    eng.tick(3, DT)
    assert buf.read()[0][3] > 0  # calm dimmer 0.25 inside a valid window


def test_engine_switches_laser_off_when_page_lost(tmp_path):
    eng, control, buf, _ = make(tmp_path)
    control.touch(0)
    control.set_laser(True)
    eng.tick(0, DT)
    assert buf.read()[0][20] == 96
    eng.tick(6, DT)
    assert control.laser_on is False and buf.read()[0][20] == 0


def test_engine_audio_never_touches_laser(tmp_path):
    eng, control, buf, audio = make(tmp_path)
    rng = random.Random(5)
    for k in range(300):
        audio.feats = AudioFeatures(rng.random(), rng.random(), rng.random(), rng.random(), rng.random() < 0.3)
        eng.tick(k * DT, DT)
        assert buf.read()[0][20:30] == bytes(10)


def test_engine_dance_moves_the_shape_but_not_the_aim(tmp_path):
    eng, control, buf, _ = make(tmp_path, feats=LOUD)
    eng.patterns.mark(0, True)
    control.set_laser(True)
    control.set_dance(True)
    seen = set()
    for k in range(120):
        eng.tick(k * DT, DT)
        f = buf.read()[0]
        seen.add(f[22])
        assert (f[20], f[25], f[26]) == (96, 64, 64)
    assert len(seen) > 10


def test_engine_dance_off_returns_to_the_still_shape(tmp_path):
    eng, control, buf, _ = make(tmp_path, feats=LOUD)
    control.set_laser(True)
    eng.tick(0, DT)
    still = buf.read()[0][20:30]
    control.set_dance(True)
    for k in range(1, 60):
        eng.tick(k * DT, DT)
    control.set_dance(False)
    eng.tick(3, DT)
    assert buf.read()[0][20:30] == still


def test_engine_dance_never_arms_the_laser(tmp_path):
    eng, control, buf, _ = make(tmp_path, feats=LOUD)
    control.set_dance(True)
    for k in range(60):
        eng.tick(k * DT, DT)
        assert buf.read()[0][20:30] == bytes(10)


def test_engine_runs_par_sound_mode_in_auto_only(tmp_path):
    eng, control, buf, _ = make(tmp_path, feats=LOUD)
    eng.tick(0, DT)
    assert buf.read()[0][35] == 255
    control.set_mode("calm")
    eng.tick(DT, DT)
    assert buf.read()[0][35] == 0


def test_engine_feeds_the_follower_and_survives_its_faults(tmp_path):
    eng, control, buf, _ = make(tmp_path, feats=LOUD)
    seen = []

    class Follower:
        def update(self, now, feats):
            seen.append(feats)
            if len(seen) == 2:
                raise RuntimeError("boom")

    eng.follower = Follower()
    eng.tick(0, DT)  # start-up hold: heads stay dark for a moment
    seen.clear()
    for k in range(5):
        eng.tick(k * DT + 3, DT)
        assert buf.read()[0][3] > 0  # lights unaffected
    assert len(seen) == 5 and eng.warning() is None


def test_engine_counts_beats_for_the_page(tmp_path):
    eng, _, _, audio = make(tmp_path, feats=LOUD)
    eng.tick(0, DT)
    eng.tick(DT, DT)
    audio.feats = None
    eng.tick(2 * DT, DT)
    assert eng.beats == 2
