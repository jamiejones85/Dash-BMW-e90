#!/usr/bin/env python3
"""Extracts job names and request telegrams from an SGBD (.prg from SP-Daten).

Why. BMW diagnostic data identifiers are not publicly documented, and we
originally planned to find them by sniffing Tool32 traffic. It turns out
that is unnecessary: the telegram sits right in the job bytecode and appears
in the disassembly as:

    move  S1,{$82.B,$FF.B,$F1.B,$21.B,$0A.B}
                 |    |    |    |    +-- data identifier
                 |    |    |    +------- KWP2000 service
                 |    |    +------------ tester address
                 |    +----------------- ECU address, filled in by EDIABAS
                 +---------------------- format: 0x80 | payload length

The method was verified on a job where the identifier is duplicated in a
comment: KOMB87 STATUS_TANKINHALT is commented as "$21 ReadDataByLocalIdentifier,
$0A Tankinhalt" — the extracted telegram 82 FF F1 21 0A matched.

Usage:
    python3 tools/sgbd_extract.py <file.prg> [name-pattern]

Examples:
    python3 tools/sgbd_extract.py ".../E89/ecu/GS19D.prg" TEMPERATUR
    python3 tools/sgbd_extract.py ".../E89/ecu/KOMB87.prg" TANK

Requires the BimmerDaten decoder: set BIMMERDATEN or place it alongside the repo.
"""

import os
from pathlib import Path
import re
import sys

_DEFAULT_BIMMERDATEN = Path(__file__).resolve().parents[3] / "BimmerDaten"
BIMMERDATEN = os.environ.get("BIMMERDATEN", str(_DEFAULT_BIMMERDATEN))

TELEGRAM = re.compile(r"move\s+S\d+,\{([^}]*)\}")
BYTE = re.compile(r"\$([0-9A-F]{2})\.B")

# KWP2000 services that actually appear in these SGBDs.
SERVICES = {
    "21": "ReadDataByLocalIdentifier",
    "22": "ReadDataByCommonIdentifier",
    "2E": "WriteDataByCommonIdentifier",
    "30": "InputOutputControlByLocalIdentifier",
    "31": "StartRoutineByLocalIdentifier",
    "1A": "ReadEcuIdentification",
}


def telegrams(job):
    """All telegrams in the job. Drop short ones: they are not requests."""
    out = []
    for line in job.disassembly:
        m = TELEGRAM.search(line)
        if not m:
            continue
        b = BYTE.findall(m.group(1))
        if len(b) >= 4 and b not in out:
            out.append(b)
    return out


def describe(tel):
    """Human-readable summary of a telegram: service and identifier."""
    if len(tel) < 4:
        return ""
    svc = tel[3]
    name = SERVICES.get(svc, "?")
    ident = " ".join(tel[4:]) if len(tel) > 4 else "-"
    return f"{name} ident={ident}"


def main():
    if len(sys.argv) < 2:
        print(__doc__)
        return 1

    sys.path.insert(0, BIMMERDATEN)
    try:
        from decoderPrg import parse_prg
    except ImportError:
        print(f"decoderPrg.py not found in {BIMMERDATEN}", file=sys.stderr)
        print("set the path via the BIMMERDATEN environment variable", file=sys.stderr)
        return 1

    path = sys.argv[1]
    pattern = sys.argv[2] if len(sys.argv) > 2 else ""

    prg = parse_prg(path)
    print(f"=== {os.path.basename(path)} — {len(prg.jobs)} jobs ===")
    if prg.info.author:
        print(f"author: {prg.info.author}")
    print()

    shown = 0
    for job in prg.jobs:
        if pattern and not re.search(pattern, job.name, re.I):
            continue
        tels = telegrams(job)
        if not tels:
            continue
        shown += 1

        # The first comment line is usually the human-readable name.
        note = ""
        for c in job.comments:
            m = re.search(r"JOBCOMMENT:(.+)", c)
            if m and "KWP2000" not in m.group(1):
                note = m.group(1).strip()
                break

        print(f"{job.name}")
        if note:
            print(f"    {note}")
        for t in tels[:3]:
            print(f"    {' '.join(t):<28} {describe(t)}")

        # Results with units — these show what the job returns.
        for c in job.comments:
            m = re.search(r"RESULT:(STAT_\S+_WERT)", c)
            if m:
                print(f"    -> {m.group(1)}")
        print()

    if not shown:
        print("nothing found — check the name pattern")
    return 0


if __name__ == "__main__":
    sys.exit(main())
