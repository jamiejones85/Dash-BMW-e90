#!/usr/bin/env python3
"""Read BMW instrument cluster (KOMBI / KOMB87) memory via EDIABAS api32.dll.

Reads an arbitrary address range via the standard `SPEICHER_LESEN` job
(KWP2000 `$23` ReadMemoryByAddress) and writes the result to a raw `.bin`.

Why this approach: the `KOMB87.prg` SGBD builds the telegram itself, so
there is no need to implement the transport — EDIABAS handles everything.
The script only loops the job over addresses and concatenates the responses.

Target segments (`SEG_BYTE` from the `SPEICHERSEGMENT` table):
    0x00 LAR, 0x01 ROMI, 0x02 ROMX, 0x03 NVRAM, 0x04 RAMIS,
    0x05 RAMXX, 0x06 FLASH, 0x07 UIFM, 0x08 VODM, 0x09 FLASHX, 0x0B RAMIL

Requirements:
    * Windows with BMW Standard Tools (EDIABAS) installed;
    * **32-bit** Python (pydiabas loads api32.dll);
    * `pip install pydiabas`.

Examples:
    python kombi_read_flash.py --check
    python kombi_read_flash.py --ident
    python kombi_read_flash.py --segment FLASH --start 0xFFC000 --end 0x1000000 \\
        --out bootloader.bin
"""
from __future__ import annotations

import argparse
import json
import struct
import sys
import time
from pathlib import Path

if sys.platform == "win32":
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
        sys.stderr.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

# Candidate ECU names: EDIABAS resolves the name to <name>.prg in C:\EDIABAS\Ecu
CANDIDATE_ECUS = ["KOMB87", "KOMBI", "KOMB87.PRG", "KOMBI.PRG"]


def info(msg: str) -> None:
    print(msg, flush=True)


def fail(msg: str) -> None:
    print(f"ERROR: {msg}", file=sys.stderr, flush=True)
    raise SystemExit(1)


class EcuError(RuntimeError):
    """EDIABAS returned a job error (or the SGBD was not found)."""


# --------------------------------------------------------------------------
# Environment check

def check_environment() -> int:
    bits = struct.calcsize("P") * 8
    info(f"Python: {sys.version.split()[0]}, {bits}-bit")
    ok = True

    if sys.platform != "win32":
        info("  ! this is not Windows — api32.dll is only available there")
        ok = False

    if bits != 32:
        info("  ! 32-bit Python is required: pydiabas loads api32.dll.")
        info("    Install 32-bit Python and run with `py -3-32`.")
        ok = False
    else:
        info("  bitness is compatible with api32.dll")

    try:
        import pydiabas  # noqa: F401
        info(f"pydiabas: found ({Path(pydiabas.__file__).parent})")
    except Exception as exc:  # noqa: BLE001
        info(f"  ! pydiabas not found: {exc}")
        info("    install: py -3-32 -m pip install pydiabas")
        ok = False

    if ok:
        try:
            from ctypes.util import find_library
            dll = find_library("api32")
            if dll is None:
                info("  ! api32.dll not found in PATH. It is usually located in")
                info("    C:\\EDIABAS\\BIN — add this directory to PATH.")
                ok = False
            else:
                info(f"api32.dll: {dll}")
        except Exception as exc:  # noqa: BLE001
            info(f"  ! failed to locate api32.dll: {exc}")
            ok = False

    return 0 if ok else 2


# --------------------------------------------------------------------------
# EDIABAS interface

