# Laser dance mode (short design)

## Intent
With the laser on, the DJ sees one still shape. Make it move and react to the music, without letting the app lose
control of where it points.

## Goals, non-goals, anti-goals
- Goal: patterns, colours, rotation, flips and size change with the music.
- Non-goal: the laser's built-in Auto and Sound programmes.
- Anti-goal: anything that turns the laser on without the laser switch, or moves its aim point.

## Approaches
- **A. App-driven dance (picked by the DJ).** Lively, and the aim point stays fixed. Needs code and tuning.
- **B. Built-in Auto/Sound modes.** Quick, but the app cannot limit where the beams go.
- **C. Both.** Most choice, with B's risk while it is selected.

## Behaviour (author's proposal)
A **Dance** toggle on the control page, off at every start and never saved. Off means today's still shape.

| Channel | Dance on, music playing |
|---|---|
| mode | unchanged: 96 (manual) when the laser is on, otherwise 0 |
| h_pos, v_pos | the venue set-up values, never animated |
| pattern | next one from a fixed built-in spread, every 8 beats |
| colour | next one within 0 to 127, every 4 beats |
| rotation | angle sweeps within 0 to 127, faster with more mid |
| h_flip, v_flip | sweep within 0 to 127, driven by high |
| size | jumps on each beat between the set-up size and a smaller shape; never larger than the set-up size |
| dots_lines | venue set-up value |

This assumes a higher size value means a larger shape. The manual does not say, so check it on the wall first.
If it is the other way round, the cap is reversed.

Calm mode: slow rotation only. No audio: the still set-up shape.

## Safety
- Replaces the earlier rule "the audio logic never touches any laser channel": audio may now change the
  channels above, never mode, position, or whether the laser is on.
- All limits are enforced in the output stage, where every light value already passes.
- Laser switch, blackout, page-loss, reconnect and exit behaviour are unchanged.
- Rotating and flipping can cover more area than a still shape. Test every pattern on a safe wall, beams well above
  head height, hand on the power switch, before using it at a gig.

## Left to the builder
Sweep speeds and the exact pattern and colour values, tuned on the real laser.

## Status
Approved and built on 2026-11-27. Not yet tested on the real laser.
