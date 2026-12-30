# Dress rehearsal checklist

Work down the list. If something fails, write down what you saw and carry on, except where it says STOP.

## 1. Before any power

- [ ] Heads are fixed solidly with a safety chain or bond, and have room to swing
- [ ] Laser is fixed solidly and points at a blank wall, above head height, with nobody in front
- [ ] No mirrors, glass or shiny things where the laser points
- [ ] Laser's mains switch is within arm's reach the whole time
- [ ] DMX cables run from one light to the next in a chain, starting at the USB adapter
- [ ] Smoke machine is filled and away from anything hot, and you know if the room has smoke alarms

## 2. Each light's own modes (no computer needed)

Do this first. It proves each light works by itself. Leave the DMX cables unplugged.

**Heads.** MENU to `Shou`, ENTER, UP/DOWN to pick, ENTER. In Auto and sound modes they swing anywhere, so stand clear.

| Shows | What it does | Head 1 | Head 2 |
|---|---|---|---|
| `Red` | Red beam | [ ] | [ ] |
| `GrEE` | Green beam | [ ] | [ ] |
| `BluE` | Blue beam | [ ] | [ ] |
| `Whit` | White beam | [ ] | [ ] |
| `Auto` | Runs itself (`SPEd` 1 to 9 sets the speed) | [ ] | [ ] |
| `Sou1` | Sound mode 1 (`SEns` 0 to 100 sets sensitivity) | [ ] | [ ] |
| `Sou2` | Sound mode 2 | [ ] | [ ] |

- [ ] The remote does the same jobs, but only while `irC` is ON
- [ ] If a head points the wrong way or sticks: MENU to `rst`, Yes

**Laser.** Safe wall, nobody in front, hand on the mains switch. **It fires by itself in these modes** and the app can't
stop it. MENU to pick, UP/DOWN to change, ENTER.

| Shows | What it does | Works | Like it? |
|---|---|---|---|
| `Au01` to `Au04` | Four automatic shows | [ ] | |
| `So01` to `So04` | Four sound shows | [ ] | |
| `SE01` to `SE09` | How sensitive it is to sound | [ ] | |
| `CL01` | Single colour | [ ] | |
| `CL02` | Red and green | [ ] | |
| `CL03` | Listed in the manual as RGY | [ ] | |

**Old par.** We have no manual, so this is detective work. Take a photo of the switches first.
- [ ] All switches OFF: what does it do? __________
- [ ] Switch 10 ON by itself, if it has one: what does it do? __________
- [ ] Switch 9 ON by itself: what does it do? __________

**AIMKAPs.** Go through the menu using the booklet and write down what each one shows.
- [ ] AIMKAP 1: __________
- [ ] AIMKAP 2: __________

**Before moving on:** every light goes back to DMX mode in the next step. Any light left in Auto or a sound mode ignores the app.

## 3. Setting the channels

The order of the cables doesn't matter. The address on each light does.

**Heads (do each one)**
- [ ] MENU to `Shou`, ENTER, UP/DOWN to `d512`, ENTER
- [ ] MENU to `Addr`, ENTER, set **1** on Head 1 and **11** on Head 2, ENTER
- [ ] MENU to `irC`, ENTER, choose OFF, ENTER (stops a remote knocking them out)

**Laser**
- [ ] MENU until it shows an `A` and a number, UP/DOWN to `A021`, ENTER
- [ ] It still shows `A021` after switching off and on. If it shows `Au` or `So` it ignores the app

**Old par**
- [ ] Switches on the back: 1, 2, 3, 4 and 5 ON, all the others OFF (address 31)

**AIMKAPs (the booklet has the button steps)**
- [ ] AIMKAP 1: 7-channel DMX mode, address **51**
- [ ] AIMKAP 2: 7-channel DMX mode, address **61**

## 4. Start the app

- [ ] Open `DJ Lights REHEARSAL.exe` and give it up to a minute. It does not have the DROP, head movement, saved show or phone buttons yet, so skip those rows
- [ ] Top of the page says **Adapter connected**
- [ ] **Laser OFF** shows at the top, and no beam is coming out
- [ ] Under Tools, the laser's built-in mode is **Off**

## 5. Each light on its own

- [ ] **Test** on Head 1: only Head 1 blinks white
- [ ] **Test** on Head 2: only Head 2 blinks white
- [ ] **Test** on AIMKAP 1: only AIMKAP 1 blinks white
- [ ] **Test** on AIMKAP 2: only AIMKAP 2 blinks white
- [ ] Space bar: everything goes dark. Space again: they come back, but the laser stays off

Wrong light blinks: check its address. Nothing blinks: check its menu, then the cable before it.

## 6. Head limits (Set-up tab)

- [ ] Press Beam on, drag the corners to where the heads may point, then press Test limits
- [ ] Do it for both heads, press Done, and save the venue
- [ ] Beams never shine in people's eyes for long, or behind you

## 7. Sound to light

