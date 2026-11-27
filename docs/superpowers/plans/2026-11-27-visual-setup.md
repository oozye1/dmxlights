# Visual Set-up and Save Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Replace the edge-by-edge set-up with draggable head and laser pads and an obvious venue save.

**Architecture:** One new "set the whole window" API replaces the edge API. Pad geometry lives in a small pure
script, `pads.js`; the existing `index.html` draws the pads and calls the API.

**Tech Stack:** Python, FastAPI, pytest; plain HTML/CSS/JavaScript; `node --test` for `pads.js` (no packages).

**Spec:** `docs/superpowers/specs/2026-11-27-visual-setup-design.md`

## Global Constraints
- No new dependencies. Every light value still passes through `OutputStage`; `stage.py`, `engine.py`, `control.py` do not change.
- Head values 0 to 255; window needs `pan_min < pan_max` and `tilt_min < tilt_max`.
- Laser `h_pos`, `v_pos` 0 to 127; `size` 0 to 63. Nothing in the set-up turns the laser on.
- Mouse and touch both work.
- `app.run` data in `data/` is the DJ's: tests use `tmp_path` only.

## Review Focus
- A box corner dragged past the opposite corner or off the pad: stays ordered, in range, at least 1 wide (Task 2).
- Two venue changes arriving together (laser drag plus invert tick): neither is lost (Task 1).
- The 1-second state poll during a drag: the dragged item does not jump back (Task 3, browser check).
- Connection lost or a save refused: a visible message, Test limits stops, no false "Saved" (Task 4, browser check).
- No window yet: a dashed suggested box is shown and nothing is saved until the DJ drags it (Task 3, browser check).

---

### Task 1: Whole-window API

**Files:** Modify `src/dmxlights/web/app.py`, `tests/test_web.py`

**Interfaces:**
- Produces: `POST /api/venue/window` with `{pan_min, pan_max, tilt_min, tilt_max}` (ints) returning `{"window": {...}}`; 400 when invalid.
- Removes: the `edge`/`fixture` body, `centre`, `edges`, `seed_edges`.

- [ ] **Step 1:** Delete `_edge` and the six `test_window_*`, `test_zero_range_*`, `test_centre_*` tests. Add:

```python
WIN = {"pan_min": 70, "pan_max": 180, "tilt_min": 40, "tilt_max": 90}

def test_window_set_whole_and_persisted(env):
    _, store, _, c = env
    r = c.post("/api/venue/window", json=WIN)
    assert r.status_code == 200 and r.json()["window"] == WIN
    assert store.get().window == MovementWindow(70, 180, 40, 90)

@pytest.mark.parametrize("bad", [{"pan_min": 180}, {"pan_max": 256}, {"tilt_min": -1}, {"tilt_min": 90}])
def test_window_invalid_rejected_and_old_kept(env, bad):
    _, store, _, c = env
    store.update(CLUB)
    assert c.post("/api/venue/window", json={**WIN, **bad}).status_code == 400
    assert store.get().window == CLUB.window

def test_window_does_not_arm_laser_or_touch_overrides(env):
    control, _, _, c = env
    control.set_override("head1", "pan", 5)
    c.post("/api/venue/window", json=WIN)
    assert control.laser_on is False and control.overrides() == {"head1": {"pan": 5}}

def test_concurrent_venue_changes_are_not_lost(env, monkeypatch):
    _, store, _, c = env
    real = store.update
    def slow(cfg):
        time.sleep(0.05)
        real(cfg)
    monkeypatch.setattr(store, "update", slow)
    calls = [("/api/venue/window", WIN), ("/api/venue/laser", {"h_pos": 90}),
             ("/api/venue/invert", {"fixture": "head2", "pan": True})]
    threads = [threading.Thread(target=c.post, args=(u,), kwargs={"json": b}) for u, b in calls]
    for t in threads: t.start()
    for t in threads: t.join()
    v = store.get()
    assert v.window is not None and v.laser.h_pos == 90 and v.heads["head2"].invert_pan
```

- [ ] **Step 2:** Run `python -m pytest tests/test_web.py -q`; expect the new tests to FAIL.
- [ ] **Step 3:** Implement. `WindowBody` has four ints. One `threading.Lock` in `create_app` covers every read-modify-write of the venue (window, invert, laser, load).
- [ ] **Step 4:** Run `python -m pytest -q`; expect PASS.
- [ ] **Step 5:** Commit `feat: set movement window in one call`.

### Task 2: Pad geometry

**Files:** Create `src/dmxlights/web/static/pads.js`, `tests/js/pads.test.js`; modify `app.py`, `tests/test_web.py`

