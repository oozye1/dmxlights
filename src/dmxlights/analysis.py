"""Track analysis: tempo, beats, bars, an energy curve and musical events, saved once per track.

Pure numpy. Decoding uses miniaudio (or ffmpeg if it is on the PATH). Analysis files are keyed by
file name + size, never by folder, so they can be copied to another PC that has the same music.
"""
from __future__ import annotations

import hashlib
import json
import math
import os
import shutil
import subprocess
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np

VERSION = 2
ANALYSIS_SR = 22050
N_FFT = 512
HOP = 256
FPS = ANALYSIS_SR / HOP
EVENT_TYPES = ("drop", "breakdown", "buildup", "quiet", "transition")
AUDIO_EXTS = {".mp3", ".wav", ".flac", ".m4a", ".ogg", ".aac"}

HI, LO = 0.72, 0.5  # bar level (0-1) counted as loud / quiet
DB_RANGE = 15.0  # a bar this many dB under the loud ones reads as 0


# -- signal ------------------------------------------------------------------
def _stft_mag(x: np.ndarray) -> np.ndarray:
    pad = np.pad(x, (N_FFT // 2, N_FFT // 2))
    n = 1 + (len(pad) - N_FFT) // HOP
    idx = np.arange(N_FFT)[None, :] + HOP * np.arange(n)[:, None]
    return np.abs(np.fft.rfft(pad[idx] * np.hanning(N_FFT), axis=1)).astype(np.float32)


def _onset_envelope(mag: np.ndarray, lo: int = 0, hi: int | None = None) -> np.ndarray:
    logm = np.log1p(50.0 * mag[:, lo:hi])
    flux = np.maximum(0.0, np.diff(logm, axis=0, prepend=logm[:1])).sum(axis=1)
    kernel = np.ones(int(FPS * 0.5)) / int(FPS * 0.5)
    flux = np.maximum(0.0, flux - np.convolve(flux, kernel, mode="same"))
    std = flux.std()
    return flux / std if std > 1e-9 else flux


TEMPO_MIN, TEMPO_MAX = 60.0, 200.0
TEMPO_CENTRE, TEMPO_SIGMA = 118.0, 0.6  # dance and pop music sit around here; wide, so it only breaks ties
BEAT_WEIGHTS = (1.0, 0.7, 0.5, 0.6)  # a true beat also repeats at 2, 3 and 4 beats
SLOWER_RATIO = 0.8  # prefer 3/4 of the winning tempo when that is nearly as strong (shuffle and dotted feels)


def _tempo(env: np.ndarray) -> float:
    n = len(env)
    if n < 1000 or not env.any():
        return 0.0
    bpms = np.arange(TEMPO_MIN, TEMPO_MAX, 0.25)
    lags = FPS * 60 / bpms
    e = env - env.mean()
    spec = np.fft.rfft(e, 2 * n)
    max_lag = int(lags.max() * len(BEAT_WEIGHTS)) + 2
    if max_lag >= n:
        return 0.0
    ac = np.fft.irfft(spec * np.conj(spec))[:max_lag + 1]
    ac = ac / (n - np.arange(len(ac)))
    xs = np.arange(len(ac))
    raw = sum(w * np.interp(lags * k, xs, ac) for k, w in enumerate(BEAT_WEIGHTS, 1))
    best = int(np.argmax(raw * np.exp(-0.5 * (np.log2(bpms / TEMPO_CENTRE) / TEMPO_SIGMA) ** 2)))
    slower = int(np.argmin(np.abs(bpms - 0.75 * bpms[best])))
    if bpms[slower] >= 70 and raw[slower] >= SLOWER_RATIO * raw[best]:
        best = slower
    return float(bpms[best])


def _track_beats(env: np.ndarray, bpm: float) -> np.ndarray:
    """Dynamic-programming beat tracker: onsets on the beat, steady spacing between them."""
    period = FPS * 60 / bpm
    n = len(env)
    score = env.astype(np.float64).copy()
    back = np.full(n, -1)
    far, near = int(round(2 * period)), int(round(period / 2))
    for t in range(n):
        a, b = max(0, t - far), t - near
        if b < 0 or b < a:
            continue
        prevs = np.arange(a, b + 1)
        cand = score[prevs] - 100.0 * np.log((t - prevs) / period) ** 2
        j = int(np.argmax(cand))
        score[t] = env[t] + cand[j]
        back[t] = prevs[j]
    start = max(0, n - int(period))
    t = start + int(np.argmax(score[start:]))
    frames = []
    while t >= 0:
        frames.append(t)
        t = back[t]
    return np.array(frames[::-1], dtype=np.float64) * HOP / ANALYSIS_SR


def _db_level(values: np.ndarray) -> np.ndarray:
    """0-1 loudness of each value against the loud ones (90th percentile) of the same track."""
    v = np.asarray(values, dtype=np.float64)
    ref = np.percentile(v, 90) if len(v) else 0.0
    if ref <= 1e-9:
        return np.zeros(len(v))
    db = 20 * np.log10(np.maximum(v, 1e-9) / ref)
    return np.clip(1 + db / DB_RANGE, 0.0, 1.0)


def _rms(x: np.ndarray, a: float, b: float) -> float:
    seg = x[int(a * ANALYSIS_SR):int(b * ANALYSIS_SR)]
    return float(np.sqrt(np.mean(seg * seg))) if len(seg) else 0.0


# -- events ------------------------------------------------------------------
def _runs(mask: np.ndarray):
    i = 0
    while i < len(mask):
        if mask[i]:
            j = i
            while j + 1 < len(mask) and mask[j + 1]:
                j += 1
            yield i, j
            i = j + 1
        else:
            i += 1


def _events(v: np.ndarray, edges: np.ndarray) -> list[dict]:
    """Musical events from the 0-1 level of each bar. edges[i] is the start of bar i; edges[-1] the end."""
    ev, n = [], len(v)
    if n < 3:
        return ev

    def add(kind, i, j):  # bars i..j inclusive
        ev.append({"type": kind, "start": round(float(edges[i]), 3), "end": round(float(edges[j + 1]), 3)})

    drops = []
    for i, j in _runs(v >= HI):
        if i >= 1 and (i < 2 or v[i - 2] < HI) and v[i - 1] < HI and v[i] - max(v[max(0, i - 2):i]) >= 0.15:
            drops.append(i)
            add("drop", i, j)
    for i, j in _runs(v <= LO):
        if j - i + 1 >= 4 and (v[:i] >= HI).any() and (v[j + 1:] >= HI).any():
            add("breakdown", i, j)
        elif j - i + 1 >= 2:
            add("quiet", i, j)
    for i in drops:
        k = i - 1
        while k - 1 >= 0 and i - k < 8 and v[k] - v[k - 1] >= 0.03:
            k -= 1
        if i - k >= 2 and v[i - 1] - v[k] >= 0.2:
            add("buildup", k, i - 1)
    marked = {e["start"] for e in ev}
    for i in range(1, n):
        if abs(v[i] - v[i - 1]) >= 0.35 and round(float(edges[i]), 3) not in marked:
            ev.append({"type": "transition", "start": round(float(edges[i]), 3), "end": round(float(edges[i]), 3)})
    return sorted(ev, key=lambda e: (e["start"], e["end"]))


def _downbeat_indices(strength: np.ndarray, half: int = 16) -> np.ndarray:
    """Which beats open a bar. The bar phase is judged locally (kick strength over about 8 bars), held where
    there are no kicks, and so recovers when a breakdown or a tempo slip shifts the count by a beat."""
    n = len(strength)
    loud = np.percentile(strength, 90)
    phase = np.full(n, -1)
    for i in range(n):
        lo, hi = max(0, i - half), min(n, i + half + 1)
        window = np.arange(lo, hi)
        if strength[lo:hi].max() < 0.35 * loud:
            continue  # nothing to judge by here
        scores = [strength[window[window % 4 == p]].sum() for p in range(4)]
        phase[i] = int(np.argmax(scores))
    known = np.flatnonzero(phase >= 0)
    if not len(known):
        return np.arange(0, n, 4)
    for i in range(n):  # hold the last judged phase, or the first one before it
        if phase[i] < 0:
            before = known[known < i]
            phase[i] = phase[before[-1]] if len(before) else phase[known[0]]
    return np.flatnonzero(np.arange(n) % 4 == phase)


def _band_levels(x: np.ndarray, seconds: int) -> dict:
    """Per-second bass / mid / high / overall level in dB, from the same analyser the live audio goes through,
    so the live sound can be lined up against it."""
    from .audio import Analyzer

    an = Analyzer(ANALYSIS_SR)
    rows: list[list] = [[] for _ in range(seconds)]
    for i in range(0, len(x) - 1023, 1024):
        f = an.process(x[i:i + 1024])
        rows[min(seconds - 1, i // ANALYSIS_SR)].append((f.bass, f.mid, f.high, f.energy))
    out = {k: [] for k in ("bass", "mid", "high", "energy")}
    for r in rows:
        mean = np.mean(r, axis=0) if r else np.zeros(4)
        for k, v in zip(out, mean):
            out[k].append(round(float(20 * np.log10(max(1e-4, v))), 1))
    return out


# -- public ------------------------------------------------------------------
def _empty(duration: float) -> dict:
    return {"bpm": 0.0, "beats": [], "downbeats": [], "energy": [0.0] * int(math.ceil(duration)),
            "bass": [0.0] * int(math.ceil(duration)), "events": [], "duration": round(duration, 3),
            "bands": {k: [-80.0] * int(math.ceil(duration)) for k in ("bass", "mid", "high", "energy")}}


def analyse_samples(samples: np.ndarray, sr: int = ANALYSIS_SR) -> dict:
    x = np.nan_to_num(np.asarray(samples, dtype=np.float32).reshape(-1))
    if sr != ANALYSIS_SR:
        raise ValueError(f"samples must be {ANALYSIS_SR} Hz")
    duration = len(x) / ANALYSIS_SR
    peak = float(np.percentile(np.abs(x), 99.9)) if len(x) else 0.0
    if duration < 4.0 or peak < 1e-5:
        return _empty(duration)
    raw, x = x, x / peak
    mag = _stft_mag(x)
    env = _onset_envelope(mag) + _onset_envelope(mag, 1, 5)  # whole spectrum plus the kick
    bpm = _tempo(env)
    seconds = int(math.ceil(duration))
    low = mag[:, 1:5].sum(axis=1)  # about 40-215 Hz

    def per_second(series):  # mean low-band energy per second
        return np.array([series[int(s * FPS):int((s + 1) * FPS) + 1].mean() if int(s * FPS) < len(series) else 0.0
                         for s in range(seconds)])

    energy = _db_level(np.array([_rms(x, s, s + 1) for s in range(seconds)]))
    bass = _db_level(per_second(low))
    out = {"bpm": 0.0, "beats": [], "downbeats": [], "energy": [round(float(e), 3) for e in energy],
           "bass": [round(float(b), 3) for b in bass], "events": [], "duration": round(duration, 3),
           "bands": _band_levels(raw, seconds)}
    if bpm <= 0:
        return out
    beats = _track_beats(env, bpm)
    if len(beats) < 16:
        return out
    fit = 60 / np.polyfit(np.arange(len(beats)), beats, 1)[0]  # steadier than any single frame spacing
    out["bpm"] = round(float(fit if abs(fit - bpm) < 0.03 * bpm else bpm), 2)
    strength = np.array([low[int(b * FPS):int(b * FPS) + 8].max() if int(b * FPS) < len(low) else 0.0 for b in beats])
    down = beats[_downbeat_indices(strength)]
    out["beats"] = [round(float(b), 3) for b in beats]
    out["downbeats"] = [round(float(d), 3) for d in down]
    edges = np.append(down, max(duration, down[-1] + 1.0))
    if len(down) >= 3:
        e_bar = _db_level(np.array([_rms(x, edges[i], edges[i + 1]) for i in range(len(down))]))
        b_bar = _db_level(np.array([low[int(edges[i] * FPS):int(edges[i + 1] * FPS)].mean()
                                    if int(edges[i] * FPS) < len(low) else 0.0 for i in range(len(down))]))
        out["events"] = _events(0.5 * e_bar + 0.5 * b_bar, edges)
    return out


# -- files -------------------------------------------------------------------
def track_key(path: Path) -> str:
    p = Path(path)
    return key_for(p.name, p.stat().st_size)


def key_for(name: str, size: int) -> str:
    return f"{name.lower()}|{size}"


def analysis_path_for_key(out_dir: Path, key: str) -> Path:
    return Path(out_dir) / (hashlib.sha1(key.encode("utf-8")).hexdigest()[:20] + ".json")


def analysis_path(out_dir: Path, path: Path) -> Path:
    return analysis_path_for_key(out_dir, track_key(path))


def load_by_key(out_dir: Path, key: str) -> dict | None:
    try:
        return json.loads(analysis_path_for_key(out_dir, key).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def load_analysis(out_dir: Path, path: Path) -> dict | None:
    try:
        return json.loads(analysis_path(out_dir, path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def decode(path: Path) -> np.ndarray:
    """Mono 22.05 kHz float samples. Raises on anything that is not decodable audio."""
    data = Path(path).read_bytes()
    try:
        import miniaudio

        d = miniaudio.decode(data, output_format=miniaudio.SampleFormat.FLOAT32, nchannels=1, sample_rate=ANALYSIS_SR)
        return np.array(d.samples, dtype=np.float32)
    except Exception as first:
        ffmpeg = shutil.which("ffmpeg")
        if not ffmpeg:
            raise RuntimeError(f"cannot decode: {first}") from first
        r = subprocess.run([ffmpeg, "-v", "error", "-i", str(path), "-ac", "1", "-ar", str(ANALYSIS_SR),
                            "-f", "f32le", "-"], capture_output=True)
        if r.returncode or not r.stdout:
            raise RuntimeError(f"cannot decode: {first}") from first
        return np.frombuffer(r.stdout, dtype=np.float32).copy()


def analyse_file(path: Path) -> dict:
    p = Path(path)
    result = analyse_samples(decode(p))
    return {"version": VERSION, "file": p.name, "size": p.stat().st_size, **result}


def _work(path: str, out_dir: str) -> str:
    p, dest = Path(path), analysis_path(out_dir, Path(path))
    if dest.exists():
        return "skipped"
    try:
        data = analyse_file(p)
        tmp = dest.with_suffix(".tmp")
        tmp.write_text(json.dumps(data, separators=(",", ":")), encoding="utf-8")
        tmp.replace(dest)
        return "done"
    except Exception as e:
        return f"failed: {e}"


def find_tracks(folders) -> list[Path]:
    found = []
    for folder in folders:
        for root, _, names in os.walk(folder):
            found += [Path(root) / n for n in names if Path(n).suffix.lower() in AUDIO_EXTS]
    return sorted(found)


def analyse_folders(folders, out_dir: Path, jobs: int = 1, report=print) -> dict:
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    tracks = find_tracks(folders)
    summary = {"done": 0, "skipped": 0, "failed": 0}
    report(f"{len(tracks)} tracks found")

    def note(i, path, result):
        summary["failed" if result.startswith("failed") else result] += 1
        if result != "skipped":
            report(f"[{i}/{len(tracks)}] {path.name}: {result}")

    if jobs <= 1:
        for i, p in enumerate(tracks, 1):
            note(i, p, _work(str(p), str(out_dir)))
    else:
        with ProcessPoolExecutor(max_workers=jobs) as pool:
            for i, (p, r) in enumerate(zip(tracks, pool.map(_work, map(str, tracks), [str(out_dir)] * len(tracks))), 1):
                note(i, p, r)
    return summary
