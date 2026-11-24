"""Local control page and JSON API. Listens on 127.0.0.1 only."""
from __future__ import annotations

import dataclasses
import re
import time
from pathlib import Path
from typing import Callable, Literal

from fastapi import FastAPI, HTTPException
from fastapi.responses import HTMLResponse
from starlette.middleware.trustedhost import TrustedHostMiddleware
from pydantic import BaseModel

from ..control import ControlState
from ..patch import Patch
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
    edge: Literal["left", "right", "top", "bottom", "centre"]
    fixture: str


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


class NameBody(BaseModel):
    name: str


def create_app(
    control: ControlState,
    store: VenueStore,
    patch: Patch,
    venues_dir: Path,
    status: Callable[[], dict],
) -> FastAPI:
    app = FastAPI(title="dmxlights")
    # blocks DNS-rebinding: a website cannot reach this API under its own hostname
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=["127.0.0.1", "localhost"])
    venues_dir = Path(venues_dir)
    edges: dict[str, int] = {}

    def seed_edges() -> None:
        edges.clear()
        w = store.get().window
        if w:
            edges.update(left=w.pan_min, right=w.pan_max, bottom=w.tilt_min, top=w.tilt_max)

    seed_edges()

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

    @app.get("/api/state")
    def state() -> dict:
        control.touch(time.monotonic())
        st = status()
        return {
            **control.snapshot(),
            "venue": dataclasses.asdict(store.get()),
            "audio": st.get("audio"),
            "adapter_reconnects": st.get("adapter_reconnects", 0),
            "warning": st.get("warning") or store.warning,
            "overrides": control.overrides(),
            "fixtures": [
                {"name": f.name, "kind": f.profile.kind, "channels": list(f.profile.channels)}
                for f in patch.fixtures
            ],
        }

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
        try:
            control.set_mode(body.mode)
        except ValueError as e:
            raise HTTPException(400, str(e)) from None
        return control.snapshot()

    @app.post("/api/strobe")
    def strobe(body: OnBody) -> dict:
        control.set_strobe(body.on)
        return control.snapshot()

    # -- channel explorer ------------------------------------------------------
    @app.post("/api/explorer")
    def explorer(body: ExplorerBody) -> dict:
        pf = fixture_or_404(body.fixture)
        if pf.profile.kind == "laser":
            raise HTTPException(403, "the laser cannot be driven from the explorer")
        if body.channel not in pf.profile.channels:
            raise HTTPException(404, f"unknown channel {body.channel!r}")
        if body.channel == "strobe" and not control.strobe_enabled:
            raise HTTPException(403, "enable strobe first (photosensitivity)")
        control.set_override(body.fixture, body.channel, body.value)
        return {"ok": True}

    @app.post("/api/explorer/clear")
    def explorer_clear() -> dict:
        control.clear_overrides()
        return {"ok": True}

    # -- venue set-up ----------------------------------------------------------
    @app.post("/api/venue/window")
    def venue_window(body: WindowBody) -> dict:
        head_or_error(body.fixture)
        ov = control.overrides().get(body.fixture, {})
        if body.edge == "centre":
            w = store.get().window
            if w is None:
                raise HTTPException(400, "set all four edges before centring")
            if "pan" not in ov or "tilt" not in ov:
                raise HTTPException(400, "move the pan and tilt sliders first")
            wp, wt = w.pan_max - w.pan_min, w.tilt_max - w.tilt_min
            pan_min = max(0, min(255 - wp, round(ov["pan"] - wp / 2)))
            tilt_min = max(0, min(255 - wt, round(ov["tilt"] - wt / 2)))
            update_store(
                dataclasses.replace(store.get(), window=MovementWindow(pan_min, pan_min + wp, tilt_min, tilt_min + wt))
            )
            seed_edges()
        else:
            channel = "pan" if body.edge in ("left", "right") else "tilt"
            if channel not in ov:
                raise HTTPException(400, f"move the {channel} slider first")
            edges[body.edge] = ov[channel]
            if len(edges) == 4:
                window = MovementWindow(
                    min(edges["left"], edges["right"]),
                    max(edges["left"], edges["right"]),
                    min(edges["bottom"], edges["top"]),
                    max(edges["bottom"], edges["top"]),
                )
                update_store(dataclasses.replace(store.get(), window=window))
        w = store.get().window
        missing = [e for e in ("left", "right", "top", "bottom") if e not in edges]
        return {"window": dataclasses.asdict(w) if w else None, "missing": missing}

    @app.post("/api/venue/invert")
    def venue_invert(body: InvertBody) -> dict:
        head_or_error(body.fixture)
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
        venue = store.get()
        changes = {k: v for k, v in body.model_dump().items() if v is not None}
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
        update_store(cfg)
        control.clear_overrides()  # loading a venue never touches the laser switch
        seed_edges()
        return {"ok": True}

    return app


def serve(app: FastAPI, port: int = 8765) -> None:
    import uvicorn

    uvicorn.run(app, host=DEFAULT_HOST, port=port, log_level="warning")
