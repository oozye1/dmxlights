import numpy as np
import pytest
from fastapi.testclient import TestClient

from dmxlights.audio import AudioChoice, AudioMonitor, read_available
from dmxlights.control import ControlState
from dmxlights.patch import default_patch
from dmxlights.venue import VenueStore
from dmxlights.web.app import create_app

DEVICES = ["Speakers (Laptop) [Loopback]", "Speakers (USB DJ) [Loopback]"]


def choice(tmp_path, **kw):
    return AudioChoice(tmp_path / "audio.json", lambda: list(DEVICES), **kw)


def test_starts_on_the_windows_default(tmp_path):
    assert choice(tmp_path).selected is None


def test_choice_is_remembered(tmp_path):
    choice(tmp_path).select(DEVICES[1])
    assert choice(tmp_path).selected == DEVICES[1]
    choice(tmp_path).select(None)
    assert choice(tmp_path).selected is None


def test_unknown_device_refused(tmp_path):
    c = choice(tmp_path)
    with pytest.raises(ValueError):
        c.select("Toaster")
    assert c.selected is None


def test_damaged_file_means_default(tmp_path):
    for junk in ("{not json", "[1]", '{"device": 7}'):
        (tmp_path / "audio.json").write_text(junk)
        assert choice(tmp_path).selected is None


def test_command_line_device_wins_but_is_not_saved(tmp_path):
    assert choice(tmp_path, override="usb").selected == "usb"
    assert choice(tmp_path).selected is None


def test_selecting_tells_the_listener(tmp_path):
    c, calls = choice(tmp_path), []
    c.on_change = lambda: calls.append(c.selected)
    c.select(DEVICES[0])
    assert calls == [DEVICES[0]]


class Source:
    sample_rate = 48000

    def __init__(self, name, silent=False):
        self.name, self.silent, self.closed = name, silent, False

    def read_block(self):
        return np.zeros(0 if self.silent else 1024, dtype=np.float32)

    def close(self):
        self.closed = True


def test_switch_reopens_at_once_and_forgets_the_old_sound():
    wanted, opened = ["a"], []

    def factory():
        opened.append(Source(wanted[0], silent=wanted[0] == "b"))
        return opened[-1]

    mon = AudioMonitor(factory, clock=lambda: 0.0)
    mon.step()
    assert mon.latest(0.0) is not None
    wanted[0] = "b"
    mon.switch()
    assert mon.latest(0.0) is None  # old device's sound is gone straight away
    mon.step()  # no retry delay after a switch
    assert [s.name for s in opened] == ["a", "b"] and opened[0].closed


def test_silent_device_is_kept_open():
    opened = []

    def factory():
        opened.append(Source("quiet", silent=True))
        return opened[-1]

    mon = AudioMonitor(factory, clock=lambda: 0.0)
    for _ in range(5):
        assert mon.step() is False
    assert len(opened) == 1 and not opened[0].closed and mon.latest(0.0) is None


def test_long_silence_reopens_the_device():
    """An unplugged device or a changed Windows default just goes quiet: open it again."""
    now, opened = [0.0], []

    def factory():
        opened.append(Source("quiet", silent=True))
        return opened[-1]

    mon = AudioMonitor(factory, clock=lambda: now[0])
    mon.step()
    now[0] = 6.0
    mon.step()
    mon.step()
    assert len(opened) == 2 and opened[0].closed


class Stream:
    def __init__(self, ready_after):
        self.polls, self.ready_after, self.reads = 0, ready_after, 0

    def get_read_available(self):
        self.polls += 1
        return 1024 if self.polls > self.ready_after else 0

    def read(self, n, exception_on_overflow=False):
        self.reads += 1
        return np.ones(n * 2, dtype=np.float32).tobytes()


def test_read_never_blocks_on_a_silent_stream():
    s = Stream(ready_after=10**9)
    assert read_available(s, 1024, timeout=0.02) == b"" and s.reads == 0


def test_read_returns_a_block_once_ready():
    s = Stream(ready_after=2)
    assert len(read_available(s, 1024, timeout=1.0)) == 1024 * 2 * 4


@pytest.fixture
def client(tmp_path):
    c = choice(tmp_path)
    app = create_app(ControlState(), VenueStore(tmp_path / "a.json"), default_patch(), tmp_path, dict, audio=c)
    return c, TestClient(app, base_url="http://127.0.0.1")


def test_page_lists_devices_and_current_choice(client):
    _, http = client
    assert http.get("/api/audio/devices").json() == {"devices": DEVICES, "selected": None}
    assert 'id="audioDevice"' in http.get("/").text


def test_page_selects_a_device(client):
    c, http = client
    assert http.post("/api/audio/device", json={"device": DEVICES[1]}).status_code == 200
    assert c.selected == DEVICES[1]
    http.post("/api/audio/device", json={"device": None})
    assert c.selected is None


def test_page_cannot_select_an_unknown_device(client):
    c, http = client
    assert http.post("/api/audio/device", json={"device": "Toaster"}).status_code == 400
    assert c.selected is None
