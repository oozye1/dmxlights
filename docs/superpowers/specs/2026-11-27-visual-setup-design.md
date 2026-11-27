# Visual set-up and save (short design, approved by the DJ)

## Intent
Setting limits with one slider and one button per edge works badly: the DJ cannot see the window they are making.
The saved venue ended up with tilt 0 to 255, which is no limit. Replace it with pictures the DJ can drag, and a
save that is obvious.

## Approaches
- **Drag pad (picked).** Pan and tilt are a point on a picture, so show them as one.
- Tidier sliders. Less work, but still hides the shape of the window.

## What the page does
- **Head pad** (pan across, tilt down, both 0 to 255): head selector, Beam on, a draggable dot that moves the
  selected head live, and a box with draggable corners that sets the movement window (shared by both heads).
  Heads never leave the box in normal running. Invert pan and tilt stay as tick-boxes.
- **Test limits:** walks the selected head's beam round the four corners of the box.
- **Done:** releases manual control and hands the heads back to the music.
- **Laser pad:** drag a cross to set h_pos and v_pos (0 to 127), a size slider and a shape stepper. Changes apply
  as they are made. It never turns the laser on.
- **Venues:** name, Save, a visible "Saved" or error message, and a list to load from, refreshed after saving.
- Mouse and touch both work.

The old edge buttons, set-up sliders and "Apply laser set-up" button are removed.

## Constraints
- All existing safety rules stand. Every light value still passes through the output stage.
- The window is validated by the server (0 to 255, min below max) and saved to the active venue as it changes.
- While a head is under manual control the dot may be dragged outside the box (that is how the box gets widened),
  as the sliders allow today.
- Plain HTML, CSS and JavaScript in the existing page. No new dependencies.

## Non-goals
Laser dance mode (separate design, built after this). A separate window per head.

## Left to the builder
Pad styling and Test limits timing.
