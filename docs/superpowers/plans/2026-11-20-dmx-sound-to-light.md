# Sound-to-Light DMX Controller Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** A Windows app that listens to the DJ's music and drives two Gwong 80W moving heads and an Alien 500mW laser over a USB-to-DMX cable, with the heads confined to a movement window and the laser on/off by hand only.

**Architecture:** A pure-Python core (profiles, patch, venue config, one `OutputStage` that every light value passes through) feeds a separate DMX sender process with a stale-frame watchdog. Audio (WASAPI loopback) is analysed into a few numbers that a look engine maps to head intents. A local FastAPI page controls laser, blackout, modes, set-up and venues. Hardware is behind a `DmxDriver` protocol so everything except the last inch is testable with a fake driver.

**Tech Stack:** Python 3.12+, numpy, fastapi + uvicorn, pyaudiowpatch (WASAPI loopback), ftd2xx (FTDI D2XX), pytest, httpx (TestClient).

**Spec:** `docs/superpowers/specs/2026-11-20-dmx-sound-to-light-design.md`

## Global Constraints

- Windows only, Python. Control page listens on `127.0.0.1` only.
- DMX: about 30 frames per second, only the channels in use (30 channels by default). FTDI D2XX driver, 250000 baud, 8 data bits, 2 stop bits, start code 0.
- Default addresses: head1 = 1, head2 = 11 (separate addresses so per-head invert works), laser = 21. Each fixture uses 10 channels.
- Laser is off at startup, adapter reconnect and exit. Only the laser switch turns it on. Laser "on" = mode channel 96 (manual range 64 to 127); "off" = 0. Audio logic never touches laser channels. Laser on/off is never saved.
- Laser channels rotation, h_flip, v_flip, h_pos, v_pos are held to 0 to 127 (position ranges, not speed ranges); size to 0 to 63; colour to 0 to 127.
- Head channel `macro` (CH10) is always 0 (51 to 250 self-drives, 251 to 255 resets the head). Head `pan_speed` (CH3) is a fixed 128.
- Strobe is 0 unless the DJ's strobe toggle is on. Blackout is latched: dimmer, RGBW and strobe 0, pan/tilt held, laser 0.
- No saved movement window: heads hold pan 128, tilt 128, dimmer 0 and do not move.
- Blackout only releases by the DJ's click; audio logic cannot release it.
- If the control page has not polled the server for 5 seconds, the laser is switched off (heads keep following the audio). This is the plan's reading of the spec's "page connection lost" rule: the spec also asks for calm heads, which the plan deliberately does not do so that closing the browser after set-up does not stop the light show. Confirm with the DJ.

## Review Focus

Failure modes the spec implies; each has a test in the owning task.

1. Venue file missing or corrupt at startup: app starts safe (no window, dark heads), shows a warning, does not crash (Task 2).
2. Laser DMX addresses overlapping a head, or running past channel 512: rejected (Task 1).
3. Adapter unplugged mid-gig: app keeps running, reconnects, first frame after reconnect is all zeros, and `laser_on` is reset to off (Tasks 4, 8).
4. Audio device unplugged mid-gig or never present: look engine falls back to calm mode, app keeps running, resumes when audio returns (Tasks 7, 8).
5. Browser page refreshed or opened twice: it shows the true server-side laser and blackout state, never a default (Task 6).

## File Structure

```
pyproject.toml
profiles/gwong_80w.json  alien_laser.json  generic16.json
venues/                        (saved venue files, one JSON per venue)
src/dmxlights/__init__.py  __main__.py (run | probe | devices)
src/dmxlights/profiles.py      fixture profiles
src/dmxlights/patch.py         address map
src/dmxlights/venue.py         venue config, validation, VenueStore
src/dmxlights/stage.py         OutputStage, the only place channel values are made
src/dmxlights/sender.py        driver protocol, FTDI driver, FrameBuffer, sender process
src/dmxlights/control.py       ControlState (laser, blackout, mode, strobe, overrides)
src/dmxlights/audio.py         loopback source, Analyzer, AudioMonitor
src/dmxlights/looks.py         LookEngine
src/dmxlights/engine.py        Engine tick loop
src/dmxlights/web/app.py       FastAPI app; web/static/index.html
tests/                         one test file per module
docs/gig-checklist.md
```

---

