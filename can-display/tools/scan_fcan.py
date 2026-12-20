#!/usr/bin/env python3
"""Full scan across SP-Daten: jobs that read broadcast CAN frames.

Some ECUs expose STATUS_F_CAN_* jobs that return the contents of another
bus message already parsed into named fields. Their request identifier equals
the frame's CAN ID:

    STATUS_F_CAN_TASTER_AUDIO_TEL   22 01 D6   ->  frame 0x1D6, six wheel buttons

This is the manufacturer's own description of the frame rather than log
correlation, making these jobs valuable for populating a DBC.

Selection criteria. Service 0x22 (ReadDataByCommonIdentifier) is also used
for coding blocks (0x3000-0x3EFF), so the identifier alone is not enough.
Hence two confidence levels:

  HIGH  — identifier falls in CAN range 0x000-0x7FF AND the comment mentions
          Botschaft / Nachricht / F_CAN
  LOW   — range match only; includes extraneous entries, review manually

Usage:
    python3 tools/scan_fcan.py <dir-with-.prg> [report-file.md]
"""

import os
from pathlib import Path
import re
import sys
from collections import defaultdict

_DEFAULT_BIMMERDATEN = Path(__file__).resolve().parents[3] / "BimmerDaten"
BIMMERDATEN = os.environ.get("BIMMERDATEN", str(_DEFAULT_BIMMERDATEN))

TELEGRAM = re.compile(r"move\s+S\d+,\{([^}]*)\}")
BYTE = re.compile(r"\$([0-9A-F]{2})\.B")
BUS_WORD = re.compile(r"botschaft|nachricht|F_?CAN", re.I)

# Coding blocks are read with the same 0x22 service — exclude by range.
CODING_LO, CODING_HI = 0x3000, 0x3EFF


def telegrams(job):
    out = []
    for line in job.disassembly:
        m = TELEGRAM.search(line)
        if m:
            b = BYTE.findall(m.group(1))
            if len(b) >= 4:
                out.append(b)
    return out


def note_of(job):
    for c in job.comments:
        m = re.search(r"JOBCOMMENT:(.+)", c)
        if m and "KWP" not in m.group(1):
            return m.group(1).strip()
    return ""


def results_of(job):
    out = []
    for c in job.comments:
        m = re.match(r"RESULT:(\S+)", c)
        if m and not m.group(1).startswith("_"):
            out.append(m.group(1))
    return out


def main():
    if len(sys.argv) < 2:
        print(__doc__)
        return 1
    ecu_dir = sys.argv[1]
    report = sys.argv[2] if len(sys.argv) > 2 else None

    sys.path.insert(0, BIMMERDATEN)
    from decoderPrg import parse_prg

    files = sorted(f for f in os.listdir(ecu_dir) if f.lower().endswith(".prg"))
    strong, weak = [], []
    by_id = defaultdict(set)
    errors = 0

    for i, fn in enumerate(files, 1):
        if i % 50 == 0:
            print(f"  ... {i}/{len(files)}", file=sys.stderr)
        try:
            prg = parse_prg(os.path.join(ecu_dir, fn))
        except Exception:
            errors += 1
            continue

        ecu = fn[:-4]
        for job in prg.jobs:
            note = note_of(job)
            hay = job.name + " " + " ".join(job.comments)
            for t in telegrams(job):
                if t[3] != "22" or len(t) < 6:
                    continue
                ident = int(t[4] + t[5], 16)
                if ident > 0x7FF or CODING_LO <= ident <= CODING_HI:
                    continue
                row = (ident, ecu, job.name, len(results_of(job)), note[:60])
                if BUS_WORD.search(hay):
                    strong.append(row)
                    by_id[ident].add(ecu)
                else:
                    weak.append(row)
                break

    strong.sort()
    weak.sort()

    lines = []
    lines.append(f"Files scanned: {len(files)}, parse errors: {errors}")
    lines.append(f"High-confidence matches: {len(strong)}, "
                 f"unique frames: {len(by_id)}")
    lines.append(f"Low-confidence (range only): {len(weak)}")
    lines.append("")
    lines.append("## Factory-documented frames")
    lines.append("")
    lines.append("| CAN ID | ECU | Job | Fields | Comment |")
    lines.append("|---|---|---|---|---|")
    for ident, ecu, name, nres, note in strong:
        lines.append(f"| `0x{ident:03X}` | {ecu} | `{name}` | {nres} | {note} |")

    out = "\n".join(lines)
    print(out)
    if report:
        with open(report, "w") as f:
            f.write(out + "\n")
        print(f"\nreport written: {report}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
