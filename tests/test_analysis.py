import json
import wave

import numpy as np
import pytest

from dmxlights import analysis

SR = 22050
BPM = 128
BEAT = 60 / BPM
BAR = 4 * BEAT
OFFSET = 0.25  # first kick, seconds into the track

# (kind, bars): intro, build-up, drop, breakdown, drop, outro
PLAN = [("intro", 8), ("build", 4), ("drop", 16), ("break", 8), ("drop", 16), ("outro", 4)]


def make_track(seed=1):
    rng = np.random.default_rng(seed)
    total = OFFSET + sum(b for _, b in PLAN) * BAR + 1.0
    x = np.zeros(int(total * SR), dtype=np.float32)
    starts, t = {}, OFFSET
    kick_t = np.arange(int(0.12 * SR)) / SR
    kick = np.sin(2 * np.pi * (45 + 90 * np.exp(-kick_t * 40)) * kick_t) * np.exp(-kick_t * 25)
    kicks, bar_starts = [], []
    for kind, bars in PLAN:
        starts.setdefault(kind, []).append(t)
        for bar in range(bars):
            bar_starts.append(t)
            for beat in range(4):
                tt = t + beat * BEAT
                amp = {"intro": 0.15, "build": 0.15 + 0.5 * (bar / bars), "drop": 0.9,
                       "break": 0.0, "outro": 0.15}[kind]
                if beat == 0:
                    amp *= 1.4  # bar one is stronger
                i = int(tt * SR)
                if amp:
                    x[i:i + len(kick)] += amp * kick[: len(x) - i]
                    kicks.append(tt)
            seg = slice(int(t * SR), min(len(x), int((t + BAR) * SR)))
            level = {"intro": 0.01, "build": 0.02 + 0.12 * (bar / bars), "drop": 0.12,
                     "break": 0.06, "outro": 0.01}[kind]
            x[seg] += (level * rng.standard_normal(seg.stop - seg.start)).astype(np.float32)
            t += BAR
    return x / max(1.0, float(np.abs(x).max())), starts, np.array(kicks), np.array(bar_starts)


@pytest.fixture(scope="module")
def result():
    x, starts, kicks, bars = make_track()
    return analysis.analyse_samples(x, SR), starts, kicks, bars


def near(values, target, tol):
    return any(abs(v - target) <= tol for v in values)


def test_tempo(result):
    assert abs(result[0]["bpm"] - BPM) < 1.0


def test_beats_land_on_the_kicks(result):
    out, _, kicks, _ = result
    beats = np.array(out["beats"])
    hit = sum(near(beats, k, 0.06) for k in kicks)
    assert hit / len(kicks) > 0.9
    assert abs(np.median(np.diff(beats)) - BEAT) < 0.01


def test_downbeats_are_every_fourth_beat_on_the_bar_starts(result):
    out, _, _, bars = result
    down = np.array(out["downbeats"])
    assert abs(np.median(np.diff(down)) - BAR) < 0.03
    assert sum(near(down, b, 0.08) for b in bars) / len(bars) > 0.8


def test_energy_curve_is_one_value_per_second_in_range(result):
    out, starts, _, _ = result
    e = out["energy"]
    assert abs(len(e) - out["duration"]) <= 1 and all(0 <= v <= 1 for v in e)
    drop, intro = starts["drop"][0], starts["intro"][0]
    assert np.mean(e[int(drop) + 3:int(drop) + 15]) > np.mean(e[int(intro) + 1:int(intro) + 12]) + 0.3


def test_drops_found_at_both_drops(result):
    out, starts, _, _ = result
    drops = [ev["start"] for ev in out["events"] if ev["type"] == "drop"]
    for s in starts["drop"]:
        assert near(drops, s, BAR + 0.1)
    assert len(drops) == 2


def test_breakdown_and_buildup_found(result):
    out, starts, _, _ = result
    ev = out["events"]
    brk = [e for e in ev if e["type"] == "breakdown"]
    assert len(brk) == 1 and abs(brk[0]["start"] - starts["break"][0]) <= BAR + 0.1
    build = [e for e in ev if e["type"] == "buildup"]
    assert any(abs(b["end"] - starts["drop"][0]) <= BAR + 0.1 for b in build)


