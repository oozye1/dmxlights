"""The lights never wait for the disk. A USB drive can stall for seconds; that once froze the engine and
made the crash guard restart the app in the middle of the pattern check."""
import threading
import time
from pathlib import Path

import pytest

from dmxlights import analysis
from dmxlights.bands import BandChoice, BandShow
from dmxlights.control import ControlState
from dmxlights.engine import Engine
from dmxlights.looks import LookEngine
from dmxlights.nowplaying import TrackFollower, parse_history
from dmxlights.patch import default_patch
from dmxlights.patterns import PatternMarks
from dmxlights.sender import FrameBuffer
from dmxlights.stage import OutputStage
from dmxlights.venue import VenueStore, default_venue


class Silence:
    def latest(self, now):
        return None


@pytest.fixture
def stall():
    """(stalled: the disk is now being waited for, release: let it carry on)"""
    stalled, release = threading.Event(), threading.Event()
    yield stalled, release
    release.set()


def runs(job, seconds=2.0) -> bool:
    """Whether the job finished, without an error, in time."""
    done = []
    t = threading.Thread(target=lambda: done.append(job()), daemon=True)
    t.start()
    t.join(seconds)
    return bool(done)


def make_engine(tmp_path):
    patch = default_patch()
    eng = Engine(patch, VenueStore(tmp_path / "v.json"), ControlState(), OutputStage(patch), Silence(),
                 LookEngine(seed=1), FrameBuffer())
    eng.bands = BandShow(BandChoice(tmp_path / "b.json"))
    eng.patterns = PatternMarks(tmp_path / "p.json")
    return eng


@pytest.mark.parametrize("save", [
    lambda e: e.patterns.mark(3, True, "big"),
    lambda e: e.bands.choice.set("head1", ["bass"]),
    lambda e: e.bands.choice.set_colour("bass", "#ff00ff"),
    lambda e: e.store.update(default_venue()),
], ids=["pattern tag", "band choice", "band colour", "venue"])
def test_lights_keep_running_while_a_save_is_stuck(tmp_path, monkeypatch, stall, save):
    eng, (stalled, release) = make_engine(tmp_path), stall
    real = Path.replace

    def slow(self, target):
        stalled.set()
        release.wait(20)
        return real(self, target)

    monkeypatch.setattr(Path, "replace", slow)
    saver = threading.Thread(target=save, args=(eng,), daemon=True)
    saver.start()
    assert stalled.wait(5)
    assert runs(lambda: [eng.tick(i / 30, 1 / 30) for i in range(30)]), "the lights froze"
    release.set()
    saver.join(5)
    assert not saver.is_alive()


def history(name):
    text = f"#EXTVDJ:<filesize>10</filesize><lastplaytime>100</lastplaytime><title>{name}</title>\nF:\\m\\{name}.mp3\n"
    return parse_history(text)


class Reader:
    def __init__(self):
        self.now = history("one")

    def latest(self):
        return self.now


def wait_for(check, seconds=5.0):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        if check():
            return True
        time.sleep(0.02)
    return False


def test_lights_keep_running_while_a_track_scan_is_loading(tmp_path, monkeypatch, stall):
    stalled, release = stall
    scan = {"bpm": 128.0, "energy": [0.5] * 60, "events": []}

    def slow_load(folder, key):
        stalled.set()
        release.wait(20)
        return scan

    monkeypatch.setattr(analysis, "load_by_key", slow_load)
    eng = make_engine(tmp_path)
    eng.follower = f = TrackFollower(Reader(), tmp_path, epoch_clock=lambda: 110.0, background=True)
    assert wait_for(lambda: eng.tick(1.0, 1 / 30) or stalled.is_set())
    assert runs(lambda: [eng.tick(1 + i / 30, 1 / 30) for i in range(30)]), "the lights froze"
    assert f.state()["title"] == "one" and not f.state()["analysed"]
    release.set()
    assert wait_for(lambda: eng.tick(3.0, 1 / 30) or f.state()["analysed"])


def test_a_late_scan_is_never_used_for_the_next_track(tmp_path, monkeypatch, stall):
    stalled, release = stall
    reader = Reader()
    first = reader.now[-1].key

    def load(folder, key):
        if key == first:
            stalled.set()
            release.wait(20)
            return {"bpm": 100.0, "energy": [0.5] * 60}
        return {"bpm": 140.0, "energy": [0.5] * 60}

    monkeypatch.setattr(analysis, "load_by_key", load)
    f = TrackFollower(reader, tmp_path, epoch_clock=lambda: 110.0, background=True)
    assert wait_for(lambda: f.update(1.0, None) or stalled.is_set())
    reader.now = history("two!")
    monkeypatch.setattr(f._disk, "_history", reader.now)
    f.update(2.0, None)
    release.set()
    seen = set()
    assert wait_for(lambda: f.update(3.0, None) or seen.add(f.state()["bpm"]) or f.state()["bpm"] == 140.0)
    assert 100.0 not in seen
