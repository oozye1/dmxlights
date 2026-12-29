import numpy as np
import pytest

from dmxlights import analysis
from dmxlights.nowplaying import HistoryReader, TrackFollower, parse_history

HISTORY = (
    "#EXTM3U\n"
    "#EXTVDJ:<time>22:36</time><lastplaytime>1798497365</lastplaytime><filesize>14286275</filesize>"
    "<artist>Freemasons</artist><title>Love On My Mind (Feat. Amanda Wilson)</title>\n"
    "F:\\NYE SET\\2 Hour 2\\14 - Freemasons - Love On My Mind.mp3\n"
    "#EXTVDJ:<time>22:39</time><lastplaytime>1798497566</lastplaytime><filesize>10298444</filesize>"
    "<artist>Modjo</artist><title>Lady (Hear Me Tonight)</title><remix>Hear Me Tonight</remix>\n"
    "F:\\NYE SET\\1 Hour 1\\25 - Modjo - Lady (Hear Me Tonight).mp3\n"
)


def test_parse_history_reads_path_size_start_and_names():
    played = parse_history(HISTORY)
    assert [p.name for p in played] == ["14 - Freemasons - Love On My Mind.mp3", "25 - Modjo - Lady (Hear Me Tonight).mp3"]
    last = played[-1]
    assert (last.size, last.start, last.artist, last.title) == (10298444, 1798497566.0, "Modjo", "Lady (Hear Me Tonight)")


def test_parse_history_tolerates_junk_and_partial_lines():
    text = "garbage\n#EXTVDJ:<time>1</time>\n\n#EXTVDJ:<lastplaytime>5</lastplaytime>\n" + HISTORY + "#EXTVDJ:<lastplay"
    assert len(parse_history(text)) == 2


def test_track_key_from_history_matches_the_analysis_key(tmp_path):
    f = tmp_path / "25 - Modjo - Lady (Hear Me Tonight).mp3"
    f.write_bytes(b"x" * 10298444)
    assert parse_history(HISTORY)[-1].key == analysis.track_key(f)


def test_reader_uses_newest_file_and_follows_changes(tmp_path):
    (tmp_path / "2026-12-27.m3u").write_text(HISTORY.split("#EXTVDJ")[1].join(["#EXTVDJ", ""]) if False else "")
    (tmp_path / "2026-12-28.m3u").write_text(HISTORY, encoding="utf-8")
    r = HistoryReader(tmp_path)
    assert r.latest()[-1].artist == "Modjo"
    (tmp_path / "2026-12-29.m3u").write_text(HISTORY.split("#EXTVDJ")[1].join(["#EXTVDJ", ""]) if False else "#EXTM3U\n", encoding="utf-8")
    assert r.latest() == []
    assert HistoryReader(tmp_path / "missing").latest() == []


# -- follower ----------------------------------------------------------------------
class Feats:
    gain = 1.0

    def __init__(self, energy):
        self.energy, self.bass, self.mid, self.high, self.beat = energy, energy, energy, energy, False


def make_analysis(seconds=300, seed=4):
    rng = np.random.default_rng(seed)
    level = np.convolve(rng.standard_normal(seconds + 20), np.ones(6) / 6, mode="same")[:seconds]
    level = np.clip(0.5 + 1.8 * level / level.std() * 0.25, 0, 1) + (np.arange(seconds) % 80 > 55) * -0.3
    level = np.clip(level, 0, 1)
    return {"version": 1, "file": "t.mp3", "size": 1000, "duration": float(seconds), "bpm": 128.0,
            "beats": [], "downbeats": [], "bass": list(level), "energy": [float(v) for v in level],
            "events": [{"type": "drop", "start": 120.0, "end": 160.0}, {"type": "breakdown", "start": 200.0, "end": 230.0}]}


def live_level(a, pos, rng):
    db = (a["energy"][int(pos) % len(a["energy"])] - 1) * 15 - 6
    return 10 ** ((db + rng.normal(0, 0.8)) / 20)


class Fixture:
    def __init__(self, tmp_path, analysed=True):
        self.a = make_analysis()
        self.dir = tmp_path / "analysis"
        self.dir.mkdir()
        if analysed:
            import json
            (self.dir / (analysis.hashlib.sha1(b"t.mp3|1000").hexdigest()[:20] + ".json")).write_text(json.dumps(self.a))
        self.hist = tmp_path / "history"
        self.hist.mkdir()
        self.epoch = 1_800_000_000.0
        self.rng = np.random.default_rng(9)

    def play(self, start_epoch, name="t.mp3", size=1000):
        (self.hist / "2026-12-29.m3u").write_text(
            f"#EXTVDJ:<time>1</time><lastplaytime>{int(start_epoch)}</lastplaytime><filesize>{size}</filesize>"
            f"<artist>A</artist><title>T</title>\nF:\\x\\{name}\n", encoding="utf-8")

    def follower(self):
        return TrackFollower(HistoryReader(self.hist), self.dir, epoch_clock=lambda: self.epoch)

    def run(self, f, seconds, true_offset, hz=30):
        """Feed live sound for `seconds`; the real position is clock - start + true_offset."""
        start = self.epoch  # the history says the track started now
        for k in range(int(seconds * hz)):
            now = k / hz
            self.epoch = start + now
            f.update(now, Feats(live_level(self.a, now + true_offset, self.rng)))
        return start


def test_follower_corrects_a_pause_or_seek(tmp_path):
    fx = Fixture(tmp_path)
    fx.play(fx.epoch)
    f = fx.follower()
    fx.run(f, 40, true_offset=95.0)  # the DJ jumped 95 s into the track
    s = f.state()
    assert s["analysed"] and s["confidence"] >= 0.6
    assert abs(s["position"] - (40 + 95)) < 1.5