### Task 1: Fixture profiles and patch

**Files:** Create `pyproject.toml`, `src/dmxlights/{__init__,profiles,patch}.py`, `profiles/*.json`, `tests/test_profiles.py`, `tests/test_patch.py`. Run `git init` in the project folder first.

**Interfaces:**
- Produces:
  - `FixtureProfile(id: str, kind: str, channels: tuple[str, ...])` frozen dataclass; `kind` is `"head" | "laser" | "generic"`; `.offset(name: str) -> int` (0-based, `KeyError` if absent)
  - `load_profile(path: Path) -> FixtureProfile`, `builtin_profile(profile_id: str) -> FixtureProfile` (`"gwong_80w"`, `"alien_laser"`, `"generic16"`)
  - `PatchedFixture(name: str, profile: FixtureProfile, address: int)`; `PatchError(ValueError)`
  - `Patch(fixtures: Sequence[PatchedFixture])`: `.channel(fixture: str, channel_name: str) -> int` (1-based DMX channel), `.channels_used: int`, `.fixtures`
  - `default_patch() -> Patch` (head1@1, head2@11, laser@21)
- Channel names. gwong_80w: `pan, tilt, pan_speed, dimmer, strobe, red, green, blue, white, macro`. alien_laser: `mode, pattern, rotation, h_flip, v_flip, h_pos, v_pos, size, colour, dots_lines`. generic16: `ch1` to `ch16`, kind `"generic"`.

- [ ] **Step 1: Write failing tests**
```python
def test_gwong_profile(): p = builtin_profile("gwong_80w"); assert len(p.channels) == 10 and p.offset("macro") == 9 and p.kind == "head"
def test_default_patch_addresses(): p = default_patch(); assert p.channel("head2","pan") == 11 and p.channel("laser","mode") == 21 and p.channels_used == 30
def test_overlap_rejected(): with pytest.raises(PatchError): Patch([PatchedFixture("a", g, 1), PatchedFixture("b", g, 5)])
def test_past_512_rejected(): with pytest.raises(PatchError): Patch([PatchedFixture("a", g, 508)])
```
- [ ] **Step 2:** Run `pytest tests -q`; expect FAIL (modules missing).
- [ ] **Step 3:** Implement the interfaces above. `Patch` validates overlap and `address + len(channels) - 1 <= 512` and `address >= 1`.
- [ ] **Step 4:** Run `pytest tests -q`; expect PASS.
- [ ] **Step 5:** Commit `feat: fixture profiles and patch`.

### Task 2: Venue config, validation and store

**Files:** Create `src/dmxlights/venue.py`, `tests/test_venue.py`.

**Interfaces:**
- Produces (frozen dataclasses): `MovementWindow(pan_min, pan_max, tilt_min, tilt_max: int)` (raw DMX 0 to 255, min < max); `HeadConfig(invert_pan: bool = False, invert_tilt: bool = False)`; `LaserSetup(pattern=0, size=0, colour=0, rotation=0, h_flip=0, v_flip=0, h_pos=64, v_pos=64, dots_lines=0)`; `VenueConfig(name: str, window: MovementWindow | None, heads: Mapping[str, HeadConfig], laser: LaserSetup)`
- `VenueError(ValueError)`; `default_venue() -> VenueConfig` (window `None`, heads `head1` and `head2`)
- `save_venue(path: Path, cfg: VenueConfig) -> None`; `load_venue(path: Path) -> VenueConfig` (raises `VenueError`); `load_venue_or_default(path: Path) -> tuple[VenueConfig, str | None]` (default plus warning text when file is missing or invalid)
- `VenueStore(path: Path)`: `.get() -> VenueConfig`, `.update(cfg: VenueConfig) -> None` (validates, saves, thread-safe)

