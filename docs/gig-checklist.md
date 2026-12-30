# Gig checklist (run on the real hardware before the first gig)

Keep the laser's mains power switch within reach for every step. Aim the laser at a safe wall.
Start the app with `python -m dmxlights run` and open http://127.0.0.1:8765/ .

1. **Adapter type.** Device Manager shows "USB Serial Converter" (FTDI). `python -m dmxlights probe` lists a device.
   *Pass:* one device listed. If the D2XX driver is missing, install FTDI's D2XX driver first.
2. **Light menus.** Heads set to `d512` with addresses 1 and 11. Laser menu address `A021`.
   Old par 31. AIMKAP pars (7-channel) 51 and 61.
   *Pass:* the head display's fourth decimal point flashes while the app runs.
3. **Channel explorer.** Move each head channel and note what it does; compare with `profiles/gwong_80w.json`.
   *Pass:* pan, tilt, dimmer, RGBW and strobe respond as in the profile.
4. **Idle jitter.** Both heads dark and still for 10 minutes.
   *Pass:* no visible twitching. A fail means a different adapter, not a software workaround.
5. **Movement window.** In "Set-up: head limits" press Beam on, drag the blue corners to the limits for the venue,
   then press Test limits. One box is shared by both heads, and mirrored or rotated mounting can make head2's safe
   range differ: select head2 and run Test limits again. Press Done, save the venue, and run the auto look for
   5 minutes.
   *Pass:* beams never leave the box, and never go behind the DJ.
6. **Laser signal-loss test.** Arm the laser, then kill the app. Separately, arm it again and pull the DMX cable.
   Record whether the laser stays on, goes off, or falls back to its own mode.
   *Pass:* recorded. The power switch remains the cutoff regardless of the result.
7. **Laser start-up test.** Restart the app, replug the adapter, kill the process.
   *Pass:* the laser is off each time (laser channel 1 = 0).
8. **Audio.** Plug in the DJ sound device, start the app, and pick it under "Audio source" on the page. Play a track.
   *Pass:* the audio meter moves with the music. The choice is remembered. Plug devices in before starting the app.
   (WASAPI loopback delivers nothing while the device is silent, so "no sound" in silence is normal.)
9. **Head effects.** With music playing, watch a few minutes: single colours, two-colour split, all four colours
   together, and a chase, with the heads mirroring, crossing and circling. The strobe is manual: tick
   "Strobe allowed", then hold the button (3 s at most, then a 5 s rest).
   *Pass:* both heads stay inside the box through every effect.
10. **Laser pattern check.** Aim at a safe wall, nobody in front, hand on the power switch. Set-up tab, "Laser pattern
   check": arm the laser, press Start, and pass or reject each of the 51 patterns. Tag each safe one Chilled, Normal or Big. Dance only uses the passed ones.
   A larger size value is a SMALLER shape (the manual says so): confirm with the Size slider first.
   Then tick "Laser dance" on the Live tab and play music.
   Before any public use, fit a physical mask that blocks the lower part of the beam, and keep the mains switch in reach.
   *Pass:* no pattern, rotation or flip reaches below head height or outside the safe wall.

11. **Par can.** Address 31. In Auto mode it runs its own sound-to-light mode (channel 6); Calm and Blackout turn it
   off. Its flashing is not controlled by "Strobe allowed".
   *Pass:* it reacts to the music, and goes dark in Calm and Blackout.

12. **Built-in modes.** Aim at a safe wall, hand on the power switch. Tick "I understand", then try the laser's Auto
   and Sound programmes and the heads' random and voice self-drive. These ignore the movement limits.
   *Pass:* each mode switches off on Blackout, on Laser off, and when the page is closed for 5 seconds.

13. **VirtualDJ link.** In VirtualDJ: Settings, Options, `os2lDirectIp` = `127.0.0.1:9996`, `os2l` = auto or yes. Restart
   VirtualDJ, play an analysed track.
   *Pass:* the page says "VirtualDJ linked" and "exact position", and shows DROP as the drop is heard. If the lights are
   early or late on every drop, note by how much.

## Results

Not yet run on real hardware.
