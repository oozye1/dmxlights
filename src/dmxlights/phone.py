"""Phone remote: a second, much smaller web app for phones on the same network.

It is off until the DJ switches it on, needs a PIN that is new each time, and has no route that can switch the
laser on or fire the strobe. It never counts as the control page, so it cannot keep the laser armed."""
from __future__ import annotations

import hmac
import io
import secrets
import socket
import threading
import time
from pathlib import Path
from typing import Callable

from fastapi import FastAPI, HTTPException, Request, Response
from fastapi.responses import HTMLResponse
from pydantic import BaseModel
from starlette.middleware.trustedhost import TrustedHostMiddleware

from .bands import BandChoice
from .shows import Desk

PORT = 8766
TRIES, TRY_WINDOW = 5, 60.0  # wrong PINs allowed in this many seconds, from everyone together
STATIC_DIR = Path(__file__).parent / "web" / "static"
_SHOWN = ("laser_on", "blackout", "mode", "mood", "move", "drops", "mood_colours")


class PinBody(BaseModel):
    pin: str


class PressBody(BaseModel):
    action: str
    value: str | bool | None = None


class SwitchBody(BaseModel):
    on: bool


class ColourBody(BaseModel):
    band: str
    colour: str


def create_phone_app(desk: Desk, bands: BandChoice, pin: str, hosts: list[str],
                     info: Callable[[], dict] = dict, clock=time.monotonic) -> FastAPI:
    app = FastAPI(title="dmxlights phone", docs_url=None, redoc_url=None, openapi_url=None)
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=hosts)
    control, token, wrong, lock = desk.control, secrets.token_urlsafe(32), [], threading.Lock()

    def check(request: Request) -> None:
        if not hmac.compare_digest(request.cookies.get("dj", "").encode(), token.encode()):
            raise HTTPException(401, "enter the PIN")

    @app.get("/", response_class=HTMLResponse)
    def index() -> str:
        return (STATIC_DIR / "phone.html").read_text(encoding="utf-8")

    @app.post("/login")
    def login(body: PinBody, response: Response) -> dict:
        with lock:
            now = clock()
            wrong[:] = [t for t in wrong if now - t < TRY_WINDOW]
            if len(wrong) >= TRIES:
                raise HTTPException(429, "too many wrong PINs: wait a minute")
            if not hmac.compare_digest(body.pin.encode(), pin.encode()):
                wrong.append(now)
                raise HTTPException(403, "wrong PIN")
        response.set_cookie("dj", token, httponly=True, samesite="strict")
        return {"ok": True}

    @app.get("/state")
    def state(request: Request) -> dict:
        check(request)
        s = control.snapshot()
        return {**{k: s[k] for k in _SHOWN}, "coloured": bands.coloured, "colours": bands.colours(), **info()}

    @app.post("/press")
    def press(request: Request, body: PressBody) -> dict:
        check(request)
        try:
            if not desk.press(body.action, body.value):
                raise HTTPException(409, "DROP needs Auto, no blackout, and 2 seconds between presses")
        except ValueError as e:
            raise HTTPException(400, str(e)) from None
        return {"ok": True}

    @app.post("/drops")
    def drops(request: Request, body: SwitchBody) -> dict:
        check(request)
        control.set_drops(body.on)
        return {"ok": True}

    @app.post("/blackout")
    def blackout(request: Request, body: SwitchBody) -> dict:
        check(request)
        control.engage_blackout() if body.on else control.release_blackout()
        return {"ok": True}

    @app.post("/laser/off")
    def laser_off(request: Request) -> dict:
        check(request)
        control.set_laser(False)
        return {"ok": True}

    @app.post("/colour")
    def colour(request: Request, body: ColourBody) -> dict:
        check(request)
        try:
            bands.set_colour(body.band, body.colour)
        except ValueError as e:
            raise HTTPException(400, str(e)) from None
        return {"ok": True}

    return app


def addresses() -> list[str]:
    """This PC's addresses on local networks, the one it would use first."""
    found = []
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.connect(("192.0.2.1", 9))  # a UDP socket sends nothing here: it only picks the way out
            found.append(s.getsockname()[0])
    except OSError:
        pass
    try:
        found += socket.gethostbyname_ex(socket.gethostname())[2]
    except OSError:
        pass
    return [a for a in dict.fromkeys(found) if not a.startswith(("127.", "169.254.", "0."))]


class PhoneRemote:
    def __init__(self, desk: Desk, bands: BandChoice, info: Callable[[], dict] = dict, port: int = PORT,
                 find=addresses):
        self._desk, self._bands, self._info, self._port, self._find = desk, bands, info, port, find
        self._lock = threading.Lock()
        self._server = self._thread = None
        self._pin, self._hosts = "", []

    def start(self) -> None:
        """Raises OSError with a reason the DJ can act on."""
        import uvicorn

        with self._lock:
            if self._server is not None:
                return
            hosts = self._find()
            if not hosts:
                raise OSError("this PC is not on a network: join your Wi-Fi or your phone's hotspot first")
            sock = socket.socket()
            try:
                sock.bind(("0.0.0.0", self._port))
            except OSError:
                sock.close()
                raise OSError(f"port {self._port} is in use by another program") from None
            pin = f"{secrets.randbelow(10**6):06d}"
            app = create_phone_app(self._desk, self._bands, pin, hosts, self._info)
            server = uvicorn.Server(uvicorn.Config(app, log_level="warning", timeout_graceful_shutdown=1))
            thread = threading.Thread(target=server.run, kwargs={"sockets": [sock]}, name="phone", daemon=True)
            thread.start()
            self._server, self._thread, self._pin, self._hosts = server, thread, pin, hosts

    def stop(self) -> None:
        with self._lock:
            if self._server is None:
                return
            self._server.should_exit = True
            self._thread.join(timeout=4)
            self._server = self._thread = None
            self._pin, self._hosts = "", []

    def state(self) -> dict:
        return {"on": self._server is not None, "pin": self._pin,
                "links": [f"http://{h}:{self._port}/" for h in self._hosts]}

    def qr(self, index: int = 0) -> str | None:
        """An SVG that opens the page and fills in the PIN. For the control page only."""
        links = self.state()["links"]
        if not 0 <= index < len(links):
            return None
        import segno

        out = io.BytesIO()
        segno.make(f"{links[index]}#{self._pin}", error="m").save(out, kind="svg", scale=6, border=3, light="#fff")
        return out.getvalue().decode("utf-8")
