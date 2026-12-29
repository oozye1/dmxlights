# DMX Lights

Sound-to-light DMX controller for a DJ setup, written in Python. It listens to the music playing on the laptop and drives:

- two Gwong 80W moving heads (scenes: wash, split, full, chase; the strobe is a hold-down button)
- an Alien 500mW scanning laser (with a "laser dance" mode and safety limits)
- par cans (built-in sound mode)

through a cheap FTDI USB-DMX adapter. A local web page (http://127.0.0.1:8765/) gives the DJ the laser switch, blackout, a draggable movement box for the heads, laser set-up, a channel explorer, saved venues and an audio source picker.

## Run

    pip install -e .[dev]
    python -m dmxlights run

Windows only (WASAPI loopback audio, FTDI D2XX driver). `Build Exe.bat` builds a double-click `DJ Lights.exe`.

## Safety

The laser can be dangerous. It is off at every start, only the on-page switch arms it, and the laser's own power switch must always be within reach. Read `docs/gig-checklist.md` and test on real hardware before any gig. Use at your own risk.

## Tests

    pytest
    node --test tests/js/pads.test.js
