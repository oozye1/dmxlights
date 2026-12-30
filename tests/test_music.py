"""The shared beat and section tracker, and the exact place in the track from VirtualDJ."""
import json
import socket
import time

import pytest

from dmxlights import analysis
from dmxlights.audio import AudioFeatures
from dmxlights.control import ControlState
from dmxlights.engine import Engine
from dmxlights.laser_show import LaserShow
from dmxlights.looks import LookEngine
from dmxlights.music import MusicTracker, Plan
from dmxlights.nowplaying import TrackFollower
from dmxlights.os2l import DeckState, VirtualDjLink, split_messages
from dmxlights.patch import default_patch
from dmxlights.sender import FrameBuffer
from dmxlights.stage import OutputStage
from dmxlights.venue import LaserSetup, MovementWindow, VenueConfig, VenueStore

DT = 1 / 30
SETUP = LaserSetup(pattern=47, size=20, colour=6)


def sound(t, bass=0.8, top=0.3, bpm=120):
    beat = int(t * bpm / 60) != int((t - DT) * bpm / 60)
    return AudioFeatures(bass if beat else bass * 0.4, top / 2, top / 2, 0.6, beat and bass > 0.2)


def say(state, now, **values):
    for what, value in values.items():
        state.handle({"evt": "subscribed", "trigger": f"deck 1 {what}", "value": value}, now)


# -- by ear --------------------------------------------------------------------
def test_breakdown_build_and_drop_by_ear():
    tracker, seen = MusicTracker(), []
    for i in range(int(64 * 30)):
        t = i * DT
        if t < 30:
            f = sound(t)
        elif t < 50:
            f = sound(t, bass=0.1, top=0.3 if t < 40 else 0.3 + 0.06 * (t - 40))
        else:
            f = sound(t)
        seen.append((t, tracker.step(f, DT)))
    drops = [t for t, m in seen if m.drop]
    assert len(drops) == 1 and drops[0] == pytest.approx(50, abs=0.55)
    order = [m.section for _, m in seen]
    assert [s for i, s in enumerate(order) if i == 0 or s != order[i - 1]] == ["groove", "breakdown", "build", "drop"]


def test_steady_music_never_drops():
    tracker = MusicTracker()
    out = [tracker.step(sound(i * DT), DT) for i in range(3600)]
    assert {m.section for m in out} == {"groove"} and sum(m.ticks for m in out) == pytest.approx(240, abs=3)


# -- by the plan ---------------------------------------------------------------
def test_exact_plan_sets_beat_bar_and_drop():
    tracker, drop_at, out = MusicTracker(), 32.0, []
    for i in range(int(60 * 30)):
        t = i * DT
        left = drop_at - t
        plan = Plan(left if left > -0.5 else None, quiet=16 <= t < 32, exact=True, bar_beat=(t * 2) % 4, period=0.5)
        out.append((t, tracker.step(sound(t), DT, plan=plan)))
    drops = [t for t, m in out if m.drop]
    assert drops == [pytest.approx(32, abs=2 * DT)]
    at = lambda s: next(m.section for t, m in out if t >= s)  # noqa: E731
    assert [at(5), at(18), at(27), at(33), at(55)] == ["groove", "breakdown", "build", "drop", "groove"]
    bars = [t for t, m in out if t > 5 and m.every(4)]
    assert all(abs((t + 1) % 2 - 1) < 3 * DT for t in bars) and len(bars) >= 26  # bar lines are every 2 s
    build = [m.build for t, m in out if m.section == "build"]
    assert build == sorted(build) and build[-1] > 0.95


# -- VirtualDJ's messages ------------------------------------------------------
def test_messages_are_split_however_they_arrive():
    text = '{"a":1}{"b":"x}y"}\n{"c":'
    assert split_messages(text) == ([{"a": 1}, {"b": "x}y"}], '{"c":')
    assert split_messages('junk') == ([], "")


def test_deck_choice_and_bad_values():
    s = DeckState()
    for junk in (None, [], {"evt": "beat"}, {"evt": "subscribed", "trigger": "deck 1 get_position", "value": "x"},
                 {"evt": "subscribed", "trigger": "deck 1 get_position", "value": 7}):
        s.handle(junk, 0)
    assert s.playing(0) is None
    say(s, 0, get_filepath="C:\\a.mp3", get_position=0.5, play="on", is_audible="on", get_bpm=128.0)
    assert s.playing(1).fraction == 0.5 and s.playing(1).bpm == 128.0
    assert s.playing(5) is None  # no news for a while: do not trust it
    say(s, 6, get_position=0.6, play="off")
    assert s.playing(6) is None
    say(s, 7, play="on", get_filepath="C:\\b.mp3")
    assert s.playing(7) is None  # another track: the old position is not its position


@pytest.fixture
def track(tmp_path):
    music = tmp_path / "Tune.mp3"
    music.write_bytes(b"x" * 321)
    beats = [i * 0.5 for i in range(240)]
    data = {"version": 2, "bpm": 120.0, "duration": 120.0, "beats": beats, "downbeats": beats[2::4], "energy": [], "events": [
        {"type": "breakdown", "start": 41.0, "end": 61.0}, {"type": "drop", "start": 61.0, "end": 100.0}]}
    out = tmp_path / "analysis"
    out.mkdir()
    analysis.analysis_path(out, music).write_text(json.dumps(data))
    return music, out


class Link:
    connected = True

    def __init__(self):
        self.state = DeckState()