- [ ] Play a track with a big kick: all three bars jump
- [ ] AIMKAPs hit red on the kick
- [ ] Heads swap green and blue with vocals and hats
- [ ] Put Head 1 on Bass only and Head 2 on Treble only: they take turns
- [ ] Hits feel in time. If not, early or late? __________
- [ ] 30% glow between hits looks right. Too bright or too dark? __________
- [ ] Old par does its own thing with the music

## 8. Laser (safe wall, nobody in front, hand on its mains switch)

- [ ] Start with the size slider at **small**
- [ ] Laser switch ON: a shape appears. If not, open the Laser monitor under Tools. Does it say it is on? __________
- [ ] Set aim and size. Every bit of the shape is above head height
- [ ] Laser switch OFF: the beam stops straight away. **STOP using the laser if it doesn't**
- [ ] Laser ON, then Space bar: the beam stops. **STOP if it doesn't**
- [ ] Laser ON, then pull the DMX cable. It goes: off / stays on / does its own show (circle one)
- [ ] Laser ON, then close the app window. It goes: off / stays on / does its own show (circle one)
- [ ] Pattern check: tag each one Chilled, Normal, Big or Never use (15 to 20 minutes, and you can stop and carry on later)
- [ ] Tick Laser dance, then press Chilled, Normal and Big: the pattern changes each time

If it stays on or runs its own show with the cable out, the mains switch is your only real stop. Keep it within reach at the gig.

## 9. Go through every mode

Play music. Give each one a minute, and write down keep, change or bin.

| Mode | What you should see | Verdict |
|---|---|---|
| **Auto** | Lights hit with the music | |
| **Calm** | Soft, slow colour, old par off | |
| Bass only on all lights | Everything on the kick | |
| Mid only on all lights | Follows vocals and synths | |
| Treble only on all lights | Quick hits on hats and claps | |
| All three on all lights | Busy, colours swapping | |
| No sound picked | Steady glow | |
| Each sound has its own colour: OFF | Colours change with the beat | |
| **DROP** button | Everything white and big for eight bars, then back. Laser switch and strobe don't change | |
| Head movement: **Sweep** | Both heads side by side, left and right | |
| Head movement: **Fan** | Open and close like a book | |
| Head movement: **Circle** | Circles, opposite each other | |
| Head movement: **Cross** | Beams swap sides | |
| Head movement: **Figure 8** | Mirrored figures of eight | |
| Head movement: **Nod** | Up and down in turn | |
| Head movement: **Auto** | A new movement every eight bars, on the bar | |
| Colours follow the mood: ON | Soft colours in quiet parts, strong ones in loud parts | |
| Follow build-ups and drops: ON | Dim, building, then everything on. Needs VirtualDJ linked to be reliable | |

**Laser modes (same rules as step 8: safe wall, nobody in front, hand on the switch)**

| Mode | What you should see | Verdict |
|---|---|---|
| Beam: **Still** | Doesn't move sideways | |
| Beam: **Sweep** | Swings smoothly left and right | |
| Beam: **Fan** | Steps sideways on the beat | |
| **Laser dance** | Pulses, turns and changes pattern | |
| Patterns: **Chilled / Normal / Big** | Changes as you press | |
| Patterns: **Auto** | Picks by how loud the music is | |

**AIMKAP built-in modes (Tools tab, Channel explorer).** Pick AIMKAP 1, put channel 1 (dimmer) up full, then move
channel 6 (mode) to each value. Channel 7 changes the colour or speed. Press Release sliders when finished.

| Channel 6 at | What you should see | Verdict |
|---|---|---|
| 0 | Normal: the app is in charge | |
| 35 | Fixed colour, channel 7 picks it | |
| 85 | Colours fading into each other | |
| 135 | Pulsing | |
| 185 | Jumping between colours | |
| 235 | Its own sound mode | |

**Heads and laser built-in modes (Tools tab).** These ignore your limits: heads can point anywhere, and so can the laser. Empty room only.

| Mode | What you should see | Verdict |
|---|---|---|
| Heads: Random self-drive | Heads do their own thing | |
| Heads: Voice self-drive | Heads react to sound themselves | |
| Laser: Auto, programmes 1 to 4 | Laser's own show | |
| Laser: Sound, programmes 1 to 4 | Laser's own show, to the sound | |

- [ ] Space bar kills each built-in mode
- [ ] Both built-in modes set back to **Off** when finished

## 10. Strobe

- [ ] Nobody in the room is sensitive to flashing lights
- [ ] Tick Strobe allowed and hold the button: it flashes, and stops by itself after 3 seconds
- [ ] Untick Strobe allowed when finished

## 11. Blackouts and restarts

Music playing, lights running. Same laser rules as step 8: safe wall, nobody in front, hand on the mains switch.
Switch the laser on again before each test marked (L). In every one it must go off and **stay off until you switch it
back on**. If it doesn't, STOP using the laser.

**Blackout**

