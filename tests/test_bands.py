"""Each light follows the bands picked for it."""
import random

import pytest
from fastapi.testclient import TestClient

from dmxlights.audio import AudioFeatures
from dmxlights.bands import BANDS, DEFAULTS, GLOW, BandChoice, BandLevels, BandShow, Punch
from dmxlights.control import ControlState
from dmxlights.engine import Engine
from dmxlights.looks import LookEngine
from dmxlights.patch import default_patch
from dmxlights.sender import FrameBuffer
from dmxlights.stage import OutputStage
from dmxlights.venue import LaserSetup, MovementWindow, VenueConfig, VenueStore
from dmxlights.web.app import create_app

DT = 1 / 30
DIMMER = {"head1": 3, "head2": 13, "par2": 50, "par3": 60}


class Hits:
    """A steady bed with one band hit once a second."""

    def __init__(self, band, scale=1.0):
        self.band, self.scale, self.i = band, scale, 0

    def latest(self, now):
        self.i += 1
        v = {b: 0.1 * self.scale for b in BANDS}
        if self.i % 30 < 3:
            v[self.band] = 0.5 * self.scale
        return AudioFeatures(v["bass"], v["mid"], v["high"], 0.02, False)


def rig(tmp_path, audio):
    patch, control, buf = default_patch(), ControlState(), FrameBuffer()
    store = VenueStore(tmp_path / "v.json")
    store.update(VenueConfig("t", MovementWindow(0, 255, 0, 255), {}, LaserSetup(pattern=47, size=20)))
    eng = Engine(patch, store, control, OutputStage(patch), audio, LookEngine(seed=1), buf)

    def run(seconds, start=0.0):
        out = []
        for i in range(int(seconds * 30)):
            eng.tick(start + i * DT, DT)
            out.append(buf.read()[0])
        return out
    return eng, control, run


@pytest.mark.parametrize("band", BANDS)
@pytest.mark.parametrize("scale", [1.0, 0.1])
def test_only_the_lights_on_that_band_move(tmp_path, band, scale):
    eng, _, run = rig(tmp_path, Hits(band, scale))
    follows = {"head1": ["bass"], "head2": ["mid"], "par2": ["high"], "par3": ["bass", "mid", "high"]}
    for light, bands in follows.items():
        eng.bands.choice.set(light, bands)
    frames = run(12)[180:]
    for light, bands in follows.items():
        v = [f[DIMMER[light]] for f in frames]
        assert min(v) >= int(GLOW * 255)  # never looks dead
        assert (max(v) > 230) == (band in bands), light
        assert (max(v) - min(v) > 100) == (band in bands), light


def test_no_band_is_a_steady_glow(tmp_path):
    eng, _, run = rig(tmp_path, Hits("bass"))
    eng.bands.choice.set("par2", [])
    assert len({f[50] for f in run(8)[90:]}) == 1


def test_laser_pulses_on_its_band_and_is_never_bigger_than_set_up(tmp_path):
    eng, control, run = rig(tmp_path, Hits("mid"))
    control.set_laser(True), control.set_dance(True)
    assert {f[27] for f in run(6)[90:]} == {37}  # follows the bass by default: nothing there, so it stays small
    eng.bands.choice.set("laser", ["mid"])
    sizes = [f[27] for f in run(6, 6.0)[30:]]
    assert min(sizes) == 20 and max(sizes) > 30


def test_no_mix_of_sound_flashes_a_light_faster_than_four_a_second():
    for seed, rate in ((1, 0.5), (2, 0.25), (3, 1.0)):
        rng, show = random.Random(seed), BandShow(BandChoice())
        show.choice.set("par2", BANDS)
        level = [show.step(AudioFeatures(*[rng.choice((0.02, 0.9)) if rng.random() < rate else 0.02 for _ in range(3)], 0.5, False), DT)["par2"]
                 for _ in range(3000)]
        ups = [i for i in range(1, len(level)) if level[i] - level[i - 1] > 0.1]
        assert ups and all(sum(a <= u < a + 30 for u in ups) <= 4 for a in range(len(level)))


def test_a_steady_note_does_not_flicker():
    levels, rng = BandLevels(), random.Random(1)
    out = [levels.step(AudioFeatures(0.5 + rng.uniform(-0.01, 0.01), 0, 0, 0.5, False), DT)["bass"] for _ in range(900)]
    assert max(out[300:]) - min(out[300:]) < 0.15 and Punch().step(0.0, DT) == 0.0


def test_choice_is_remembered_and_a_bad_file_gives_the_defaults(tmp_path):
    p = tmp_path / "b.json"
    c = BandChoice(p)
    c.set("head1", ["high", "bass"]), c.set("par2", [])
    again = BandChoice(p).get()
    assert again["head1"] == ("bass", "high") and again["par2"] == () and again["par3"] == DEFAULTS["par3"]
    for text in ("{", "[]", '{"head1": 5, "x": ["bass"]}'):
        p.write_text(text)
        assert BandChoice(p).get() == DEFAULTS


def test_api(tmp_path):
    control = ControlState()
    c = TestClient(create_app(control, VenueStore(tmp_path / "v.json"), default_patch(), tmp_path, dict), base_url="http://127.0.0.1")
    post = lambda path, **body: c.post("/api/" + path, json=body).status_code  # noqa: E731
    assert post("bands", fixture="head1", bands=["bass", "high"]) == 200
    assert c.get("/api/state").json()["bands"]["head1"] == ["bass", "high"]
    assert (post("bands", fixture="par", bands=["bass"]), post("bands", fixture="head1", bands=["loud"]), post("bands", fixture="x", bands=[])) == (400, 400, 404)
    assert c.get("/api/state").json()["drops"] is False and post("drops", on=True) == 200 and control.drops is True


def test_drops_are_only_followed_when_switched_on(tmp_path):
    eng, control, run = rig(tmp_path, Hits("bass"))

    class Said:
        def update(self, now, f): pass
        def state(self): return None
        def plan(self):
            from dmxlights.music import Plan
            return Plan(quiet=True, exact=True, bar_beat=0.0, period=0.5)
    eng.follower = Said()
    run(1)
    assert eng.section is None
    control.set_drops(True)
    run(1, 1.0)
    assert eng.section == "breakdown"
