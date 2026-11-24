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


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="dmxlights")
    sub = parser.add_subparsers(dest="cmd", required=True)
    sub.add_parser("probe", help="list attached FTDI DMX adapters")
    args = parser.parse_args(argv)
    if args.cmd == "probe":
        return _probe()
    return 2


if __name__ == "__main__":
    sys.exit(main())
