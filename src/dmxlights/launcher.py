"""Double-click start-up: used by the packaged .exe."""
from __future__ import annotations

import multiprocessing
import os
import socket
import subprocess
import sys
import tempfile
import threading
import time
import traceback
import webbrowser
from pathlib import Path

TEST_PORT = os.environ.get("DMXLIGHTS_PORT")  # for trying a new build beside the one in use
PORT = int(TEST_PORT or 8765)
URL = f"http://127.0.0.1:{PORT}/"


def app_folder() -> Path:
    """Where the venue data lives: beside the .exe, or the project folder."""
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parents[2]


def port_in_use(port: int) -> bool:
    with socket.socket() as s:
        s.settimeout(0.5)
        return s.connect_ex(("127.0.0.1", port)) == 0


def _open_page_when_ready() -> None:
    for _ in range(60):
        if port_in_use(PORT):
            webbrowser.open(URL)
            return
        time.sleep(0.5)


STUCK_EXIT = 3
MAX_CRASHES, CRASH_WINDOW = 5, 60.0  # more crashes than this in a minute: something is really broken


def exit_if_stuck(heartbeat, sender_alive, stop, every: float = 1.0, limit: int = 5, leave=os._exit) -> None:
    """Runs inside the app. If the light engine freezes or the DMX sender dies, end the process so
    the launcher starts a fresh one. Counts looks, not clock time, so a laptop sleep is no alarm."""
    last, still = None, 0
    while not stop.wait(every):
        now = heartbeat()
        still = still + 1 if now == last else 0
        last = now
        if still >= limit or not sender_alive():
            print("The lights engine stopped responding: restarting it.", flush=True)
            leave(STUCK_EXIT)
            return


def worker_command() -> list[str]:
    if getattr(sys, "frozen", False):
        return [sys.executable, "--worker"]
    return [sys.executable, "-m", "dmxlights.launcher", "--worker"]


def keep_running(run_once, clock=time.monotonic, sleep=time.sleep) -> int:
    """Run the app until it is closed on purpose; start it again whenever it crashes."""
    crashes: list[float] = []
    while True:
        code = run_once()
        if code == 0:
            return 0
        now = clock()
        crashes = [t for t in crashes if now - t < CRASH_WINDOW] + [now]
        if len(crashes) > MAX_CRASHES:
            return code
        print("\nThe lights app stopped unexpectedly. Starting it again (the laser and strobe stay OFF)...\n", flush=True)
        sleep(1.0)


def _run_worker() -> int:
    child = subprocess.Popen(worker_command())
    while True:
        try:
            return child.wait()
        except KeyboardInterrupt:  # Ctrl+C reaches the app too: let it put the lights out
            try:
                child.wait(timeout=10)
            except (subprocess.TimeoutExpired, KeyboardInterrupt):
                child.kill()
            return 0


def worker() -> int:
    from .__main__ import main as cli

    try:
        return cli(["run", "--port", str(PORT), "--guarded"])
    except Exception:
        traceback.print_exc()
        return 1


def main() -> int:
    os.chdir(app_folder())
    if port_in_use(PORT):
        print("The lights app is already running. Opening the control page.")
        webbrowser.open(URL)
        time.sleep(3)
        return 0
    print("Starting the lights...\n")
    print("  Keep this window open. Closing it stops the lights.")
    print("  To quit: press Ctrl+C in this window.\n")
    if not TEST_PORT:
        threading.Thread(target=_open_page_when_ready, daemon=True).start()
    from .crash_memory import VARIABLE

    with tempfile.TemporaryDirectory(prefix="dmxlights-", ignore_cleanup_errors=True) as folder:
        os.environ[VARIABLE] = str(Path(folder) / "live.json")
        code = keep_running(_run_worker)
    if code:
        input("\nThe lights app keeps stopping with an error (above). Press Enter to close.")
    return code


def entry() -> None:
    multiprocessing.freeze_support()  # the DMX sender is a second process
    sys.exit(worker() if "--worker" in sys.argv[1:] else main())


if __name__ == "__main__":
    entry()
