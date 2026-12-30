"""Local control page and JSON API. Listens on 127.0.0.1 only."""
from __future__ import annotations

import dataclasses
import re
import threading
import time
from pathlib import Path
from typing import Callable

from fastapi import FastAPI, HTTPException
from fastapi.responses import HTMLResponse, Response
from starlette.middleware.trustedhost import TrustedHostMiddleware
from pydantic import BaseModel

from ..audio import AudioChoice
from ..bands import BandChoice
from ..control import ControlState
from ..patch import Patch
from ..patterns import PATTERN_COUNT, PatternMarks
from ..phone import PhoneRemote
from ..shows import Desk
from ..venue import HeadConfig, MovementWindow, VenueError, VenueStore, load_venue, save_venue

DEFAULT_HOST = "127.0.0.1"
STATIC_DIR = Path(__file__).parent / "static"
_NAME_RE = re.compile(r"^[A-Za-z0-9 _-]{1,40}$")


class OnBody(BaseModel):
    on: bool


class ModeBody(BaseModel):
    mode: str


class ExplorerBody(BaseModel):
    fixture: str
    channel: str
    value: int


class WindowBody(BaseModel):
    pan_min: int
    pan_max: int
    tilt_min: int
    tilt_max: int


class InvertBody(BaseModel):
    fixture: str
    pan: bool | None = None
    tilt: bool | None = None


class LaserBody(BaseModel):
    pattern: int | None = None
    size: int | None = None
    colour: int | None = None
    rotation: int | None = None
    h_flip: int | None = None
    v_flip: int | None = None
    h_pos: int | None = None
    v_pos: int | None = None
    dots_lines: int | None = None


class DeviceBody(BaseModel):
    device: str | None = None


class FixtureBody(BaseModel):
    fixture: str
    on: bool


class FixtureNameBody(BaseModel):
    fixture: str


class SweepBody(BaseModel):
    mode: str | None = None


class BuiltinBody(BaseModel):
    device: str
    mode: str | None = None
    programme: int = 0
    confirm: bool = False


class BandsBody(BaseModel):
    fixture: str
    bands: list[str]


class ColourBody(BaseModel):
    band: str
    colour: str


class CheckBody(BaseModel):
    pattern: int | None = None


class MarkBody(BaseModel):
    pattern: int
    ok: bool | None = None
    mood: str = "normal"


class CueBody(BaseModel):
    title: str  # the track the page was showing: never edit another one's show
    index: int
    at: float | None = None


class NameBody(BaseModel):
    name: str


