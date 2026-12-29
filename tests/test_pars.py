import dataclasses

import pytest

from dmxlights.audio import AudioFeatures
from dmxlights.looks import LookEngine, ParLook
from dmxlights.patch import default_patch
from dmxlights.profiles import builtin_profile
from dmxlights.stage import HeadIntent, OutputStage
from dmxlights.venue import default_venue

DT = 1 / 30
BEAT = AudioFeatures(0.8, 0.5, 0.4, 0.6, True)
REST = dataclasses.replace(BEAT, beat=False)
RED = HeadIntent(dimmer=0.8, red=1.0, strobe=0.7)


def frame(intent, strobe=False, blackout=False, overrides=None, par_sound=True):
    f = OutputStage(default_patch()).render(default_venue(), {"par2": intent}, False, blackout, strobe, overrides or {},
                                            par_sound=par_sound)
    return list(f[50:57])


def test_colour_and_brightness_reach_the_right_channels():
    assert frame(RED) == [204, 255, 0, 0, 0, 0, 0]


def test_white_is_mixed_from_the_three_colours():
    assert frame(HeadIntent(dimmer=1.0, white=1.0))[:4] == [255] * 4
    assert frame(HeadIntent(dimmer=1.0, red=1.0, white=0.4))[1:4] == [255, 102, 102]


def test_strobe_only_when_allowed():
    assert frame(RED)[4] == 0
    assert builtin_profile("aimkap_par").lookup("strobe", frame(RED, strobe=True)[4]).name == "strobe"


def test_par_never_runs_its_own_programme():
    p = builtin_profile("aimkap_par")
    for strobe in (False, True):
        assert p.lookup("mode", frame(RED, strobe=strobe)[5]).name == "manual"


def test_blackout_and_explorer():
    assert frame(RED, strobe=True, blackout=True, overrides={"par2": {"red": 9}}) == [0] * 7
    assert frame(RED, overrides={"par2": {"blue": 90}})[3] == 90


def test_the_old_par_is_unchanged():
    f = OutputStage(default_patch()).render(default_venue(), {"par2": RED}, False, False, False, {}, par_sound=True)
    assert list(f[30:46]) == [0] * 5 + [255] + [0] * 10


def test_pars_punch_on_the_beat_in_the_heads_colours():
    look, heads = ParLook(), {"head1": RED, "head2": HeadIntent(dimmer=0.5, blue=1.0)}
    hit = look.step(heads, BEAT, DT, "auto")
    assert hit["par2"].dimmer == pytest.approx(0.8) and hit["par3"].blue == 1.0 and hit["par3"].red == 0.0
    for _ in range(15):
        rest = look.step(heads, REST, DT, "auto")
    assert rest["par2"].dimmer == pytest.approx(0.8 * ParLook.REST)


@pytest.mark.parametrize("feats,mode", [(BEAT, "calm"), (None, "auto")])
def test_steady_glow_in_calm_or_without_music(feats, mode):
    look, engine = ParLook(), LookEngine(seed=1)
    out = [look.step(engine.step(feats, DT, mode), feats, DT, mode)["par2"] for _ in range(30)]
    assert {o.dimmer for o in out} == {0.25} and all(o.strobe == 0 for o in out)