- [ ] **Step 1: Write failing tests**
```python
def test_roundtrip(tmp_path): save_venue(p, cfg); assert load_venue(p) == cfg
def test_laser_on_never_saved(tmp_path): save_venue(p, default_venue()); assert "laser_on" not in p.read_text()
def test_zero_range_window_rejected(): with pytest.raises(VenueError): load_venue(file_with_window(100, 100, 0, 90))
def test_laser_positions_over_127_rejected(): with pytest.raises(VenueError): load_venue(file_with_laser(h_pos=200))
def test_corrupt_file_gives_default(tmp_path): p.write_text("{not json"); cfg, warn = load_venue_or_default(p); assert cfg.window is None and warn
def test_missing_file_gives_default(tmp_path): cfg, warn = load_venue_or_default(tmp_path/"x.json"); assert cfg.window is None and warn
def test_invalid_update_keeps_previous(): store.update(good); with pytest.raises(VenueError): store.update(bad); assert store.get() == good
```
- [ ] **Step 2:** Run; expect FAIL.
- [ ] **Step 3:** Implement. Validation rules: window values 0 to 255 and min < max; laser rotation, h_flip, v_flip, h_pos, v_pos 0 to 127; size 0 to 63; colour 0 to 127; pattern and dots_lines 0 to 255.
- [ ] **Step 4:** Run; expect PASS. **Step 5:** Commit `feat: venue config and store`.

### Task 3: Output stage (every safety rule in one place)

**Files:** Create `src/dmxlights/stage.py`, `tests/test_stage.py`.

**Interfaces:**
- Consumes: `Patch`, `VenueConfig` (Tasks 1, 2)
- Produces:
  - `HeadIntent(pan: float, tilt: float, dimmer: float, red: float, green: float, blue: float, white: float, strobe: float)`, all 0.0 to 1.0; pan/tilt are positions inside the movement window
  - `OutputStage(patch: Patch)`; `.render(venue: VenueConfig, heads: Mapping[str, HeadIntent], laser_on: bool, blackout: bool, strobe_enabled: bool, overrides: Mapping[str, Mapping[str, int]]) -> bytes` (512 bytes, index 0 = DMX channel 1)
  - Constants `LASER_ON_MODE = 96`, `HEAD_PAN_SPEED = 128`, `NO_WINDOW_POSE = (128, 128)`
- Rules: inversion maps window position `v` to `max - v*(max-min)` instead of `min + v*(max-min)`. `overrides` (fixture name → channel name → raw 0 to 255) apply to head and generic fixtures only (used by the channel explorer and set-up page), bypass the window, never touch `macro`, never apply to the laser, and are ignored during blackout. The stage remembers the last pan/tilt per head to hold them in blackout.

- [ ] **Step 1: Write failing tests** (each builds a frame with `default_patch()` and a venue with window pan 64 to 192, tilt 32 to 96)
```python
def test_laser_off_by_default(): f = render(laser_on=False); assert f[20] == 0           # laser CH1 = channel 21
def test_laser_on_is_manual_mode(): f = render(laser_on=True); assert f[20] == 96
def test_blackout_forces_laser_off(): f = render(laser_on=True, blackout=True); assert f[20] == 0
def test_laser_positions_clamped(): venue_with_laser(h_pos=127); f = render(laser_on=True); assert all(f[20+i] <= 127 for i in (2,3,4,5,6))
def test_macro_always_zero_even_with_override(): f = render(overrides={"head1": {"macro": 255}}); assert f[9] == 0 and f[19] == 0
def test_pan_stays_in_window(): for v in (0.0, 0.5, 1.0, -3.0, 9.0): f = render(heads={"head1": intent(pan=v)}); assert 64 <= f[0] <= 192
def test_invert_pan(): venue_with(invert_pan_head2=True); f = render(heads={"head1": intent(pan=0.0), "head2": intent(pan=0.0)}); assert f[0] == 64 and f[10] == 192
def test_no_window_holds_pose_dark(): f = render(venue=default_venue(), heads={"head1": intent(pan=1, dimmer=1)}); assert (f[0], f[1], f[3]) == (128, 128, 0)
def test_blackout_dark_but_pose_held(): render(heads=moved); f = render(blackout=True); assert f[3] == 0 and f[5:9] == bytes(4) and f[0] == previous_pan
def test_strobe_zero_unless_enabled(): f = render(heads={"head1": intent(strobe=1.0)}, strobe_enabled=False); assert f[4] == 0
def test_overrides_ignored_for_laser_and_in_blackout(): f = render(overrides={"laser": {"mode": 200}}); assert f[20] == 0
def test_pan_speed_fixed(): assert render()[2] == 128
```
- [ ] **Step 2:** Run; expect FAIL. **Step 3:** Implement `OutputStage.render` as the only code that writes channel values; clamp every intent to 0 to 1 before scaling. **Step 4:** Run; expect PASS. **Step 5:** Commit `feat: output stage with safety rules`.