class Kombi:
    """Thin wrapper over pydiabas: init, jobs, waiting."""

    def __init__(self, ecu: str, timeout_s: float = 30.0) -> None:
        from pydiabas.ediabas import EDIABAS

        self.ecu = ecu
        self.timeout_s = timeout_s
        self.api = EDIABAS()
        self.api.init()

    def close(self) -> None:
        try:
            self.api.end()
        except Exception:  # noqa: BLE001
            pass

    def __enter__(self) -> "Kombi":
        return self

    def __exit__(self, *exc) -> None:
        self.close()

    def _wait_ready(self) -> None:
        """apiJob is asynchronous: wait until EDIABAS becomes ready."""
        deadline = time.monotonic() + self.timeout_s
        while True:
            state = int(getattr(self.api.state(), "value", self.api.state()))
            if state == 1:  # READY
                return
            if state in (2, 3):  # BREAK or ERROR: job finished with an error
                return
            if time.monotonic() > deadline:
                raise EcuError(f"EDIABAS wait timeout ({self.timeout_s} s)")
            time.sleep(0.01)

    def run_job(self, job: str, params: str = "") -> None:
        self.api.job(self.ecu, job, params, "")
        self._wait_ready()
        code = self.api.errorCode()
        if code:
            raise EcuError(f"job {job}({params}) — code {code}: {self.api.errorText()}")

    def result_text(self, name: str) -> str:
        try:
            val = self.api.resultText(name)
            if isinstance(val, bytes):
                return val.decode("latin-1", errors="replace").strip()
            return str(val).strip()
        except Exception:  # noqa: BLE001
            return ""

    def ident(self) -> dict[str, str]:
        self.run_job("IDENT")
        out: dict[str, str] = {}
        for name in (
            "ID_BMW_NR", "ID_HW_NR", "ID_DIAG_INDEX", "ID_COD_INDEX",
            "ID_VAR_INDEX", "ID_DATUM", "ID_LIEF_NR", "ID_LIEF_TEXT",
            "ID_SW_NR_MCV", "ID_SW_NR_FSV", "ID_SW_NR_OSV", "ID_SW_NR_RES",
        ):
            value = self.result_text(name)
            if value:
                out[name] = value
        return out

    def read_block(self, segment: str, address: int, count: int) -> bytes:
        """Single SPEICHER_LESEN call."""
        self.run_job("SPEICHER_LESEN", f"{segment};0x{address:06X};{count}")
        status = self.result_text("JOB_STATUS")
        if status and status.upper() != "OKAY":
            if "SUBFUNCTION_NOT_SUPPORTED" in status.upper() and segment.upper() != "LAR":
                raise EcuError(f"JOB_STATUS={status} (on E90 use --segment LAR)")
            raise EcuError(f"JOB_STATUS={status}")
        # Workaround for pydiabas bug (resultBinary truncates data at the first null byte \x00)
        import ctypes
        from pydiabas.ediabas import api32, statics
        buf = ctypes.create_string_buffer(statics.API_MAX_TEXT)
        buflen = ctypes.c_ushort()
        rc = api32.apiResultBinary(
            self.api._handle,
            ctypes.byref(buf),
            ctypes.byref(buflen),
            b"DATEN",
            ctypes.c_int(1),
        )
        if rc:
            return bytes(buf.raw[:buflen.value])
        return bytes(self.api.resultBinary("DATEN"))


def connect(ecu: str, timeout_s: float) -> Kombi:
    """Connect to the ECU; when ecu='auto', try known candidate names."""
    if ecu.lower() != "auto":
        kombi = Kombi(ecu, timeout_s)
        kombi.ident()  # verify immediately that the SGBD is found and the ECU responds
        return kombi

    last: str = "no attempts"
    for candidate in CANDIDATE_ECUS:
        try:
            info(f"  trying ECU '{candidate}' …")
            kombi = Kombi(candidate, timeout_s)
            kombi.ident()
            info(f"  ECU identified: {candidate}")
            return kombi
        except EcuError as exc:
            last = f"{candidate}: {exc}"
        except Exception as exc:  # noqa: BLE001
            last = f"{candidate}: {exc}"

    fail(
        "could not connect under any ECU name.\n"
        f"  last error — {last}\n"
        "  check: C:\\EDIABAS\\Ecu\\KOMB87.prg exists, ignition is on,\n"
        "  and communication with the cluster works (verify via INPA/Tool32)."
    )
    raise AssertionError  # unreachable


# --------------------------------------------------------------------------
# Range reading