def test_events_are_ordered_and_well_formed(result):
    ev = result[0]["events"]
    assert [e["start"] for e in ev] == sorted(e["start"] for e in ev)
    assert all(e["type"] in analysis.EVENT_TYPES and e["end"] >= e["start"] for e in ev)


def test_silence_and_noise_do_not_crash():
    for x in (np.zeros(SR * 20, np.float32), np.random.default_rng(0).standard_normal(SR * 20).astype(np.float32) * 0.1,
              np.zeros(100, np.float32)):
        out = analysis.analyse_samples(x, SR)
        assert set(out) >= {"bpm", "beats", "downbeats", "energy", "events", "duration"}


def test_track_key_ignores_folder_but_not_size(tmp_path):
    a, b = tmp_path / "x" / "Song.mp3", tmp_path / "y" / "song.MP3"
    for p in (a, b):
        p.parent.mkdir()
        p.write_bytes(b"1234")
    assert analysis.track_key(a) == analysis.track_key(b)
    b.write_bytes(b"12345")
    assert analysis.track_key(a) != analysis.track_key(b)


def write_wav(path, x):
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1), w.setsampwidth(2), w.setframerate(SR)
        w.writeframes((np.clip(x, -1, 1) * 32767).astype("<i2").tobytes())


def test_folder_run_writes_resumes_and_survives_bad_files(tmp_path):
    pytest.importorskip("miniaudio")
    music, out = tmp_path / "music", tmp_path / "analysis"
    (music / "sub").mkdir(parents=True)
    write_wav(music / "sub" / "a.wav", make_track()[0][: SR * 40])
    (music / "broken.mp3").write_bytes(b"not audio at all")
    summary = analysis.analyse_folders([music], out, jobs=1)
    assert summary == {"done": 1, "skipped": 0, "failed": 1}
    saved = json.loads(analysis.analysis_path(out, music / "sub" / "a.wav").read_text())
    assert saved["file"] == "a.wav" and abs(saved["bpm"] - BPM) < 1.0
    assert analysis.analyse_folders([music], out, jobs=1) == {"done": 0, "skipped": 1, "failed": 1}
    assert analysis.load_analysis(out, music / "sub" / "a.wav")["file"] == "a.wav"
    assert analysis.load_analysis(out, music / "broken.mp3") is None


def dotted_feel_track(bpm, seconds=90, seed=3):
    """Kick on every beat plus a faint hi-hat every three quarters of a beat (a dotted-eighth feel)."""
    rng = np.random.default_rng(seed)
    x = np.zeros(int(seconds * SR), dtype=np.float32)
    beat = 60 / bpm
    kt = np.arange(int(0.12 * SR)) / SR
    kick = np.sin(2 * np.pi * (45 + 90 * np.exp(-kt * 40)) * kt) * np.exp(-kt * 25)
    hat = rng.standard_normal(int(0.03 * SR)).astype(np.float32) * np.exp(-np.arange(int(0.03 * SR)) / (0.006 * SR))
    for k in range(int(seconds / beat)):
        i = int((0.2 + k * beat) * SR)
        x[i:i + len(kick)] += 0.8 * kick[: len(x) - i]
    for k in range(int(seconds / (0.75 * beat))):
        i = int((0.2 + k * 0.75 * beat) * SR)
        if i + len(hat) < len(x):
            x[i:i + len(hat)] += 0.05 * hat
    return x / np.abs(x).max()


def test_dotted_feel_is_not_mistaken_for_a_faster_tempo():
    for bpm in (92, 98, 100):
        assert abs(analysis.analyse_samples(dotted_feel_track(bpm), SR)["bpm"] - bpm) < 1.5, bpm


def test_analysis_has_per_second_band_levels_matching_the_live_analyser(result):
    from dmxlights.audio import Analyzer

    out, _, _, _ = result
    bands = out["bands"]
    assert set(bands) == {"bass", "mid", "high", "energy"}
    assert all(len(v) == len(out["energy"]) for v in bands.values())
    # the same numbers the live analyser produces for a stretch of the same audio, in dB
    x = make_track()[0]
    an, blocks = Analyzer(SR), []
    for i in range(30 * SR, 31 * SR - 1024, 1024):
        blocks.append(an.process(x[i:i + 1024]))
    live_bass_db = 20 * np.log10(max(1e-4, float(np.mean([b.bass for b in blocks]))))
    assert abs(bands["bass"][30] - live_bass_db) < 3.0
