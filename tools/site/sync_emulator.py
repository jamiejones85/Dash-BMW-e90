#!/usr/bin/env python3
"""Synchronizes site/emulator/simulator.html with tools/ui_simulator/index.html.

The source of truth is tools/ui_simulator/index.html (a standalone tool that
is also used locally during firmware development). The site page embeds it
via an iframe so we do not duplicate the Tailwind markup and JS manually or
drift out of sync with the original as it evolves.

Usage:
    python3 tools/site/sync_emulator.py
    python3 tools/site/sync_emulator.py --check   # exit code 1 if copy is stale
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
SRC = REPO / "tools" / "ui_simulator" / "index.html"
OUT = REPO / "site" / "emulator" / "simulator.html"


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--check", action="store_true",
                     help="only check that simulator.html matches the source")
    args = ap.parse_args()

    if not SRC.exists():
        print(f"missing source: {SRC}", file=sys.stderr)
        return 1

    content = SRC.read_text(encoding="utf-8")

    if args.check:
        current = OUT.read_text(encoding="utf-8") if OUT.exists() else ""
        if current != content:
            print(f"{OUT} is out of date relative to {SRC} -- run without --check", file=sys.stderr)
            return 1
        print(f"OK: {OUT} is in sync with {SRC}")
        return 0

    OUT.write_text(content, encoding="utf-8")
    print(f"wrote {OUT} ({len(content)} bytes from {SRC})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