def create_app(
    control: ControlState,
    store: VenueStore,
    patch: Patch,
    venues_dir: Path,
    status: Callable[[], dict],
    audio: AudioChoice | None = None,
    monitor: Callable[[], dict] | None = None,
    levels: Callable[[], dict] | None = None,
    patterns: PatternMarks | None = None,
    bands: BandChoice | None = None,
    desk: Desk | None = None,
    phone: PhoneRemote | None = None,
) -> FastAPI:
    app = FastAPI(title="dmxlights")
    # blocks DNS-rebinding: a website cannot reach this API under its own hostname
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=["127.0.0.1", "localhost"])
    venues_dir = Path(venues_dir)
    band_choice = bands if bands is not None else BandChoice()
    marks = patterns if patterns is not None else PatternMarks()
    desk = desk if desk is not None else Desk(control)
    venue_lock = threading.Lock()  # held across every read-modify-write of the active venue

    def press(action: str, value=None) -> bool:
        try:
            return desk.press(action, value)
        except ValueError as e:
            raise HTTPException(400, str(e)) from None

    def fixture_or_404(name: str):
        try:
            return patch.fixture(name)
        except KeyError:
            raise HTTPException(404, f"unknown fixture {name!r}") from None

    def head_or_error(name: str):
        pf = fixture_or_404(name)
        if pf.profile.kind != "head":
            raise HTTPException(400, f"{name} is not a moving head")
        return pf

    def venue_path(name: str) -> Path:
        if not _NAME_RE.match(name):
            raise HTTPException(400, "venue names: letters, digits, space, _ and - only (max 40)")
        return venues_dir / f"{name}.json"

    def update_store(cfg) -> None:
        try:
            store.update(cfg)
        except VenueError as e:
            raise HTTPException(400, str(e)) from None

    # -- page + state ----------------------------------------------------------
    @app.get("/", response_class=HTMLResponse)
    def index() -> str:
        return (STATIC_DIR / "index.html").read_text(encoding="utf-8")

    @app.get("/pads.js")
    def pads_js() -> Response:
        return Response((STATIC_DIR / "pads.js").read_text(encoding="utf-8"), media_type="text/javascript")

    @app.get("/api/state")
    def state() -> dict:
        control.touch(time.monotonic())
        st = status()
        return {
            **control.snapshot(),
            "venue": dataclasses.asdict(store.get()),
            "audio": st.get("audio"),
            "track": st.get("track"),
            "link": st.get("link"),
            "strobe_wait": control.strobe_wait(time.monotonic()),
            "adapter": bool(st.get("adapter")),
            "simulated": bool(st.get("simulated")),
            "adapter_reconnects": st.get("adapter_reconnects", 0),
            "warning": st.get("warning") or store.warning,
            "overrides": control.overrides(),
            "bands": band_choice.get(),
            "band_colours": band_choice.colours(),
            "coloured": band_choice.coloured,
            "shows": desk.state(),
            "phone": phone.state() if phone else {"on": False, "pin": "", "links": []},
            "patterns": {"count": PATTERN_COUNT, "ok": sorted(marks.ok), "bad": sorted(marks.bad), "moods": marks.moods()},
            "fixtures": [
                {"name": f.name, "kind": f.profile.kind, "address": f.address, "channels": list(f.profile.channels)}
                for f in patch.fixtures
            ],
        }

    @app.get("/api/levels")
    def audio_levels() -> dict:
        """Small and fast, for the audio bars. Not a sign of life: only /api/state keeps the laser armed."""
        return levels() if levels else {"audio": None, "beats": 0, "section": None, "lights": {}}

    @app.get("/api/laser/monitor")
    def laser_monitor() -> dict:
        """Read-only: the laser channels being sent now, in the manual's words."""
        if monitor is None:
            raise HTTPException(404, "laser monitor is not available")
        return monitor()

    # -- live switches ---------------------------------------------------------
    @app.post("/api/laser")
    def laser(body: OnBody) -> dict:
        control.touch(time.monotonic())
        control.set_laser(body.on)
        return control.snapshot()

    @app.post("/api/blackout")
    def blackout(body: OnBody) -> dict:
        control.engage_blackout() if body.on else control.release_blackout()
        return control.snapshot()

    @app.post("/api/mode")
    def mode(body: ModeBody) -> dict:
        press("mode", body.mode)
        return control.snapshot()

    @app.post("/api/strobe")
    def strobe(body: OnBody) -> dict:
        control.set_strobe(body.on)
        return control.snapshot()

    @app.post("/api/dance")
    def dance(body: OnBody) -> dict:
        control.set_dance(body.on)
        return control.snapshot()

    @app.post("/api/bands")
    def bands_set(body: BandsBody) -> dict:
        fixture_or_404(body.fixture)
        try:
            band_choice.set(body.fixture, body.bands)
        except ValueError as e:
            raise HTTPException(400, str(e)) from None
        return {"bands": band_choice.get()}

    @app.post("/api/bands/colour")
    def band_colour(body: ColourBody) -> dict:
        try:
            band_choice.set_colour(body.band, body.colour)
        except ValueError as e:
            raise HTTPException(400, str(e)) from None
        return {"colours": band_choice.colours()}

    @app.post("/api/bands/coloured")
    def bands_coloured(body: OnBody) -> dict:
        band_choice.set_coloured(body.on)
        return {"coloured": band_choice.coloured}

    @app.post("/api/mood")
    def mood(body: SweepBody) -> dict:
        press("mood", body.mode)
        return control.snapshot()

    @app.post("/api/move")
    def move(body: SweepBody) -> dict:
        press("move", body.mode)
        return control.snapshot()

    @app.post("/api/mood-colours")
    def mood_colours(body: OnBody) -> dict:
        press("mood_colours", body.on)
        return control.snapshot()

    @app.post("/api/drop")
    def drop() -> dict:
        if not press("drop"):
            raise HTTPException(409, "DROP needs Auto, no blackout, and 2 seconds between presses")
        return {"ok": True}

    # -- saved shows -----------------------------------------------------------
    @app.post("/api/shows/record")
    def shows_record(body: OnBody) -> dict:
        if body.on and desk.place() is None:
            raise HTTPException(409, "recording needs VirtualDJ linked and a scanned track playing")
        desk.shows.recording = body.on
        return desk.state()

    @app.post("/api/shows/play")
    def shows_play(body: OnBody) -> dict:
        desk.shows.set_play(body.on)
        return desk.state()

    def shown_track(title: str) -> str:
        place = desk.place()
        if place is None or place.title != title:
            raise HTTPException(409, "the track has changed")
        return place.key

    @app.post("/api/shows/cue")
    def shows_cue(body: CueBody) -> dict:
        try:
            desk.shows.move_cue(shown_track(body.title), body.index, body.at)
        except ValueError as e:
            raise HTTPException(400, str(e)) from None
        return desk.state()

    @app.post("/api/shows/clear")
    def shows_clear(body: NameBody) -> dict:
        desk.shows.clear(shown_track(body.name))
        return desk.state()

    # -- phone remote ----------------------------------------------------------
    @app.post("/api/phone")
    def phone_switch(body: OnBody) -> dict:
        if phone is None:
            raise HTTPException(404, "the phone remote is not available")
        try:
            phone.start() if body.on else phone.stop()
        except OSError as e:
            raise HTTPException(409, str(e)) from None
        return phone.state()

    @app.get("/api/phone/qr")
    def phone_qr(index: int = 0) -> Response:
        svg = phone.qr(index) if phone else None
        if svg is None:
            raise HTTPException(404, "the phone remote is off")
        return Response(svg, media_type="image/svg+xml", headers={"Cache-Control": "no-store"})

    @app.post("/api/drops")
    def drops(body: OnBody) -> dict:
        control.set_drops(body.on)
        return control.snapshot()

    @app.post("/api/fixture")
    def fixture_switch(body: FixtureBody) -> dict:
        if fixture_or_404(body.fixture).profile.kind == "laser":
            raise HTTPException(400, "the laser has its own switch")
        control.set_fixture(body.fixture, body.on)
        return control.snapshot()

    @app.post("/api/strobe/fire")
    def strobe_fire(body: OnBody) -> dict:
        now = time.monotonic()
        if not body.on:
            control.stop_strobe(now)
        elif not control.fire_strobe(now):
            raise HTTPException(409, "strobe is not allowed yet")
        return {"wait": control.strobe_wait(now)}

    @app.post("/api/fixture/test")
    def fixture_test(body: FixtureNameBody) -> dict:
        if fixture_or_404(body.fixture).profile.kind not in ("head", "par"):
            raise HTTPException(400, f"{body.fixture} cannot be tested from here")
        if not control.test_light(body.fixture, time.monotonic()):
            raise HTTPException(409, "switch the light on and release blackout first")
        return {"ok": True}

    @app.post("/api/fixture/strobe")
    def fixture_strobe(body: FixtureBody) -> dict:
        if "strobe" not in fixture_or_404(body.fixture).profile.channels:
            raise HTTPException(400, f"{body.fixture} has no strobe channel")
        control.set_light_strobe(body.fixture, body.on)
        return control.snapshot()

    @app.post("/api/sweep")
    def sweep(body: SweepBody) -> dict:
        try:
            control.set_sweep(body.mode)
        except ValueError as e:
            raise HTTPException(400, str(e)) from None
        return control.snapshot()

    @app.post("/api/patterns/check")
    def patterns_check(body: CheckBody) -> dict:
        if body.pattern is not None and not 0 <= body.pattern < PATTERN_COUNT:
            raise HTTPException(400, f"pattern must be 0-{PATTERN_COUNT - 1}")
        if not control.check_pattern(body.pattern, time.monotonic()):
            raise HTTPException(409, "switch the laser on first, aimed at a safe wall")
        return control.snapshot()

    @app.post("/api/patterns/mark")
    def patterns_mark(body: MarkBody) -> dict:
        if body.ok and control.snapshot()["checking"] != body.pattern:
            raise HTTPException(409, "a pattern can only be passed while it is showing")
        try:
            marks.mark(body.pattern, body.ok, body.mood)
        except ValueError as e:
            raise HTTPException(400, str(e)) from None
        except OSError as e:
            raise HTTPException(500, f"not saved: {e}") from None
        return {"ok": True}

    @app.post("/api/patterns/clear")
    def patterns_clear() -> dict:
        try:
            marks.clear()
        except OSError as e:
            raise HTTPException(500, f"not saved: {e}") from None
        return {"ok": True}

    @app.post("/api/builtin")
    def builtin(body: BuiltinBody) -> dict:
        if body.mode is not None and not body.confirm:
            raise HTTPException(400, "tick the warning box first: these modes ignore the movement limits")
        try:
            control.set_builtin(body.device, body.mode, body.programme)
        except ValueError as e:
            raise HTTPException(400, str(e)) from None
        return control.snapshot()

    # -- audio source ----------------------------------------------------------
    @app.get("/api/audio/devices")
    def audio_devices() -> dict:
        if audio is None:
            return {"devices": [], "selected": None}
        return {"devices": audio.devices(), "selected": audio.selected}

    @app.post("/api/audio/device")
    def audio_device(body: DeviceBody) -> dict:
        if audio is None:
            raise HTTPException(404, "audio selection is not available")
        try:
            audio.select(body.device)
        except ValueError as e:
            raise HTTPException(400, str(e)) from None
        return {"selected": audio.selected}

    # -- channel explorer ------------------------------------------------------
    @app.post("/api/explorer")
    def explorer(body: ExplorerBody) -> dict:
        pf = fixture_or_404(body.fixture)
        if pf.profile.kind == "laser":
            raise HTTPException(403, "the laser cannot be driven from the explorer")
        if body.fixture in control.off:
            raise HTTPException(409, f"{body.fixture} is switched off: switch it on first")
        if body.channel not in pf.profile.channels:
            raise HTTPException(404, f"unknown channel {body.channel!r}")
        if body.channel == "strobe" and not control.strobe_enabled:
            raise HTTPException(403, "enable strobe first (photosensitivity)")
        if body.channel == "strobe" and body.fixture in control.no_strobe:
            raise HTTPException(409, f"strobe is switched off for {body.fixture}")
        control.set_override(body.fixture, body.channel, body.value)
        return {"ok": True}

    @app.post("/api/explorer/clear")
    def explorer_clear() -> dict:
        control.clear_overrides()
        return {"ok": True}

    # -- venue set-up ----------------------------------------------------------
    @app.post("/api/venue/window")
    def venue_window(body: WindowBody) -> dict:
        window = MovementWindow(**body.model_dump())
        with venue_lock:
            update_store(dataclasses.replace(store.get(), window=window))
        return {"window": dataclasses.asdict(window)}

    @app.post("/api/venue/invert")
    def venue_invert(body: InvertBody) -> dict:
        head_or_error(body.fixture)
        with venue_lock:
            venue = store.get()
            heads = dict(venue.heads)
            cur = heads.get(body.fixture, HeadConfig())
            heads[body.fixture] = HeadConfig(
                invert_pan=cur.invert_pan if body.pan is None else body.pan,
                invert_tilt=cur.invert_tilt if body.tilt is None else body.tilt,
            )
            update_store(dataclasses.replace(venue, heads=heads))
        return {"ok": True}

    @app.post("/api/venue/laser")
    def venue_laser(body: LaserBody) -> dict:
        changes = {k: v for k, v in body.model_dump().items() if v is not None}
        with venue_lock:
            venue = store.get()
            update_store(dataclasses.replace(venue, laser=dataclasses.replace(venue.laser, **changes)))
        return {"ok": True}

    # -- saved venues ----------------------------------------------------------
    @app.get("/api/venues")
    def venues() -> dict:
        return {"venues": sorted(p.stem for p in venues_dir.glob("*.json"))}

    @app.post("/api/venues/save")
    def venues_save(body: NameBody) -> dict:
        path = venue_path(body.name)
        venues_dir.mkdir(parents=True, exist_ok=True)
        try:
            save_venue(path, dataclasses.replace(store.get(), name=body.name))
        except VenueError as e:
            raise HTTPException(400, str(e)) from None
        return {"ok": True}

    @app.post("/api/venues/load")
    def venues_load(body: NameBody) -> dict:
        path = venue_path(body.name)
        if not path.exists():
            raise HTTPException(404, f"no venue named {body.name!r}")
        try:
            cfg = load_venue(path)
        except VenueError as e:
            raise HTTPException(400, str(e)) from None
        control.reset_laser()  # another venue is another aim: never swing a live beam there
        with venue_lock:
            update_store(cfg)
        control.clear_overrides()
        return {"ok": True}

    return app


def serve(app: FastAPI, port: int = 8765) -> None:
    import uvicorn

    uvicorn.run(app, host=DEFAULT_HOST, port=port, log_level="warning")