### Task 4: DMX sender process with watchdog

**Files:** Create `src/dmxlights/sender.py`, `src/dmxlights/__main__.py` (`probe` command only), `tests/test_sender.py`.

**Interfaces:**
- Produces:
  - `DmxDriver` Protocol: `open() -> None`, `send(frame: bytes) -> None`, `close() -> None`. `FakeDriver` (records `.frames: list[bytes]`, optional `fail_on_send: set[int]` call numbers that raise `OSError`). `FtdiOpenDmxDriver` (ftd2xx: 250000 baud, 8N2, break via `setBreakOn`/`setBreakOff` about 100 µs, mark-after-break about 12 µs, then start code 0 plus frame).
  - `FrameBuffer`: `.write(frame: bytes, now: float) -> None`, `.read() -> tuple[bytes, float]`, `.reconnects: int` (shared counter), backed by `multiprocessing.RawArray`/`Value`.
  - `frame_for_wire(buf: FrameBuffer, now: float, channels_used: int, stale_after: float = 1.0) -> bytes` (all zeros when the last write is older than `stale_after`; otherwise the first `channels_used` bytes)
  - `run_sender(buf: FrameBuffer, channels_used: int, driver_factory: Callable[[], DmxDriver], stop: multiprocessing.Event, fps: int = 30) -> None`: sends a zero frame first, loops at `fps`, on `OSError` closes, waits with backoff, reopens, increments `buf.reconnects`, sends a zero frame first again; sends a zero frame on stop.
  - `probe_adapters() -> list[str]` returns D2XX device descriptions; `python -m dmxlights probe` prints them.

- [ ] **Step 1: Write failing tests**
```python
def test_stale_buffer_sends_zeros(): buf.write(b"\x09"*512, now=0); assert frame_for_wire(buf, now=5, channels_used=30) == bytes(30)
def test_fresh_buffer_truncated(): buf.write(b"\x09"*512, now=0); assert frame_for_wire(buf, now=0.1, channels_used=30) == b"\x09"*30
def test_first_and_last_frames_are_zero(): run_sender(..., FakeDriver, stop_after=5 frames); assert d.frames[0] == bytes(30) and d.frames[-1] == bytes(30)
def test_reconnect_after_send_error(): d = FakeDriver(fail_on_send={3}); run(...); assert buf.reconnects == 1 and frame_after_reconnect == bytes(30)
```
- [ ] **Step 2:** Run; expect FAIL. **Step 3:** Implement; keep driver I/O out of `frame_for_wire` so it stays pure. **Step 4:** Run; expect PASS.
- [ ] **Step 5:** Commit `feat: dmx sender with watchdog`. Hardware check is in Task 9.

### Task 5: Control state

**Files:** Create `src/dmxlights/control.py`, `tests/test_control.py`.

**Interfaces:**
- Produces `ControlState()` (thread-safe): `.laser_on: bool`, `.blackout: bool`, `.mode: str` (`"auto" | "calm"`, default `"auto"`), `.strobe_enabled: bool`; `.set_laser(on: bool) -> bool` (returns False and stays off while blackout is latched); `.engage_blackout()` (also sets laser off); `.release_blackout()`; `.reset_laser()`; `.set_mode(mode: str)`; `.set_strobe(on: bool)`; `.set_override(fixture: str, channel: str, value: int)`, `.clear_overrides()`, `.overrides() -> dict[str, dict[str, int]]`; `.snapshot() -> dict` (keys `laser_on`, `blackout`, `mode`, `strobe_enabled`, `page_seen`); `.touch(now: float)` (page was seen); `.check_page(now: float, timeout: float = 5.0)` (calls `reset_laser()` when the page was seen before but not within `timeout`).

