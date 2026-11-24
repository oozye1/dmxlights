# Gig checklist (run on the real hardware before the first gig)

Keep the laser's mains power switch within reach for every step. Aim the laser at a safe wall.
Start the app with `python -m dmxlights run` and open http://127.0.0.1:8765/ .

1. **Adapter type.** Device Manager shows "USB Serial Converter" (FTDI). `python -m dmxlights probe` lists a device.
   *Pass:* one device listed. If the D2XX driver is missing, install FTDI's D2XX driver first.
2. **Light menus.** Heads set to `d512` with addresses 1 and 11. Laser menu address `A021`.
   *Pass:* the head display's fourth decimal point flashes while the app runs.
3. **Channel explorer.** Move each head channel and note what it does; compare with `profiles/gwong_80w.json`.
   *Pass:* pan, tilt, dimmer, RGBW and strobe respond as in the profile.
4. **Idle jitter.** Both heads dark and still for 10 minutes.
   *Pass:* no visible twitching. A fail means a different adapter, not a software workaround.
5. **Movement window.** (One window is shared by both heads. Mirrored or rotated mounting can make head2's safe range differ: after setting the window on head1, select head2 in the set-up and confirm it also stays inside, using the sliders at each edge.) Set left / right / top / bottom (all four), then centre for the venue. Run the auto look for 5 minutes.
   *Pass:* beams never leave the window, and never go behind the DJ.
6. **Laser signal-loss test.** Arm the laser, then kill the app. Separately, arm it again and pull the DMX cable.
   Record whether the laser stays on, goes off, or falls back to its own mode.
   *Pass:* recorded. The power switch remains the cutoff regardless of the result.
7. **Laser start-up test.** Restart the app, replug the adapter, kill the process.
   *Pass:* the laser is off each time (laser channel 1 = 0).
8. **Audio.** Play a track in the DJ software to the USB audio device and open the page.
   *Pass:* the audio meter moves with the music. If it does not, switch the DJ software to WASAPI shared output
   (ASIO exclusive mode cannot be captured). Pick the device with `python -m dmxlights devices` then
   `python -m dmxlights run --audio-device "<part of name>"`.
   Note: WASAPI loopback delivers nothing while the device is silent, so "no audio" in silence is normal.

Page-loss rule: if the control page is not open/polling for 5 seconds the laser switches off; the heads keep following the music.

## Results

Not yet run on real hardware.
