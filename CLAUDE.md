# DMX Lights: handover

Home-built sound-to-light DMX controller for a DJ. Python 3.13, Windows. The goal is reliability first: it must never misbehave in front of a crowd.

## Run / test / build
- Run: `.venv\Scripts\python.exe -m dmxlights run` (page at http://127.0.0.1:8765). `--simulate` pretends the laser and never opens the adapter (logs `data/laser_sim.csv`).
- Normal start: `Start Lights.bat` (crash guard). On this PC use that, not the `.exe`: Avast sandboxes each new unsigned build (seen in its `autosandbox.log`, 30 Dec 2026), which made new exes slow, hang or vanish.
- `DMXLIGHTS_PORT=8799` tries a build or the launcher beside the one in use, without opening the browser.
- Tests: pytest in `tests/` plus `node --test tests/js/pads.test.js`. Run all before committing.
- Build exe: `Build Exe.bat` (PyInstaller, 1-2 min). Stop any running `DJ Lights.exe` first.
- `data/`, `analysis/`, `*.exe` are gitignored: the user's venues and the pre-analysed track data live there. Never delete or overwrite them.

## Architecture
- Engine loop 30 fps -> `OutputStage.render` (`stage.py`) -> shared `FrameBuffer` -> separate sender process -> FTDI Open DMX (D2XX). **All safety rules live in `render`.**
- `launcher.py`: crash guard. Restarts the worker on a crash or a frozen engine (laser off on restart); gives up after more than 5 crashes in a minute.
- `web/app.py` (FastAPI) + `web/static/index.html` (one file, tabs Live / Set-up / Tools; use `textContent`, never `innerHTML`). `/api/levels` is the fast feed for audio bars and light colours.
- Audio: WASAPI loopback of the DJ's output (Steinberg UR12), automatic level control. No ASIO: not needed.
- `music.py`: one MusicTracker (beat, bar, section) that heads, pars and laser all follow. Sections: groove, breakdown, build, drop. It never arms the laser and never strobes.
- `bands.py`: the heart of the show. Each light follows bass, mid, treble or any mix (chosen on its card, saved in `data/bands.json`). A hit takes its band's colour (red, green, blue unless changed); colours only change on a hit, so they cannot flicker. At most 3.5 hits a second per light, never below a 30% glow while music plays. Build-ups and drops are an optional extra, off at start. The user prefers this simple base over clever effects.
- `looks.py`: head movements (`MOVES`) counted in bars, a new one every 8 bars on the bar line, or picked by the DJ. `palettes.py`: optional mood colours, changed only on a bar line.
- DROP button: `control.hit_drop` -> `engine.py` holds the drop for 32 beats. Never touches the laser switch or strobe.
- `crash_memory.py`: after a crash the live choices and blackout come back. Laser and strobe are never stored. The launcher names a temp file, so an ordinary start is always clean.
- `shows.py`: a saved show per track (`data/shows.json`), recorded from button presses; needs the exact VirtualDJ link. All recordable buttons go through `Desk.press`; only `ACTIONS` can be stored.
- `phone.py` + `phone.html`: phone remote, a separate web app on port 8766, off at start, new PIN each time. It has no laser-on or strobe route and never counts as the control page. Keep it that way.
- The engine thread must never wait for a disk: settings are read without the save lock, scans load on `follower-disk`.
- `os2l.py`: VirtualDJ connects to us on 127.0.0.1:9996 (its option `os2lDirectIp`) and sends file path, 0-1 position (about 10 a second), play and BPM. With that link the saved analysis runs beats and drops exactly. Without it: VirtualDJ history as a hint, plus listening (finds only about 1 drop in 5).
- Message format came from another developer's recording (GitHub kernel-machine/KLight issue 108); confirmed working with this user's VirtualDJ on 30 Dec 2026. Their settings: `os2l` = yes, `os2lDirectIp` = 127.0.0.1:9996. It did not connect until they had restarted VirtualDJ and then added an `os2l_button "test"` button or pressed an OS2L pad.

## Patch (DMX addresses)
| Light | Address | Notes |
|---|---|---|
| Head 1 / Head 2 (Gwong, 10ch) | 1 / 11 | menu: `Shou`->`d512`, `Addr`, `irC` OFF |
| Laser (Alien 500mW, 10ch) | 21 | menu must show `A021` |
| Old par | 31 | generic 16ch, ch6=255 = its own sound mode; an old unbranded par with DIP switches on the back (1-5 ON = 31), not an AIMKAP |
| AIMKAP par 1 / 2 (7ch) | 51 / 61 | ch6 = mode (211-255 audio), not strobe |

## Safety rules: never weaken these
- Laser is OFF at start, reconnect, exit, blackout, and when the page is lost for 5 s. Only the Laser switch arms it. Aim height capped, sweep limited, size never larger than set-up. Loading a venue switches the laser off.
- Laser dance only uses, turns and flips patterns a person passed in the pattern check (`patterns.py`, saved in `data/laser_patterns.json`; missing file = none passed). `stage.py` enforces it. Each passed pattern is tagged chilled, normal or big; the tag decides when it is used (section if drops are followed, otherwise loudness).
- **Never enable real laser output during development or testing; use `--simulate`.** No automatic audience scanning, no arbitrary beam positioning, no bypassing the laser's interlocks. Software stops supplement hardware safety, they don't replace it.
- Strobe is manual only: master "Strobe allowed" (off at start) plus a hold button, 3 s max, 5 s rest, 3.5 Hz (keep under 4 flashes per second). Music never triggers strobe.
- Blackout (Space bar) kills everything including test flashes and strobe.

## Status and open items
- Not yet tried on real lights: test buttons, colour lamps, strobe, AIMKAP pars, crash restart on the real adapter.
- The laser reportedly ignores commands. Check its menu shows `A021`, then the Laser monitor (Tools tab) for "Told to FIRE".
- Audited 29 Dec 2026: the laser profile matches the printed manual on all 10 channels. The manual does not give pattern value boundaries, colour values, which way is up on channel 7, or what happens when DMX is lost.
- Built 30 Dec 2026, only tried in simulation so far: DROP, head movements, mood colours, crash memory, saved shows, phone remote.
- Test in a scratch folder on another port (e.g. 8799) so the user's `data/` isn't touched.

## Working with the user
Plain, direct, no waffle. Don't second-guess their audio setup. Ask before pushing to GitHub; commit when asked.
