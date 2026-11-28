import socket
import sys
from pathlib import Path

from dmxlights import launcher, profiles


def test_profiles_come_from_the_bundle_when_packaged(monkeypatch, tmp_path):
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    monkeypatch.setattr(sys, "_MEIPASS", str(tmp_path), raising=False)
    assert profiles.profiles_dir() == tmp_path / "profiles"


def test_profiles_come_from_the_project_otherwise():
    assert (profiles.profiles_dir() / "gwong_80w.json").exists()


def test_port_in_use_is_detected():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        s.listen()
        port = s.getsockname()[1]
        assert launcher.port_in_use(port) is True
    assert launcher.port_in_use(port) is False


def test_exe_keeps_its_data_beside_itself(monkeypatch, tmp_path):
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    monkeypatch.setattr(sys, "executable", str(tmp_path / "DJ Lights.exe"))
    assert launcher.app_folder() == Path(tmp_path)
