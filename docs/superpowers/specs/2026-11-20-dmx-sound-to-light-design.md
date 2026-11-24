# Sound-to-Light DMX Controller: Design

Date: 2026-11-20. Status: draft, awaiting approval.

## Intent and why

James DJs live. He is buying a cheap USB-to-DMX cable (an XLR lead with a USB end, brand "lbood", almost certainly FTDI-based, Open DMX style) and owns one laser and two moving-head lights. He wants the moving heads to react to the music automatically, and the laser to be switched on and off by hand only.

The moving heads are currently "slaved" using their own built-in master/slave mode. In that mode they run a fixed sound programme and sweep behind the DJ, with no way to limit the movement. The fix is to drive both heads from software over DMX, where movement is restricted to a window the DJ defines.

## Goals

- Moving heads move, change colour and change brightness in time with the music (bass, mids, highs, beats), automatically.
- Pan and tilt are always kept inside a user-defined movement window, so beams never go behind the DJ.
- The two heads are driven as one group (same behaviour), with a per-head invert for pan and tilt in case they are mounted mirrored.
- The laser is on/off by hand only, from a button on the control page.
- A one-click blackout that sets every light to dark and the laser off.
- Per-venue saved set-ups (movement window, inverts, DMX addresses).
- Works with fixtures whose models are not yet known: fixtures are described by editable profile files, and a channel explorer page helps discover an unknown light's channel layout.

## Non-goals

- No lighting-desk features (cue lists, timelines, scene programming).
- No control of the laser's patterns or position by the audio. No ILDA or laser show software.
- No support for more than a handful of fixtures in version 1.
- No Mac or Linux support in version 1 (Windows only).
- No DJ-software integration (no beat-grid or track-metadata reading). Beats come from audio analysis only.

## Anti-goals (a failure even if it technically works)

- The laser ever turning on without the DJ pressing its switch, including at startup, after a crash, after an adapter reconnect, or when the audio logic misbehaves.
- A beam sweeping behind the DJ or into the audience's eyes because of a software bug or a wrong limit.
- The lights twitching or jittering because of unreliable DMX timing.
- Needing a laptop and internet at the gig to set it up.

## Constraints

- Hardware: cheap USB-to-DMX cable (FTDI chip, Open DMX style; type to be confirmed in Device Manager once it arrives), one laser (reported by the DJ as an "Alien" laser, exact model not yet confirmed), two moving heads (reported as "Gwong" 80 watt moving heads, exact model not yet confirmed). Channel layouts for both still need to be found from the manuals or labels.
- The computer generates DMX timing itself with this class of adapter, so the DMX sender must run as a steady, dedicated loop, sending only the channels in use at about 30 frames per second. The FTDI D2XX driver (direct access) is needed rather than a plain COM port.
- DMX connectors may be 3-pin or 5-pin; the cable's pin count may need an adapter. A 120 ohm terminator belongs on the DMX out of the last light.
- Windows PC (the machine the DJ already has). Audio setup (from the DJ): a laptop running DJ software, with output going to an external USB audio device. The app captures that device's output with Windows WASAPI loopback, so no extra audio hardware is needed. Risk to test early: if the DJ software drives the USB device through an ASIO driver in exclusive mode, WASAPI loopback cannot see it; the fallback is a Windows-shared (WASAPI) output mode in the DJ software, or a second output or splitter feeding an input.
- The laser may be Class 3B or 4: safety behaviour (below) is mandatory, not optional.

## Known fixtures (from the manuals, read 2026-11-20)

Both fixtures use 10 DMX channels. Suggested addresses: head 1 = 1 (channels 1 to 10), head 2 = 11 (11 to 20), laser = 21 (21 to 30). The two heads get separate addresses (not the same one) because sharing an address would make a per-head invert impossible.