- [ ] **Step 1: Write failing tests**
```python
def test_defaults(): c = ControlState(); assert c.laser_on is False and c.blackout is False and c.strobe_enabled is False
def test_blackout_kills_laser(): c.set_laser(True); c.engage_blackout(); assert c.laser_on is False
def test_laser_refused_during_blackout(): c.engage_blackout(); assert c.set_laser(True) is False and c.laser_on is False
def test_mode_change_never_arms_laser(): c.set_mode("calm"); assert c.laser_on is False
def test_release_blackout_does_not_rearm_laser(): c.set_laser(True); c.engage_blackout(); c.release_blackout(); assert c.laser_on is False
def test_override_value_clamped(): c.set_override("head1","pan",999); assert c.overrides()["head1"]["pan"] == 255
def test_page_loss_switches_laser_off(): c.touch(0); c.set_laser(True); c.check_page(now=6); assert c.laser_on is False
def test_page_present_keeps_laser(): c.touch(0); c.set_laser(True); c.touch(4); c.check_page(now=6); assert c.laser_on is True
def test_never_seen_page_does_not_matter(): c.check_page(now=100); assert c.laser_on is False
```
- [ ] **Step 2:** Run; expect FAIL. **Step 3:** Implement with a `threading.Lock`. **Step 4:** Run; expect PASS. **Step 5:** Commit `feat: control state`.

### Task 6: Local web page and API

**Files:** Create `src/dmxlights/web/{__init__,app}.py`, `src/dmxlights/web/static/index.html`, `tests/test_web.py`.