| Do this | What should happen | OK? |
|---|---|---|
| (L) Space bar | Everything dark straight away, laser off | [ ] |
| Space again | Lights come back, laser stays off | [ ] |
| (L) Click the Blackout button | Same as the Space bar | [ ] |
| Space while holding the strobe button | Strobe stops, everything dark | [ ] |
| Space during a Test blink | Blink stops, everything dark | [ ] |
| Leave it blacked out for a minute with music on | Nothing creeps back on | [ ] |

**Things going wrong**

| Do this | What should happen | OK? |
|---|---|---|
| (L) Close every browser tab showing the page, leave the black window open | Laser off within about 5 seconds, other lights carry on | [ ] |
| Open http://127.0.0.1:8765 again | Page comes back, laser still off | [ ] |
| (L) Pull the USB adapter out, wait 10 seconds, put it back | Lights come back by themselves, laser stays off | [ ] |
| (L) Crash the app on purpose (below) | It restarts by itself, lights come back, laser stays off | [ ] |
| Crash it during a blackout | It restarts and **stays blacked out**. Press Space to bring the lights back. Laser stays off | [ ] |

To crash it on purpose, open PowerShell from the Start menu, paste this and press Enter:

    Stop-Process -Force -Id (Get-NetTCPConnection -LocalPort 8765 -State Listen).OwningProcess

- [ ] How long were the lights gone? ______ seconds. What did they do meanwhile: dark / froze / own show (circle one)
- [ ] Don't crash it more than 5 times in a minute: it gives up on purpose

**Losing the music, the PC or a cable**

| Do this | What should happen | OK? |
|---|---|---|
| Laser ON (this is the one test where it should stay on). Cover the page with VirtualDJ full screen, or minimise it, for 10 minutes | It may switch off after about 5 minutes, because browsers slow down hidden pages. If so, keep the page visible | [ ] |
| Stop the music for a minute, then start it | Calm look, page says No sound, then lights follow again | [ ] |
| Close VirtualDJ mid-track, then open it and play | App keeps running, lights pick the music up again | [ ] |
| **Laser switch OFF first.** Put the PC to sleep for a minute, then wake it | Lights come back. Write down what they did while it slept: __________ | [ ] |
| **Laser switch OFF first.** Pull the DMX cable out of the adapter, wait 10 seconds, put it back | Lights carry on. Page won't warn you, because it only sees the USB end | [ ] |
| Pull the cable between two lights in the middle of the chain | Lights before the gap work, lights after it don't | [ ] |
| Open the app a second time while it's running | Just opens the page, no second copy | [ ] |

- [ ] Turn off sleep in Windows' power settings, so it can't happen at a gig

**After a crash** your live choices come back by themselves. The laser, laser beam movement, Strobe allowed and the phone
remote always come back off. **After closing and opening the app** everything live starts from normal.

- [ ] Pick Fan and Follow build-ups, crash the app: both are still picked, laser and strobe are off

**Full restarts**

| Do this | What should happen | OK? |
|---|---|---|
| Press Ctrl+C in the black window, then open the app again | Lights go out, then come back, laser off | [ ] |
| Restart the PC, then open the app | Venue, limits, sound choices and colours are still saved, laser off | [ ] |
| **Laser switch OFF first.** Turn the lights off at the wall, then on | Heads reset themselves, then follow the app again. Laser still shows `A021` | [ ] |

**If the power trips or a DMX cable comes out at a gig:** switch the laser off in the app before you put it right. The app
can't tell that the laser lost power or signal, so if its switch is still on, it could fire as soon as it's back.

**Phone remote (Set-up tab)**

- [ ] PC and phone on the same Wi-Fi (your own, not the venue's), or the PC on your phone's hotspot
- [ ] Switch on. If Windows asks about the firewall, allow **private networks**
- [ ] Scan the code: the remote opens. If it doesn't, try the other addresses
- [ ] Blackout, DROP, movement and colours work from the phone
- [ ] (L) The phone can switch the laser off, and has no button to switch it on
- [ ] Turn the phone's Wi-Fi off: the show carries on

**Saved shows (needs VirtualDJ linked and a scanned track)**

- [ ] Play a scanned track, press Record, use DROP and the movement buttons, press Stop recording
- [ ] Play the track again: the lights do the same things in the same places
- [ ] Change a time in the list, or delete one, and play it again

## 12. With smoke

- [ ] Beams show up well, and the room isn't so thick you can't see
- [ ] Look at the laser from the side only, never into it
- [ ] Walk where the crowd will be, with the laser OFF, and check that no beam path crosses head height

## 13. Full run

- [ ] Play a proper set for at least 30 minutes without touching anything
- [ ] Nothing freezes, flickers or gets stuck
- [ ] Optional: link VirtualDJ, tick Follow build-ups and drops, and see if DROP lands on the drop

## Before there is a crowd

- [ ] Something solid blocks the lower part of the laser's beam
- [ ] Laser's mains switch is within your reach from the decks
- [ ] Laser aim checked again in the real room, and patterns re-checked if it moved

## Notes

What went wrong, what looked good, what to change:

