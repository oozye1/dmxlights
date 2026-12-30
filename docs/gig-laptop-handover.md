# Gig laptop handover

For Claude Code on the gig laptop (and the DJ). Written 30 Dec 2026 on the development PC. Read `CLAUDE.md`
first: it has the design, the patch and the safety rules. This file is what happened, how to set the laptop up,
and what still needs proving. The development PC's chat history and memory notes do not come across.

**Working with the user:** plain, direct, short. They swear when things break; fix the thing. Don't second-guess
their audio setup. Ask before pushing to GitHub.

## Set up the laptop

1. Install Python 3.13 and Git.
2. `git clone https://github.com/oozye1/dmxlights`
3. In that folder:

       python -m venv .venv
       .venv\Scripts\python.exe -m pip install -e .[dev]

4. Copy `data\` and `analysis\` from the development PC into the folder (USB stick). They are not on GitHub.
   `data` holds venues, sound choices, colours, checked laser patterns and saved shows. `analysis` holds the
   pre-scanned tracks (about 60 MB). Don't copy `.venv`: it breaks when moved.
5. FTDI D2XX driver must be installed for the DMX USB box. Check: `.venv\Scripts\python.exe -m dmxlights probe`
6. Start with **`Start Lights.bat`**. Keep the black window open.
7. Audio source: pick the DJ output on the page (on the dev PC it was `Line (Steinberg UR12 )`).

A scanned track is matched by file name and size, so the laptop needs the same music files. New tracks:
`.venv\Scripts\python.exe -m dmxlights analyse "D:\Music"`

## Link VirtualDJ

1. VirtualDJ Settings, Options: `os2l` = **yes**, `os2lDirectIp` = **127.0.0.1:9996**.
2. Close VirtualDJ completely and reopen it, with the lights app running.
3. Make a custom button with the action `os2l_button "test"` and click it (or press an OS2L pad).
4. The page should say **VirtualDJ linked**. This worked on the dev PC on 30 Dec; it did not connect on the
   settings alone.

## Use the .py, not an .exe

Don't build or copy an `.exe` for the gig. On the dev PC, Avast sandboxed each new unsigned build (its
`autosandbox.log` showed it): exes started slowly, one hung with a dead page and could not be closed without a
reboot, and one disappeared. `Start Lights.bat` runs the same code with the same crash guard, and started in 2.5 s.

Avast may not be the whole story: an old VirtualDJ process was also left half-closed on that PC. Cause unknown.
If something will not close and the page is dead, restart the computer.

## Built and working in tests or simulation

- Each light follows bass, mid, treble or a mix, with a colour per band
- DROP button, head movements, mood colours, laser patterns (chilled / normal / big)
- Saved shows per track (Record on the Live tab; needs the VirtualDJ link)
- Phone remote (Set-up tab; laser OFF only, no strobe, PIN)
- Crash guard: tried on the dev PC, back in 1.5 s with blackout kept and laser off

## Still to test (nothing below has been seen on real lights)

Full step-by-step list with tick boxes: `docs/dress-rehearsal.md`.

- [ ] DMX USB box found ("Adapter connected"). It showed ADAPTER NOT FOUND all through development on 30 Dec
- [ ] Addresses set on each light: heads 1 and 11, laser `A021`, old par 31, AIMKAPs 51 and 61 (7-channel)
- [ ] Test button blinks the right light
- [ ] Head limits set and saved
- [ ] Head movements and DROP look right in the room
- [ ] Colours and hits in time with the music
- [ ] **Laser.** Earlier it ignored all commands: check it shows `A021`, then the Laser monitor (Tools) for "Told to FIRE"
- [ ] Laser off switch, Space bar, cable pulled, app closed: what does the beam do?
- [ ] Laser patterns checked at a safe wall (re-check in the venue if it moves)
- [ ] Strobe
- [ ] Blackouts and restarts (checklist step 11)
- [ ] Control page hidden behind VirtualDJ for 10 minutes: does the laser switch itself off? (suspected, unproven)
- [ ] VirtualDJ link, drops on real tracks, a saved show played back
- [ ] Phone remote from the real phone (allow Python through the firewall, private networks)
- [ ] 30-minute full run

## Waiting on the user

- A photo of the AIMKAP booklet's menu page, to give exact button steps for address and 7-channel mode.
- The old par has no manual: only "DIP switches 1-5 on = address 31" is known.
