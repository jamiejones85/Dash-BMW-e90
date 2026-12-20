#!/usr/bin/env python3
"""Verify local proprietary images against the manifest.

The repository does **not** contain firmware images or SP-Daten files: they are
BMW property and cannot be published. Instead, `firmware-manifest.json` stores
SHA-256 checksums so that results remain reproducible.

Place your copies in `local-firmware/` (gitignored) and run:

    python tools/check_firmware/check_firmware.py
    python tools/check_firmware/check_firmware.py --dir /path/to/your/files
    python tools/check_firmware/check_firmware.py --list

Exit code: 0 — no mismatches (missing files are allowed), 1 — size or hash mismatch.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
MANIFEST = REPO / "firmware-manifest.json"


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for block in iter(lambda: fh.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--dir", type=Path, default=REPO / "local-firmware",
                    help="directory containing your copies (default: local-firmware/)")
    ap.add_argument("--list", action="store_true",
                    help="only show expected files")
    args = ap.parse_args()

    if not MANIFEST.exists():
        print(f"manifest not found: {MANIFEST}", file=sys.stderr)
        return 1

    manifest = json.loads(MANIFEST.read_text(encoding="utf-8"))
    files: dict[str, dict] = manifest["files"]

    if args.list:
        print(f"Expected files: {len(files)}\n")
        for name, meta in sorted(files.items()):
            print(f"  {name:<28} {meta['size']:>9} bytes  {meta['sha256'][:16]}…")
        print(f"\nPlace them in: {args.dir}")
        return 0

    print(f"Manifest:   {MANIFEST}")
    print(f"Directory:  {args.dir}\n")

    ok = missing = bad = 0
    for name, meta in sorted(files.items()):
        path = args.dir / name
        if not path.exists():
            print(f"  MISSING   {name}")
            missing += 1
            continue
        size = path.stat().st_size
        if size != meta["size"]:
            print(f"  SIZE      {name}: {size} instead of {meta['size']}")
            bad += 1
            continue
        digest = sha256(path)
        if digest != meta["sha256"]:
            print(f"  HASH      {name}: {digest[:16]}… instead of {meta['sha256'][:16]}…")
            bad += 1
            continue
        print(f"  OK        {name}")
        ok += 1

    print(f"\nmatched: {ok}, missing: {missing}, mismatched: {bad}")
    if missing or bad:
        print("\nThis is fine if you don't have all images yet: some are only")
        print("needed for specific stages. What matters is that the ones you")
        print("work with match — otherwise results will not be compatible.")
    return 0 if not bad else 1


if __name__ == "__main__":
    raise SystemExit(main())
