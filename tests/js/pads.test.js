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
