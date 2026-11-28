"""Double-click start-up: used by the packaged .exe."""
from __future__ import annotations

import multiprocessing
import os
import socket
import sys
import threading
import time
import traceback
import webbrowser
from pathlib import Path

PORT = 8765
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


def main() -> int:
    from .__main__ import main as cli

    os.chdir(app_folder())
    if port_in_use(PORT):
        print("The lights app is already running. Opening the control page.")
        webbrowser.open(URL)
        time.sleep(3)
        return 0
    print("Starting the lights...\n")
    print("  Keep this window open. Closing it stops the lights.")
    print("  To quit: press Ctrl+C in this window.\n")
    threading.Thread(target=_open_page_when_ready, daemon=True).start()
    try:
        code = cli(["run", "--port", str(PORT)])
    except Exception:
        traceback.print_exc()
        code = 1
    if code:
        input("\nThe lights app stopped with an error (above). Press Enter to close.")
    return code


def entry() -> None:
    multiprocessing.freeze_support()  # the DMX sender is a second process
    sys.exit(main())
