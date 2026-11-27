// Pure geometry for the set-up pads. Used by index.html (global Pads) and by tests/js.
(function (root) {
  const clamp = (v, lo, hi) => Math.min(hi, Math.max(lo, v));

  // pixel offset along a pad side -> DMX value 0..max
  const toValue = (px, size, max) => clamp(Math.round((px / size) * max), 0, max);

  // corner is "tl", "tr", "bl" or "br"; top is tilt_min, left is pan_min
  function moveCorner(win, corner, pan, tilt) {
    const w = { ...win };
    if (corner[1] === "l") w.pan_min = clamp(pan, 0, w.pan_max - 1);
    else w.pan_max = clamp(pan, w.pan_min + 1, 255);
    if (corner[0] === "t") w.tilt_min = clamp(tilt, 0, w.tilt_max - 1);
    else w.tilt_max = clamp(tilt, w.tilt_min + 1, 255);
    return w;
  }

  const limitPoints = (w) => [
    [w.pan_min, w.tilt_min], [w.pan_max, w.tilt_min],
    [w.pan_max, w.tilt_max], [w.pan_min, w.tilt_max],
  ];

  // In a narrow box the handles overlap, so the one pressed may not be able to move. Leave the
  // side open until the drag shows which way the DJ wants to go.
  const NARROW = 24;

  const grab = (win, corner, pan, tilt) => ({
    corner, start: [pan, tilt],
    openPan: win.pan_max - win.pan_min <= NARROW,
    openTilt: win.tilt_max - win.tilt_min <= NARROW,
  });

  function dragCorner(win, held, pan, tilt) {
    const g = { ...held };
    let [v, h] = g.corner;
    if (g.openPan) {
      if (pan <= g.start[0] - 3 && win.pan_min > 0) { h = "l"; g.openPan = false; }
      else if (pan >= g.start[0] + 3 && win.pan_max < 255) { h = "r"; g.openPan = false; }
    }
    if (g.openTilt) {
      if (tilt <= g.start[1] - 3 && win.tilt_min > 0) { v = "t"; g.openTilt = false; }
      else if (tilt >= g.start[1] + 3 && win.tilt_max < 255) { v = "b"; g.openTilt = false; }
    }
    g.corner = v + h;
    const toPan = g.openPan ? (h === "l" ? win.pan_min : win.pan_max) : pan;
    const toTilt = g.openTilt ? (v === "t" ? win.tilt_min : win.tilt_max) : tilt;
    return { win: moveCorner(win, g.corner, toPan, toTilt), grab: g };
  }

  const api = { toValue, moveCorner, limitPoints, grab, dragCorner };
  if (typeof module !== "undefined" && module.exports) module.exports = api;
  else root.Pads = api;
})(this);