@pytest.mark.parametrize("speed", [1.0, 1.06, 0.94])
def test_everything_lands_on_the_analysed_drop(track, tmp_path, speed):
    music, folder = track
    link, control, buf, patch = Link(), ControlState(), FrameBuffer(), default_patch()
    store = VenueStore(tmp_path / "v.json")
    store.update(VenueConfig("t", MovementWindow(0, 255, 0, 255), {}, SETUP))

    class Ear:
        def latest(self, now):
            return AudioFeatures(0.5, 0.3, 0.3, 0.5, False)  # the ear hears no beats at all
    eng = Engine(patch, store, control, OutputStage(patch), Ear(), LookEngine(seed=1), buf)
    eng.patterns.mark(9, True), eng.patterns.mark(20, True)
    eng.follower = TrackFollower(None, folder, link=link)
    control.set_laser(True), control.set_dance(True), control.set_drops(True)
    say(link.state, 0, get_filepath=str(music), play="on", is_audible="on", get_bpm=120 * speed)
    log = []
    for i in range(int(50 / speed * 30)):
        t = i * DT
        at = 30 + t * speed  # started from a cue point half a minute in
        if i % 3 == 0:
            say(link.state, t, get_position=at / 120)
        eng.tick(t, DT)
        f = buf.read()[0]
        log.append((at, eng.section, f[21], f[3], f[50]))  # laser pattern, head dimmer, par dimmer
    first = next(at for at, s, *_ in log if s == "drop")
    assert first == pytest.approx(61, abs=0.08)
    sect = lambda a: next(s for at, s, *_ in log if at >= a)  # noqa: E731
    assert [sect(35), sect(45), sect(57), sect(62)] == ["groove", "breakdown", "build", "drop"]
    before, after = ([x for x in log if a <= x[0] < b] for a, b in ((60.6, 60.95), (61.05, 61.4)))
    assert before[-1][2] != after[0][2]  # the laser changes pattern on the drop
    assert len({x[2] for x in after}) == 1  # once, not twice
    calm = [x[3] for x in log if 45 < x[0] < 50]
    assert max(calm) < 90 and after[0][3] > 200 and after[0][4] > 150  # heads and pars hit with it


def test_unknown_or_silent_deck_falls_back(track):
    music, folder = track
    link = Link()
    f = TrackFollower(None, folder, link=link)
    f.update(0.0, None)
    assert f.state() is None and f.plan() is None
    say(link.state, 0, get_filepath=str(music) + "gone", get_position=0.1, play="on")
    f.update(0.1, None)
    assert f.plan() is None and f.state()["analysed"] is False
    link.connected = False
    f.update(0.2, None)
    assert f.state() is None


def test_real_connection(track):
    music, _ = track
    link = VirtualDjLink(port=0)
    link.start()
    wait = lambda what: next((True for _ in range(100) if what() or time.sleep(0.03)), False)  # noqa: E731
    for _ in range(2):  # VirtualDJ may be closed and opened again
        with socket.create_connection(("127.0.0.1", link.port), timeout=3) as c:
            ask = json.loads(c.recv(65536))
            assert ask["evt"] == "subscribe" and "deck 1 get_position" in ask["trigger"] and "deck 2 get_filepath" in ask["trigger"]
            for what, value in (("get_filepath", "C:\\Müsic\\ä.mp3"), ("play", "on"), ("get_position", 0.25)):
                raw = json.dumps({"evt": "subscribed", "trigger": f"deck 2 {what}", "value": value}, ensure_ascii=False).encode()
                c.sendall(raw[:20]), time.sleep(0.02), c.sendall(raw[20:])
            assert wait(lambda: link.state.playing(time.monotonic()))
            p = link.state.playing(time.monotonic())
            assert (p.deck, p.path, p.fraction) == (2, "C:\\Müsic\\ä.mp3", 0.25) and link.connected
        assert wait(lambda: not link.connected)
    link.stop()


def test_port_in_use_is_reported_not_fatal():
    a = VirtualDjLink(port=0)
    a.start()
    b = VirtualDjLink(port=a.port)
    b.start()
    assert "in use" in b.error and not b.connected
    a.stop()


# -- what the lights do with it ------------------------------------------------
def test_nothing_flashes_faster_than_four_a_second():
    tracker, look = MusicTracker(), LookEngine(seed=1)
    levels = []
    for i in range(90 * 30):
        t = i * DT
        plan = Plan(45 - t if t < 45.5 else None, quiet=20 < t < 45, exact=True, bar_beat=(t / 0.3) % 4, period=0.3)  # 200 BPM
        levels.append([h.dimmer for h in look.step(sound(t), DT, "auto", tracker.step(sound(t), DT, plan=plan)).values()])
    for head in (0, 1):
        ups = [i for i in range(1, len(levels)) if levels[i][head] - levels[i - 1][head] > 0.1]
        assert all(sum(a <= u < a + 30 for u in ups) <= 4 for a in range(len(levels)))


def test_laser_only_grows_back_to_the_set_up_size():
    show, tracker, sizes = LaserShow(), MusicTracker(), []
    for i in range(40 * 30):
        t = i * DT
        plan = Plan(30 - t if t < 30.5 else None, quiet=10 < t < 30, exact=True, bar_beat=(t * 2) % 4, period=0.5)
        shape, _ = show.step(sound(t), DT, "auto", SETUP, dance=True, music=tracker.step(sound(t), DT, plan=plan))
        sizes.append((t, shape.size))
    assert min(s for _, s in sizes) == SETUP.size and max(s for _, s in sizes) <= 63
    assert min(s for t, s in sizes if 12 < t < 21) > 40  # small in the breakdown
