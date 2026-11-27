const test = require("node:test"), assert = require("node:assert");
const P = require("../../src/dmxlights/web/static/pads.js");
const w = { pan_min: 60, pan_max: 200, tilt_min: 50, tilt_max: 150 };

test("toValue clamps", () => {
  assert.equal(P.toValue(-5, 300, 255), 0);
  assert.equal(P.toValue(999, 300, 255), 255);
  assert.equal(P.toValue(150, 300, 127), 64);
});
test("corner past opposite stays ordered", () =>
  assert.deepEqual(P.moveCorner(w, "tl", 250, 200), { ...w, pan_min: 199, tilt_min: 149 }));
test("br past opposite stays ordered", () =>
  assert.deepEqual(P.moveCorner(w, "br", 0, 0), { ...w, pan_max: 61, tilt_max: 51 }));
test("corner off pad is clamped", () =>
  assert.deepEqual(P.moveCorner(w, "br", 400, 400), { ...w, pan_max: 255, tilt_max: 255 }));
test("limit points order", () =>
  assert.deepEqual(P.limitPoints(w), [[60, 50], [200, 50], [200, 150], [60, 150]]));

const far = { pan_min: 254, pan_max: 255, tilt_min: 254, tilt_max: 255 };
test("collapsed box at the far edge widens from whichever handle is on top", () => {
  for (const corner of ["tl", "tr", "bl", "br"]) {
    const r = P.dragCorner(far, P.grab(far, corner, 255, 255), 100, 90);
    assert.deepEqual(r.win, { ...far, pan_min: 100, tilt_min: 90 }, corner);
  }
});
test("narrow box in the middle widens the way it is dragged, then stays on that side", () => {
  const n = { pan_min: 100, pan_max: 110, tilt_min: 100, tilt_max: 110 };
  const a = P.dragCorner(n, P.grab(n, "tl", 105, 105), 150, 150);
  assert.deepEqual(a.win, { ...n, pan_max: 150, tilt_max: 150 });
  const b = P.dragCorner(a.win, a.grab, 10, 10);
  assert.deepEqual(b.win, { ...n, pan_max: 101, tilt_max: 101 });
});
test("a tiny wobble on a narrow box changes nothing", () => {
  assert.deepEqual(P.dragCorner(far, P.grab(far, "br", 255, 255), 254, 253).win, far);
});
test("wide box keeps the grabbed corner", () => {
  assert.deepEqual(P.dragCorner(w, P.grab(w, "br", 200, 150), 0, 0).win, { ...w, pan_max: 61, tilt_max: 51 });
});