def test_follower_without_live_agreement_trusts_the_history_clock(tmp_path):
    fx = Fixture(tmp_path)
    fx.play(fx.epoch)
    f = fx.follower()
    rng = np.random.default_rng(1)
    start = fx.epoch
    for k in range(40 * 30):
        fx.epoch = start + k / 30
        f.update(k / 30, Feats(float(10 ** (rng.normal(-20, 6) / 20))))
    s = f.state()
    assert s["confidence"] < 0.5 and abs(s["position"] - 40) < 1.0


def test_follower_reports_next_event_and_countdown(tmp_path):
    fx = Fixture(tmp_path)
    fx.play(fx.epoch)
    f = fx.follower()
    fx.run(f, 30, true_offset=0.0)
    nxt = f.state()["next_event"]
    assert nxt["type"] == "drop" and abs(nxt["in"] - (120 - 30)) < 2.5


def test_unanalysed_track_is_named_but_not_followed(tmp_path):
    fx = Fixture(tmp_path, analysed=False)
    fx.play(fx.epoch)
    f = fx.follower()
    fx.run(f, 5, true_offset=0.0)
    s = f.state()
    assert (s["artist"], s["title"], s["analysed"]) == ("A", "T", False)
    assert s["position"] is None and s["next_event"] is None


def test_new_track_resets_the_lock(tmp_path):
    fx = Fixture(tmp_path)
    fx.play(fx.epoch)
    f = fx.follower()
    fx.run(f, 40, true_offset=95.0)
    fx.play(fx.epoch, name="other.mp3", size=5)
    f.update(41.0, Feats(0.1))
    assert f.state()["analysed"] is False


def test_nothing_playing_gives_no_state(tmp_path):
    fx = Fixture(tmp_path)
    assert fx.follower().state() is None


# -- repeating sections and band levels -----------------------------------------
def banded_analysis(seconds=300, seed=4, repeat=None):
    """Track map with bass/mid/high/overall dB per second. `repeat=(src, dst, n)` copies n seconds so two spots look alike."""
    a = make_analysis(seconds, seed)
    rng = np.random.default_rng(seed + 1)
    base = np.array(a["energy"]) * 15 - 15
    bands = {"energy": base - 6, "bass": base - 10 + rng.normal(0, 1.5, seconds).cumsum() * 0.2,
             "mid": base - 14 + rng.normal(0, 2, seconds).cumsum() * 0.2, "high": base - 20 + rng.normal(0, 3, seconds)}
    if repeat:
        src, dst, n = repeat
        for k in bands:
            bands[k][dst:dst + n] = bands[k][src:src + n] + rng.normal(0, 0.3, n)
    a["bands"] = {k: [float(x) for x in v] for k, v in bands.items()}
    if repeat:
        src, dst, n = repeat
        en = np.array(a["energy"])
        en[dst:dst + n] = en[src:src + n]
        a["energy"] = [float(x) for x in en]
    return a


class BandFeats:
    gain = 1.0

    def __init__(self, bands, pos, rng):
        i = int(pos) % len(bands["energy"])
        amp = lambda k, off: 10 ** ((bands[k][i] + rng.normal(0, 0.8) + off) / 20)
        self.bass, self.mid, self.high, self.energy, self.beat = amp("bass", 5), amp("mid", 5), amp("high", 5), amp("energy", 5), False


def run_banded(tmp_path, repeat=None, true_offset=0.0, seconds=45, started_ago=0.0):
    fx = Fixture(tmp_path)
    fx.a = banded_analysis(repeat=repeat)
    import json
    (fx.dir / (analysis.hashlib.sha1(b"t.mp3|1000").hexdigest()[:20] + ".json")).write_text(json.dumps(fx.a))
    fx.play(fx.epoch - started_ago)
    f = fx.follower()
    start = fx.epoch
    for k in range(int(seconds * 30)):
        now = k / 30
        fx.epoch = start + now
        f.update(now, BandFeats(fx.a["bands"], now + true_offset, fx.rng))
    return f.state()


def test_band_levels_lock_after_a_jump(tmp_path):
    s = run_banded(tmp_path, true_offset=120.0)
    assert s["confidence"] >= 0.7 and abs(s["position"] - (45 + 120)) < 1.5


def test_a_repeated_section_does_not_steal_the_lock_from_the_clock(tmp_path):
    # seconds 20-80 recur at 230-290; the DJ plays straight from the start, so the clock (45 s) is right
    s = run_banded(tmp_path, repeat=(20, 230, 60), true_offset=0.0, seconds=45)
    assert abs(s["position"] - 45) < 1.5 and s["confidence"] >= 0.7


def test_a_repeated_section_still_locks_to_the_nearer_copy_after_a_small_nudge(tmp_path):
    s = run_banded(tmp_path, repeat=(20, 230, 60), true_offset=8.0, seconds=45)  # nudged 8 s ahead
    assert abs(s["position"] - 53) < 1.5 and s["confidence"] >= 0.7


def test_the_clock_breaks_a_tie_between_identical_sections_even_when_the_later_copy_is_right(tmp_path):
    # the track started 225 s ago and has played straight: 270 s in. The same music also sits at 60-80 s.
    s = run_banded(tmp_path, repeat=(20, 230, 60), true_offset=225.0, seconds=45, started_ago=225.0)
    assert abs(s["position"] - 270) < 1.5 and s["confidence"] >= 0.7