**Interfaces:**
- Produces (global `Pads` in the browser, `module.exports` in Node):
  - `toValue(px, size, max) -> int` clamped to 0..max
  - `moveCorner(win, corner, pan, tilt) -> win` with `corner` one of `"tl","tr","bl","br"`; top is `tilt_min`, left is `pan_min`; the dragged edge stops 1 short of the opposite edge
  - `limitPoints(win) -> [[pan, tilt] x4]` in order tl, tr, br, bl
- `GET /pads.js` serves the file as `text/javascript`.

- [ ] **Step 1:** Write tests:

```js
const test = require("node:test"), assert = require("node:assert");
const P = require("../../src/dmxlights/web/static/pads.js");
const w = { pan_min: 60, pan_max: 200, tilt_min: 50, tilt_max: 150 };
test("toValue clamps", () => { assert.equal(P.toValue(-5, 300, 255), 0); assert.equal(P.toValue(999, 300, 255), 255); assert.equal(P.toValue(150, 300, 127), 64); });
test("corner past opposite stays ordered", () => assert.deepEqual(P.moveCorner(w, "tl", 250, 200), { ...w, pan_min: 199, tilt_min: 149 }));
test("br past opposite stays ordered", () => assert.deepEqual(P.moveCorner(w, "br", 0, 0), { ...w, pan_max: 61, tilt_max: 51 }));
test("corner off pad is clamped", () => assert.deepEqual(P.moveCorner(w, "br", 400, 400), { ...w, pan_max: 255, tilt_max: 255 }));
test("limit points order", () => assert.deepEqual(P.limitPoints(w), [[60,50],[200,50],[200,150],[60,150]]));
```

and in `test_web.py`: `GET /pads.js` is 200, content type starts `text/javascript`, body contains `moveCorner`.
- [ ] **Step 2:** Run `node --test tests/js/pads.test.js` and pytest; expect FAIL.
- [ ] **Step 3:** Implement the script and route.
- [ ] **Step 4:** Run both; expect PASS.
- [ ] **Step 5:** Commit `feat: pad geometry`.

### Task 3: Head pad

**Files:** Modify `src/dmxlights/web/static/index.html`, `tests/test_web.py`

**Interfaces:** Consumes `Pads`, Task 1 API, existing `/api/explorer`, `/api/explorer/clear`, `/api/venue/invert`.

- [ ] **Step 1:** Add a test: the index contains `id="headPad"`, `id="testLimits"`, `id="done"` and no `data-edge`.
- [ ] **Step 2:** Run; expect FAIL.
- [ ] **Step 3:** Replace the "movement window" section. Behaviour:
  - 0..255 pad, `touch-action: none`, pointer events with pointer capture.
  - Head selector, Beam on (dimmer 120, white 255, pan/tilt at the dot), draggable dot (throttled 80 ms overrides for both pan and tilt; may leave the box).
  - Box with four corner handles (finger sized, at least 28 px); posts the window on release. No window: dashed box 64..192 on both axes.
  - The poll never redraws the item being dragged, nor the box while its save is in flight.
  - Test limits: Beam on, then each of `limitPoints` for 1500 ms. Stops on any drag, Done, head change, or failed request.
  - Done: stop the test, `/api/explorer/clear`. Invert tick-boxes stay.
- [ ] **Step 4:** Run `python -m pytest -q`; expect PASS.
- [ ] **Step 5:** In a browser against a spare instance (`--port 8766`, fake data folder, never alongside the live app on the same adapter): check drag, both corners crossing, a drag released outside the pad, and the three Review Focus browser items for this task. Record the result.
- [ ] **Step 6:** Commit `feat: draggable head pad`.

### Task 4: Laser pad and venue save

**Files:** Modify `index.html`, `tests/test_web.py`, `docs/gig-checklist.md`

- [ ] **Step 1:** Add a test: the index contains `id="laserPad"`, `id="laserSize"`, `id="shapePrev"`, `id="shapeNext"`, `id="saveMsg"` and no `laserApply`.
- [ ] **Step 2:** Run; expect FAIL.
- [ ] **Step 3:** Implement:
  - 0..127 pad for `h_pos`/`v_pos`, size slider 0..63, shape stepper changing `pattern` by 5 within 0..255.
  - `colour`, `rotation`, `h_flip`, `v_flip`, `dots_lines` remain as number fields under "More settings".
  - All apply as changed (throttled 100 ms) via `/api/venue/laser`; refusal shows a message. No call to `/api/laser` from this section.
  - Venue Save shows `Saved ✓` only after a 200, otherwise the error; list refreshes and selects the saved name. Load redraws both pads.
- [ ] **Step 4:** Run `python -m pytest -q` and `node --test tests/js/pads.test.js`; expect PASS.
- [ ] **Step 5:** Browser check as in Task 3: laser drag and fields, save with an empty name, save, load, and stopping the spare instance mid-edit.
- [ ] **Step 6:** Reword gig-checklist step 5 to use the pad and Test limits. Commit `feat: laser pad and visible venue save`.