**Interfaces:**
- Consumes: `ControlState`, `VenueStore`, `Patch`, `venues_dir: Path`, `status: Callable[[], dict]` (returns `{"audio": {"bass","mid","high"} | None, "adapter_reconnects": int, "warning": str | None}`)
- Produces `create_app(control: ControlState, store: VenueStore, patch: Patch, venues_dir: Path, status: Callable[[], dict]) -> FastAPI`; every `GET /api/state` calls `control.touch(time.monotonic())`; `DEFAULT_HOST = "127.0.0.1"`; `serve(app, port: int = 8765) -> None` (uvicorn on `DEFAULT_HOST`).
- Endpoints: `GET /` (page), `GET /api/state` (control snapshot plus `venue` and `warning`), `POST /api/laser {on}`, `POST /api/blackout {on}`, `POST /api/mode {mode}`, `POST /api/strobe {on}`, `POST /api/explorer {fixture, channel, value}` (403 when the fixture is the laser; 404 unknown fixture), `POST /api/explorer/clear`, `POST /api/venue/window {edge: "left"|"right"|"top"|"bottom"|"centre", fixture}` (records the head's current `pan`/`tilt` override as that edge; "left"/"right" and "bottom"/"top" are sorted into min/max), `POST /api/venue/invert {fixture, pan?, tilt?}`, `POST /api/venue/laser {...LaserSetup}`, `GET /api/venues`, `POST /api/venues/save {name}`, `POST /api/venues/load {name}`.
- Page must contain: audio level meter and an adapter/warning status line (from `status`), laser on/off switch, blackout button and release, mode buttons, strobe toggle, per-head pan/tilt/dimmer sliders with "set left/right/top/bottom/centre", invert tick-boxes, laser set-up fields, a channel explorer (fixture picker plus one slider per channel), venue save/load.

- [ ] **Step 1: Write failing tests** (FastAPI `TestClient`)
```python
def test_state_fresh_is_laser_off(): assert client.get("/api/state").json()["laser_on"] is False
def test_state_reflects_server_side_truth(): client.post("/api/laser", json={"on": True}); assert client.get("/api/state").json()["laser_on"] is True   # a reload sees the same
def test_laser_refused_in_blackout(): client.post("/api/blackout", json={"on": True}); r = client.post("/api/laser", json={"on": True}); assert client.get("/api/state").json()["laser_on"] is False
def test_explorer_rejects_laser(): assert client.post("/api/explorer", json={"fixture":"laser","channel":"mode","value":200}).status_code == 403
def test_window_edges_recorded(): set overrides pan=70 then post left; pan=180 then post right; assert store.get().window.pan_min == 70 and store.get().window.pan_max == 180
def test_load_venue_does_not_arm_laser(): save_venue(venues_dir/"club.json", cfg); client.post("/api/venues/load", json={"name": "club"}); assert control.laser_on is False
def test_state_includes_audio_and_adapter_status(): s = client.get("/api/state").json(); assert "audio" in s and "adapter_reconnects" in s
def test_state_call_marks_page_alive(): client.get("/api/state"); assert control.snapshot()["page_seen"] is True
def test_default_host_is_localhost(): assert DEFAULT_HOST == "127.0.0.1"
def test_bad_venue_name_rejected(): assert client.post("/api/venues/load", json={"name": "../x"}).status_code == 400
```
(The `test_load_venue_does_not_arm_laser` assertion: start with laser off, load a venue, assert it is still off.)
- [ ] **Step 2:** Run; expect FAIL. **Step 3:** Implement; venue names limited to `[A-Za-z0-9 _-]{1,40}` and stored as `<venues_dir>/<name>.json`. The page polls `/api/state` every second and renders from it only (no local copy of laser state). **Step 4:** Run; expect PASS. **Step 5:** Commit `feat: control page and api`.

### Task 7: Audio capture and analysis

**Files:** Create `src/dmxlights/audio.py`, `tests/test_audio.py`.

**Interfaces:**
- Produces:
  - `AudioFeatures(bass: float, mid: float, high: float, energy: float, beat: bool)` (levels 0.0 to 1.0)
  - `Analyzer(sample_rate: int, block: int = 1024)`: `.process(samples: np.ndarray) -> AudioFeatures` (mono float32). Bass < 150 Hz, mid 150 Hz to 2 kHz, high > 2 kHz; beat from bass-band spectral flux against a running average with a minimum gap of 0.25 s.
  - `AudioSource` Protocol: `read_block() -> np.ndarray | None` (`None` when the device is lost); `LoopbackSource(device_name: str | None = None)` (WASAPI loopback of the named output device, default output when `None`); `list_loopback_devices() -> list[str]`.
  - `AudioMonitor(source_factory: Callable[[], AudioSource], stale_after: float = 1.0, retry_every: float = 2.0)`: `.start()`, `.stop()`, `.latest(now: float) -> AudioFeatures | None` (`None` when no block arrived within `stale_after`; keeps retrying `source_factory` after a failure).

- [ ] **Step 1: Write failing tests**
```python
def test_bass_tone_is_bass_dominant(): f = Analyzer(44100).process(sine(60)); assert f.bass > f.mid and f.bass > f.high
def test_high_tone_is_high_dominant(): f = Analyzer(44100).process(sine(5000)); assert f.high > f.bass
def test_silence_is_quiet_and_beatless(): f = Analyzer(44100).process(np.zeros(1024)); assert f.energy < 0.01 and not f.beat
def test_kicks_at_120bpm_produce_beats(): beats = count_beats(analyzer, kick_train(bpm=120, seconds=8)); assert 12 <= beats <= 18
def test_latest_none_when_source_returns_none(): m = AudioMonitor(lambda: FakeSource([None]*5)); drive(m); assert m.latest(now=10) is None
def test_monitor_recovers_when_source_returns(): factory fails once then yields sine blocks; assert m.latest(now) is not None after retry
def test_monitor_survives_factory_exception(): factory raises; assert m.latest(now=3) is None   # no crash
```
- [ ] **Step 2:** Run; expect FAIL. **Step 3:** Implement `Analyzer` with an rFFT of a Hann-windowed block; `LoopbackSource` with pyaudiowpatch (find the loopback twin of the named output device; downmix to mono). Only `LoopbackSource` is untested by pytest; Task 9 covers it by hand. **Step 4:** Run; expect PASS. **Step 5:** Commit `feat: audio analysis`.

### Task 8: Look engine and main loop

**Files:** Create `src/dmxlights/looks.py`, `src/dmxlights/engine.py`, extend `src/dmxlights/__main__.py` (`run`, `devices`), `tests/test_looks.py`, `tests/test_engine.py`.

**Interfaces:**
- Consumes: `AudioFeatures`, `AudioMonitor`, `OutputStage`, `HeadIntent`, `ControlState`, `VenueStore`, `FrameBuffer`, `Patch`
- Produces:
  - `LookEngine(seed: int | None = None)`: `.step(features: AudioFeatures | None, dt: float, mode: str) -> dict[str, HeadIntent]` (keys `head1`, `head2`, identical values; the stage handles per-head invert). `features is None` or `mode == "calm"` gives the calm look: pan/tilt 0.5, dimmer 0.25, slow colour fade, strobe 0. Auto look: a beat picks a new pan/tilt target, position eases toward it with a maximum speed of 1.5 window-widths per second, dimmer follows `energy`, hue drifts with `mid`, white rises with `high`.
  - `Engine(patch, store, control, stage, audio, look, buf)`: `.tick(now: float, dt: float) -> None` (calls `control.check_page(now)`, reads audio, steps looks, renders, writes `buf`; if `buf.reconnects` changed since the last tick, calls `control.reset_laser()`); `.run(stop: threading.Event, fps: int = 30) -> None`.
  - `python -m dmxlights run [--audio-device NAME] [--port 8765]` starts sender process, engine thread and web server; `python -m dmxlights devices` lists loopback devices.

- [ ] **Step 1: Write failing tests**
```python
def test_intents_always_in_range(): for _ in range(2000): i = look.step(random_features(), 1/30, "auto")["head1"]; assert all(0.0 <= v <= 1.0 for v in (i.pan, i.tilt, i.dimmer, i.red, i.green, i.blue, i.white, i.strobe))
def test_audio_lost_gives_calm(): i = look.step(None, 1/30, "auto")["head1"]; assert (i.pan, i.tilt, i.dimmer, i.strobe) == (0.5, 0.5, 0.25, 0.0)
def test_movement_speed_limited(): jump beat then step 1/30; assert abs(new_pan - old_pan) <= 1.5/30 + 1e-9
def test_heads_get_identical_intents(): s = look.step(feat, 1/30, "auto"); assert s["head1"] == s["head2"]
def test_engine_no_window_dark_heads(): engine.tick(0, 1/30); assert buf.read()[0][3] == 0
def test_engine_blackout_zero_light_and_laser(): control.set_laser(True); control.engage_blackout(); engine.tick(0, 1/30); f = buf.read()[0]; assert f[20] == 0 and f[3] == 0
def test_engine_resets_laser_on_adapter_reconnect(): control.set_laser(True); buf.reconnects += 1; engine.tick(0, 1/30); assert control.laser_on is False
def test_engine_survives_audio_loss(): audio.latest returns None; engine.tick(0, 1/30)   # no exception, calm dimmer 0.25 scaled into frame
def test_engine_switches_laser_off_when_page_lost(): control.touch(0); control.set_laser(True); engine.tick(now=6, dt=1/30); assert control.laser_on is False and buf.read()[0][20] == 0
def test_engine_audio_never_touches_laser(): control.set_laser(False); for feats in many: engine.tick(...); assert buf.read()[0][20:30] == bytes(10)
```
- [ ] **Step 2:** Run; expect FAIL. **Step 3:** Implement. The engine uses the venue returned by `store.get()` on every tick so set-up changes apply live. **Step 4:** Run; expect PASS (whole suite: `pytest tests -q`). **Step 5:** Commit `feat: look engine and run loop`.

### Task 9: Hardware verification and gig checklist

**Files:** Create `docs/gig-checklist.md`. No automated tests: these checks need the real adapter and lights.

- [ ] **Step 1:** Write `docs/gig-checklist.md` with these checks, each with the exact pass condition:
  1. Adapter type: Device Manager shows "USB Serial Converter" (FTDI); `python -m dmxlights probe` lists a device. Pass: one device listed.
  2. Light menus: heads set to `d512` with addresses 1 and 11; laser menu address `A021`. Pass: the head display's fourth decimal point flashes while the app runs.
  3. Channel explorer: move each head channel and note behaviour; compare with the profile. Pass: pan, tilt, dimmer, RGBW and strobe respond as in the profile.
  4. Idle jitter: both heads dark and still for 10 minutes. Pass: no visible twitching. Fail means a different adapter, not a software workaround.
  5. Movement window: set left/right/top/bottom/centre for the venue, then run the audio look for 5 minutes. Pass: beams never leave the window.
  6. Laser signal-loss test (laser aimed at a safe wall, power switch in reach): arm the laser, then kill the app, then separately pull the DMX cable. Record whether the laser stays on, goes off, or falls back to its own mode. Pass: recorded; the power switch remains the cutoff regardless.
  7. Laser start-up test: restart the app, replug the adapter, kill the process. Pass: laser is off each time (laser CH1 = 0).
  8. Audio: play a track in the DJ software to the USB device and open the page; the audio meter moves. If it does not, switch the DJ software to WASAPI shared output. Pass: meter moves with the music.
- [ ] **Step 2:** Run the checklist on the real hardware and record results at the bottom of the file.
- [ ] **Step 3:** Commit `docs: gig checklist`.
