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

  const api = { toValue, moveCorner, limitPoints };
  if (typeof module !== "undefined" && module.exports) module.exports = api;
  else root.Pads = api;
})(this);