**Gwong 80W Mini 4-in-1 Moving Head** (set the head's menu to the DMX mode, display "d512", and set its address with "Addr"; a flashing fourth decimal point on the display means DMX is being received):

| CH | Function | Notes |
|----|----------|-------|
| 1 | X axis (pan) | 0 to 255 covers 0 to 360 degrees; 8-bit only, so about 1.4 degrees per step |
| 2 | Y axis (tilt) | 0 to 255 covers 0 to 180 degrees; about 0.7 degrees per step |
| 3 | X-axis speed | 0 to 255, fast to slow; affects pan only (no tilt speed channel) |
| 4 | Master dimmer | 0 to 255, dark to bright |
| 5 | Flicker (strobe) | 0 to 9 no function; 10 to 255 slow to fast |
| 6 to 9 | Red, green, blue, white | each 0 to 255 |
| 10 | Macro | 0 to 50 no function; 51 to 150 random self-driving; 151 to 250 voice-controlled self-driving; 251 to 255 triggers a full machine reset after 3 seconds |

Note: the AliExpress listing title says "with Laser", but the manual's DMX table has no laser channel. Treat the heads as RGBW beam lights unless testing shows otherwise.

**ALIEN 500mW RGB scanning laser** (menu offers an address from A001 to A512, plus built-in Auto, Sound, sensitivity and colour settings):

| CH | Function | Notes |
|----|----------|-------|
| 1 | Mode | 0 to 63 closed (laser off); 64 to 127 manual; 128 to 191 auto; 192 to 255 sound |
| 2 | Pattern | manual mode: 0 to 255 selects one of 51 patterns; auto mode: 4 programmes; sound mode: 4 programmes |
| 3 | Rotation | 0 to 127 angle position; 128 to 191 rotate one way (speed); 192 to 255 rotate the other way |
| 4 | Horizontal flip | 0 to 127 position; 128 to 255 speed |
| 5 | Vertical flip | 0 to 127 position; 128 to 255 speed |
| 6 | Horizontal position | 0 to 127 position; 128 to 255 movement speed |
| 7 | Vertical position | 0 to 127 position; 128 to 255 movement speed |
| 8 | Pattern size | 0 to 63 fixed size; 64 to 127 and 128 to 191 grow or shrink; 192 to 255 zoom speed |
| 9 | Colour | 0 to 63 single colour; 64 to 127 colour mixing; 128 to 191 single-colour auto; 192 to 255 auto |
| 10 | Dots/lines | 0 to 127 dots and lines; 128 to 255 dots, no lines |

Laser "on" in this design means CH1 is set to manual mode (64 to 127) with one fixed pattern, size and colour chosen by the DJ in set-up, and position channels held in a safe range. Laser "off" means CH1 = 0. The audio logic never touches any laser channel. Sound and auto modes are not used in version 1, because their patterns and positions cannot be limited by the app.

## Approaches considered

1. **QLC+ (existing free software).** Fast, no code. Rejected as the main route: its sound-reactive behaviour is basic and it has no easy way to confine movement to a window per venue. Kept as a day-one check that the adapter and lights work.
2. **Custom Python app (chosen).** Full control of the audio analysis, mapping, limits and laser safety. More work, and tuning by eye on the real lights.
3. **Hybrid (custom audio analysis feeding QLC+).** Gets QLC+'s fixture handling but needs two programs running at a gig and more to go wrong. Rejected.

The DJ chose to go with the custom app and to drive the heads over DMX (not their built-in master/slave mode).

## Design

### Parts

1. **DMX output.** One module owns the adapter. It keeps a 512-channel buffer, sends it in a steady loop at about 30 frames per second, and exposes "set channel" calls. Nothing else touches the adapter. On start, on reconnect, on error and on exit it sends all zeros (everything dark, laser off).
2. **Fixture profiles.** A plain file per fixture type lists its channels by name (pan, pan fine, tilt, tilt fine, dimmer, colour, gobo, laser on/off and so on) and what values mean. Profiles are editable. Until the models are known, a generic profile is used and edited as the channel layout is discovered.
3. **Channel explorer page.** For any fixture, shows one slider per channel (1 to 16 or so) with the DMX address set, so the DJ can move each slider and note what the light does. The result is saved into the fixture's profile.
4. **Audio analysis.** Reads the audio input, splits it into bass, mids and highs, tracks energy and detects beats. Outputs a small set of numbers (levels, beat flag, energy trend) many times a second.
5. **Moving-head behaviour.** Maps the audio numbers to pan, tilt, colour and brightness for the group. Pan and tilt are scaled into the movement window; nothing can output outside it. A calm mode for quiet or no audio. The two heads get the same behaviour, with per-head pan and tilt invert.
6. **Laser control.** Not connected to the audio logic at all. A single on/off value set only by the control page switch. Always off at startup.
7. **Control page.** A local web page served by the app, opened in a browser on the same PC. Contains: laser on/off switch, blackout button, mode buttons, set-up page for the movement window (pan/tilt sliders with "set left, right, top, bottom, centre"), invert tick-boxes, DMX address and fixture profile pickers, channel explorer, and save/load of venue set-ups.

### Safety rules (mandatory)

- Laser default state is off, on every start, reconnect and exit.
- Only the laser switch on the control page can turn the laser on. The audio logic, mode buttons and venue loading cannot.
- Blackout turns the laser off and blanks all fixtures.
- If the control page connection or the audio input is lost, lights hold a safe state: moving heads go to a calm default, the laser is off.
- Movement window limits are enforced in the DMX output stage, so every path to the lights goes through them.
- Moving-head channel 10 (macro) is held at 0 at all times. Values 51 to 250 make the head ignore the app and self-drive (the same unrestricted movement as now), and 251 to 255 reset the whole head.
- Laser angle and position channels (CH3 to CH7) are held in their position ranges (0 to 127), not their speed ranges, and kept to values that keep the beam above head height. The correct values are found by hand, with the laser aimed at a safe wall, during venue set-up.
- Hardware cutoff (decided by the DJ): the laser is powered through a physical power switch within the DJ's reach. This is the only protection that works if the software crashes or the laser falls back to its own mode when DMX stops. The laser is switched on at the wall only for the moments it is wanted.
- Still to be tested before any gig: what the laser does when the DMX signal stops (cable pulled, app closed). The result is recorded in the venue checklist; it does not change the hardware switch requirement.

### Data

- Venue set-ups are stored as small files: movement window, inverts, DMX addresses, fixture profile per light.
- The laser on/off state is never saved.

## Testing and verification

- Day one: confirm the adapter type in Device Manager, then check lights respond (with QLC+ or the channel explorer).
- DMX output tested with a software capture/monitor of the buffer and, on real hardware, by watching for jitter at idle.
- Movement window tested by driving pan and tilt to their extremes and confirming the beam stays inside the window.
- Laser safety tested by restarting the app, unplugging and replugging the adapter, and killing the process: the laser must be off each time.
- Audio analysis tested with recorded tracks before trying it live.

## Decisions made by the DJ

- Mainly sound-to-light.
- Laser on/off by hand via DMX.
- Moving heads are driven together over DMX, not via the lights' own master/slave mode.
- Custom app (Python) rather than QLC+.
- Laser "on" uses manual mode with a fixed pattern (not sound or auto mode).
- A physical power switch, within reach, is the hardware cutoff for the laser.
- Audio: laptop with DJ software outputting to an external USB audio device.

## Calls made by the author (not yet confirmed with the DJ)

- Python, Windows only, FTDI D2XX driver for DMX output.
- Control page is a local web page in a browser on the same PC.
- About 30 frames per second, only the channels in use.
- No DJ-software integration; audio analysis only.
- The control page listens on this PC only (localhost). Phone or tablet control was not requested; if wanted later it needs a password on the laser switch.
- Fixtures are described by profile files plus a channel explorer, because models are unknown.

## Calls made after the builder check (author's calls, to be confirmed)

- **No saved movement window:** the heads hold a fixed forward pose with dimmer at 0 and refuse to move until a window is set. A venue file with an invalid or out-of-range window is rejected and the previous setup stays active.
- **Calm default:** pan and tilt at the window centre, dimmer low, a slow colour fade, no strobe. Used on audio loss, page-connection loss and between tracks.
- **Blackout:** latched. Dimmer and all colours to 0, strobe 0, pan and tilt held where they are, laser CH1 = 0. Lights only come back when the DJ clicks "release blackout"; the audio logic cannot release it.
- **Adapter check is the first step of the plan:** confirm the cable's type; the DMX sender runs in its own process with a steady 30 frames per second loop. Acceptance bar: no visible twitching on the heads at idle over 10 minutes. If that fails, the outcome is "needs a different adapter", not a software workaround.
- **Head defaults:** channel 3 (pan speed) holds a fixed mid value; smoothing of both axes is done in software. White (channel 9) is used for pastel mixing. Strobe (channel 5) is held at 0 unless the DJ turns on a strobe toggle (photosensitivity).
- **Profiles:** the two known fixtures ship as built-in profiles; the generic profile is for unknown lights only. In the channel explorer, laser channels are locked: CH1 stays at 0 unless the laser switch is on.

## Left to the builder

- Exact audio-analysis method and tuning.
- How the sound maps to movement, colour and brightness (the "look"), subject to tuning on the real lights.
- Web framework, file layout, packaging and how the app is started at a gig.
- Choice of D2XX library.

## Open items

- Adapter confirmed type (check Device Manager).
- DMX plug pin counts (3-pin or 5-pin) on each light.
- What the laser does when DMX signal is lost (see safety rules).
- Whether the DJ software can output through a Windows-shared (WASAPI) mode so loopback capture works (see audio setup).
- Pan/tilt window values per venue (found by hand during set-up).