def read_range(
    kombi: Kombi,
    segment: str,
    start: int,
    end: int,
    chunk: int,
    out_path: Path,
    retries: int = 2,
) -> int:
    total = end - start
    data = bytearray(total)
    covered = bytearray(total)
    errors: list[dict] = []

    addr = start
    n = 0
    total_chunks = (total + chunk - 1) // chunk
    t0 = time.monotonic()

    while addr < end:
        want = min(chunk, end - addr)
        n += 1
        payload = b""
        last_exc: Exception | None = None

        for attempt in range(retries + 1):
            try:
                payload = kombi.read_block(segment, addr, want)
                break
            except Exception as exc:  # noqa: BLE001
                last_exc = exc
                if attempt < retries:
                    time.sleep(0.3)

        if payload:
            got = len(payload)
            data[addr - start: addr - start + got] = payload
            for i in range(got):
                covered[addr - start + i] = 1
            note = "" if got == want else f"  (returned {got} of {want})"
            info(f"  [{n}/{total_chunks}] 0x{addr:06X} +{got}{note}")
            addr += got if got else want
        else:
            info(f"  [{n}/{total_chunks}] 0x{addr:06X}  ERROR: {last_exc}")
            errors.append({"address": f"0x{addr:06X}", "count": want,
                           "error": str(last_exc)})
            addr += want

    out_path.write_bytes(bytes(data))
    manifest = out_path.with_suffix(".manifest.json")
    manifest.write_text(
        json.dumps({
            "ecu": kombi.ecu, "segment": segment,
            "start": f"0x{start:06X}", "end": f"0x{end:06X}", "chunk": chunk,
            "bytes_total": total, "bytes_covered": sum(covered),
            "errors": errors, "elapsed_s": round(time.monotonic() - t0, 1),
        }, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )

    info("")
    summarize(bytes(data), covered, start)
    info(f"\nwritten:  {out_path} ({total} bytes)")
    info(f"covered:  {sum(covered)} of {total} "
         f"({100 * sum(covered) // max(total, 1)} %)")
    info(f"manifest: {manifest}")
    if errors:
        info(f"errors:   {len(errors)} (see manifest)")
    return len(errors)


def summarize(data: bytes, covered: bytearray, start: int) -> None:
    """Quick sanity check: does the read data look like real code?"""
    info("--- content check ---")
    blank = sum(1 for b in data if b == 0xFF)
    zero = sum(1 for b in data if b == 0x00)
    info(f"  0xFF bytes: {blank} ({100 * blank // max(len(data), 1)} %)")
    info(f"  0x00 bytes: {zero} ({100 * zero // max(len(data), 1)} %)")

    if blank > len(data) * 0.9:
        info("  WARNING: almost all 0xFF — region is empty or wrong segment.")
        return

    info("  snippet at start of range:")
    for off in range(0, min(32, len(data)), 16):
        chunk = data[off:off + 16]
        info(f"    {start + off:06X}  {chunk.hex(' ')}")

    info("  tail (vector table expected here, not 0xFF):")
    tail_from = max(0, len(data) - 32)
    for off in range(tail_from, len(data), 16):
        chunk = data[off:off + 16]
        info(f"    {start + off:06X}  {chunk.hex(' ')}")


# --------------------------------------------------------------------------

def parse_int(text: str) -> int:
    return int(text, 0)


def main() -> int:
    ap = argparse.ArgumentParser(
        description="Read BMW instrument cluster memory via EDIABAS (SPEICHER_LESEN)")
    ap.add_argument("--ecu", default="auto",
                    help="SGBD/ECU name; 'auto' tries known names (default)")
    ap.add_argument("--check", action="store_true",
                    help="only check environment and exit")
    ap.add_argument("--ident", action="store_true",
                    help="read ECU identification and exit")
    ap.add_argument("--segment", default="LAR",
                    help="LAR/ROMI/ROMX/NVRAM/RAMIS/RAMXX/FLASH/UIFM/VODM/"
                         "FLASHX/RAMIL (default LAR)")
    ap.add_argument("--start", type=parse_int, default=0xFFC000,
                    help="start address (default 0xFFC000)")
    ap.add_argument("--end", type=parse_int, default=0x1000000,
                    help="end address, exclusive (default 0x1000000)")
    ap.add_argument("--chunk", type=int, default=128,
                    help="bytes per call, maximum 180 (default 128)")
    ap.add_argument("--out", type=Path, default=Path("kombi_dump.bin"),
                    help="output path for the raw dump")
    ap.add_argument("--retries", type=int, default=2,
                    help="retries per failed call")
    ap.add_argument("--timeout", type=float, default=30.0,
                    help="EDIABAS wait timeout, seconds")
    args = ap.parse_args()

    if args.check:
        return check_environment()

    if not (1 <= args.chunk <= 180):
        fail("--chunk must be 1..180 (E90 cluster buffer rejects packets >180 bytes)")
    if args.end <= args.start:
        fail("--end must be greater than --start")

    info(f"segment:  {args.segment}")
    info(f"range:    0x{args.start:06X} .. 0x{args.end - 1:06X} "
         f"({args.end - args.start} bytes)")

    with connect(args.ecu, args.timeout) as kombi:
        info(f"ECU:      {kombi.ecu}")
        if args.ident:
            info("\n--- IDENT ---")
            for key, value in kombi.ident().items():
                info(f"  {key:<16} {value}")
            return 0

        errors = read_range(kombi, args.segment, args.start, args.end,
                            args.chunk, args.out, args.retries)
    return 1 if errors else 0


if __name__ == "__main__":
    raise SystemExit(main())
