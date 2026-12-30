"""Command line: python -m dmxlights probe | devices | run"""
from __future__ import annotations

import argparse
import sys


def _probe() -> int:
    from .sender import AdapterUnavailable, probe_adapters

    try:
        devices = probe_adapters()
    except AdapterUnavailable as e:
        print(f"Adapter check failed: {e}")
        return 1
    if not devices:
        print("FTDI driver is present but no adapter was found. Plug it in and check Device Manager.")
        return 1
    for d in devices:
        print(f"Found adapter: {d}")
    return 0


def _devices() -> int:
    from .audio import list_loopback_devices

    names = list_loopback_devices()
    if not names:
        print("No WASAPI loopback devices found (is pyaudiowpatch installed?).")
        return 1
    for n in names:
        print(n)
    return 0


def _run(audio_device: str | None, port: int, vdj_history: str | None = None,
         simulate: bool = False, guarded: bool = False) -> int:
    import multiprocessing
    import threading
    import time
    from pathlib import Path

    from .bands import BandChoice, BandShow
    from .audio import AudioChoice, AudioMonitor, LoopbackSource, list_loopback_devices
    from .control import ControlState
    from . import crash_memory
    from .engine import Engine
    from .looks import LookEngine
    from .patch import default_patch
    from .patterns import PatternMarks
    from .phone import PORT as PHONE_PORT, PhoneRemote
    from .preview import preview
    from .sender import FrameBuffer, frame_for_wire, sender_main
    from .simulator import find_laser
    from .shows import Desk, Shows
    from .stage import OutputStage
    from .venue import VenueStore
    from .web.app import create_app, serve

    data_dir = Path.cwd() / "data"
    patch = default_patch()
    store = VenueStore(data_dir / "active_venue.json")
    control = ControlState()
    buf = FrameBuffer()
    choice = AudioChoice(data_dir / "audio.json", list_loopback_devices, override=audio_device)
    audio = AudioMonitor(lambda: LoopbackSource(choice.selected))
    choice.on_change = audio.switch
    engine = Engine(patch, store, control, OutputStage(patch), audio, LookEngine(), buf)
    engine.bands = BandShow(BandChoice(data_dir / "bands.json"))
    engine.patterns = PatternMarks(data_dir / "laser_patterns.json")
    engine.shows = Shows(data_dir / "shows.json")

    stop_proc = multiprocessing.Event()
    sim_log = str(data_dir / "laser_sim.csv") if simulate else None
    sender = multiprocessing.Process(target=sender_main, daemon=True,
                                     args=(buf, patch.channels_used, stop_proc, sim_log))
    stop = threading.Event()
    if guarded:
        crash_memory.start(control, stop)  # before the first frame, so a blackout stays black

    history = vdj_history or Path.home() / "Documents" / "VirtualDJ" / "History"
    from .nowplaying import HistoryReader, TrackFollower
    from .os2l import PORT as LINK_PORT, VirtualDjLink

    link = VirtualDjLink(LINK_PORT if not simulate else 0)  # a simulation must not take the real one's place
    link.start()
    follower = TrackFollower(HistoryReader(history) if Path(history).is_dir() else None, Path.cwd() / "analysis", link=link,
                             background=True)
    engine.follower = follower
    desk = Desk(control, engine.shows, follower.place)

    def for_phone() -> dict:
        track = follower.state()
        return {"track": track and track["title"], "section": engine.section, "adapter": buf.connected,
                "sound": engine.last_features is not None}

    phone = PhoneRemote(desk, engine.bands.choice, for_phone, PHONE_PORT if port == 8765 else port + 1)

    def status() -> dict:
        f = engine.last_features
        return {
            "audio": None if f is None else {"bass": f.bass, "mid": f.mid, "high": f.high, "energy": f.energy, "gain": f.gain},
            "track": follower.state(),
            "link": {"connected": link.connected, "port": link.port, "error": link.error},
            "adapter_reconnects": buf.reconnects,
            "simulated": simulate,
            "adapter": buf.connected,
            "warning": engine.warning() or (
                "DMX sender process has stopped - no light output. Restart the app."
                if not sender.is_alive()
                else "DMX ADAPTER NOT FOUND: the lights are getting nothing. Check the USB lead; it reconnects by itself."
                if not buf.connected
                else (None if f is not None else "No sound: the lights run the calm look. Play something, or check the audio source.")
            ),
        }

    laser = find_laser(patch)

    def monitor() -> dict:
        return laser.decode(frame_for_wire(buf, time.monotonic(), patch.channels_used))

    def levels() -> dict:
        f = engine.last_features
        return {"audio": None if f is None else [engine.bands.levels[b] for b in ("bass", "mid", "high")], "beats": engine.beats, "section": engine.section,
                "lights": preview(patch, frame_for_wire(buf, time.monotonic(), patch.channels_used))}

    app = create_app(control, store, patch, data_dir / "venues", status, audio=choice, monitor=monitor, levels=levels,
                     patterns=engine.patterns, bands=engine.bands.choice, desk=desk, phone=phone)
    sender.start()
    audio.start()
    thread = threading.Thread(target=engine.run, args=(stop,), name="engine", daemon=True)
    thread.start()
    if guarded:
        from .launcher import exit_if_stuck

        threading.Thread(target=exit_if_stuck, args=(lambda: buf.read()[1], sender.is_alive, stop), daemon=True).start()
    if simulate:
        print(f"SIMULATION: the DMX adapter is not used, no light will move. Laser log: {sim_log}")
    print(f"Control page: http://127.0.0.1:{port}/   (Ctrl+C to quit; lights go dark)")
    try:
        serve(app, port=port)
    except KeyboardInterrupt:
        pass
    finally:
        stop.set()
        control.engage_blackout()  # laser off first
        thread.join(timeout=2)
        phone.stop()
        audio.stop()
        link.stop()
        stop_proc.set()
        sender.join(timeout=3)  # sender writes zeros on stop
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="dmxlights")
    sub = parser.add_subparsers(dest="cmd", required=True)
    sub.add_parser("probe", help="list attached FTDI DMX adapters")
    sub.add_parser("devices", help="list audio loopback devices")
    an = sub.add_parser("analyse", help="analyse tracks once (tempo, beats, energy, drops) for the light show")
    an.add_argument("folders", nargs="+", help="music folders (searched recursively)")
    an.add_argument("--out", default="analysis", help="where the analysis files go")
    an.add_argument("--jobs", type=int, default=2, help="tracks analysed at the same time")
    run = sub.add_parser("run", help="start the controller")
    run.add_argument("--audio-device", default=None, help="part of the output device name to capture")
    run.add_argument("--port", type=int, default=8765)
    run.add_argument("--vdj-history", default=None, help="VirtualDJ History folder (default: Documents\\VirtualDJ\\History)")
    run.add_argument("--simulate", action="store_true", help="pretend laser: never touches the DMX adapter")
    run.add_argument("--guarded", action="store_true", help=argparse.SUPPRESS)  # set by the launcher's crash guard
    args = parser.parse_args(argv)
    if args.cmd == "probe":
        return _probe()
    if args.cmd == "devices":
        return _devices()
    if args.cmd == "analyse":
        from .analysis import analyse_folders

        print(analyse_folders(args.folders, args.out, jobs=args.jobs))
        return 0
    if args.cmd == "run":
        return _run(args.audio_device, args.port, args.vdj_history, args.simulate, args.guarded)
    return 2


if __name__ == "__main__":
    sys.exit(main())
