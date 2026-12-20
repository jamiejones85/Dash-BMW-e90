#!/usr/bin/env python3
"""Environment check for working with a BMW instrument cluster via EDIABAS.

How this differs from `kombi_read_flash.py --check`: that one only checks
Python and `pydiabas`. This script checks **the entire chain to the car**:

    32-bit Python -> pydiabas -> api32.dll -> EDIABAS installation ->
    EDIABAS.INI -> OBD.INI (COM port) -> cable driver and LatencyTimer ->
    cluster SGBD in EcuPath -> match against firmware-manifest.json

Everything possible is read from the registry and config files — no car or cable needed.
The script does not query the cluster (use `--ident` in kombi_read_flash.py for that).

Usage (specifically with 32-bit Python):
    py -3-32 tools/flasher/check_bmw_env.py
    py -3-32 tools/flasher/check_bmw_env.py --ediabas "D:\\EDIABAS"
    py -3-32 tools/flasher/check_bmw_env.py --firmware-scan "C:\\NCSEXPER,C:\\EDIABAS"

Exit code: 0 — everything is in place; 1 — warnings (most commonly no cable);
2 — critical requirements not met, cannot operate.
"""
from __future__ import annotations

import argparse
import ctypes
import ctypes.util
import hashlib
import json
import os
import re
import struct
import sys
from pathlib import Path

if sys.platform == "win32":
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
        sys.stderr.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

OK = "OK  "
WARN = "!   "
BAD = "X   "

problems: list[tuple[str, str]] = []   # (severity, text): severity in {bad, warn}


def say(mark: str, text: str) -> None:
    print(f"  {mark}{text}")


def bad(text: str) -> None:
    problems.append(("bad", text))
    say(BAD, text)


def warn(text: str) -> None:
    problems.append(("warn", text))
    say(WARN, text)


def head(text: str) -> None:
    print(f"\n=== {text} ===")


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for block in iter(lambda: fh.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


# ---------------------------------------------------------------------------
# Candidate installation paths

DEFAULT_EDIABAS = [
    Path(r"C:\EDIABAS"),
    Path(r"C:\EC-APPS\EDIABAS"),
]

# Where to look for other copies of EDIABAS. A full disk scan takes too long, so
# this is a list of typical locations, including repacks on external drives.
DISCOVERY_ROOTS = [
    r"C:\EDIABAS",
    r"C:\EC-APPS",
    r"F:\BMW",
    r"G:\BMW Standard Tools",
    r"G:\BimmerGeeks Standard Tools",
    r"G:\BMW",
    r"G:\SoftPack",
]


def read_ini(path: Path) -> dict[str, dict[str, str]]:
    """Minimal .INI parser: sections -> keys. Key case is preserved.

    EDIABAS.INI from BMW Standard Tools can be UTF-16LE (written by the installer),
    so the encoding is detected from the contents rather than hardcoded:
    otherwise the file looks like a single line with null bytes and fails to parse.
    """
    out: dict[str, dict[str, str]] = {}
    section = ""
    try:
        raw = path.read_bytes()
    except OSError:
        return out
    if raw[:2] in (b"\xff\xfe", b"\xfe\xff"):
        text = raw.decode("utf-16", errors="replace")
    else:
        for encoding in ("utf-8-sig", "cp1252", "latin-1"):
            try:
                text = raw.decode(encoding)
                break
            except UnicodeDecodeError:
                continue
        else:
            text = raw.decode("latin-1", errors="replace")
    for raw in text.splitlines():
        line = raw.split(";", 1)[0].strip()
        if not line:
            continue
        if line.startswith("[") and line.endswith("]"):
            section = line[1:-1].strip()
            out.setdefault(section, {})
            continue
        if "=" in line:
            key, _, value = line.partition("=")
            out.setdefault(section, {})[key.strip()] = value.strip()
    return out


def ini_get(table: dict[str, dict[str, str]], key: str, *sections: str) -> str:
    """Look up a key value. Sections are only a preference: EDIABAS.INI keeps
    settings in [Configuration], OBD.INI in [OBD], and builds vary,
    so on a miss the key is searched across the entire file."""
    wanted = [s.lower() for s in sections]
    for name, values in table.items():
        if wanted and name.lower() not in wanted:
            continue
        for k, v in values.items():
            if k.lower() == key.lower():
                return v
    if wanted:
        return ini_get(table, key)
    return ""


# ---------------------------------------------------------------------------
# Registry: COM ports, drivers, LatencyTimer

def system_ports() -> dict[str, str]:
    """COMn -> device path, from DEVICEMAP\\SERIALCOMM."""
    ports: dict[str, str] = {}
    try:
        import winreg
    except ImportError:
        return ports
    try:
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE,
                            r"HARDWARE\DEVICEMAP\SERIALCOMM") as key:
            i = 0
            while True:
                try:
                    name, value, _ = winreg.EnumValue(key, i)
                except OSError:
                    break
                ports[str(value).upper()] = name
                i += 1
    except OSError:
        pass
    return ports


def _walk_enum(root: str):
    """Iterate entries under HKLM\\SYSTEM\\CurrentControlSet\\Enum\\<root>."""
    try:
        import winreg
    except ImportError:
        return
    try:
        top = winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE,
                             rf"SYSTEM\CurrentControlSet\Enum\{root}")
    except OSError:
        return
    i = 0
    while True:
        try:
            vendor = winreg.EnumKey(top, i)
        except OSError:
            break
        i += 1
        try:
            vkey = winreg.OpenKey(top, vendor)
        except OSError:
            continue
        j = 0
        while True:
            try:
                instance = winreg.EnumKey(vkey, j)
            except OSError:
                break
            j += 1
            params = rf"SYSTEM\CurrentControlSet\Enum\{root}\{vendor}\{instance}\Device Parameters"
            try:
                with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, params) as pkey:
                    entry: dict[str, object] = {}
                    for field in ("PortName", "LatencyTimer"):
                        try:
                            entry[field] = winreg.QueryValueEx(pkey, field)[0]
                        except OSError:
                            pass
                    yield f"{root}\\{vendor}\\{instance}", entry
            except OSError:
                continue


def adapter_info() -> list[tuple[str, dict[str, object]]]:
    """FTDI / CH340 / CP210x family cables and their LatencyTimer."""
    found: list[tuple[str, dict[str, object]]] = []
    for root in ("FTDIBUS", r"USB\VID_1A86", r"USB\VID_10C4"):
        for name, entry in _walk_enum(root) or ():
            if entry:
                found.append((name, entry))
    return found


# ---------------------------------------------------------------------------
# Checks

def check_python() -> None:
    head("Python and pydiabas")
    bits = struct.calcsize("P") * 8
    version = sys.version.split()[0]
    if bits == 32:
        say(OK, f"Python {version}, {bits}-bit")
    else:
        bad(f"Python {version}, {bits}-bit — 32-bit is required "
            f"(api32.dll is 32-bit). Run with `py -3-32`.")

    if sys.platform != "win32":
        bad(f"platform {sys.platform} — api32.dll only exists on Windows")
        return

    try:
        import pydiabas  # noqa: F401
        where = Path(pydiabas.__file__).parent
        say(OK, f"pydiabas found: {where}")
    except Exception as exc:  # noqa: BLE001
        bad(f"pydiabas failed to import: {exc} — "
            f"install with `py -3-32 -m pip install pydiabas`")
        return

    if bits != 32:
        return

    # api32.dll: find_library searches PATH — the exact same way pydiabas does.
    located = ctypes.util.find_library("api32")
    if not located:
        bad("api32.dll not found in PATH — add C:\\EDIABAS\\BIN "
            "and restart the console (PATH is only read on startup)")
        return
    say(OK, f"api32.dll found: {located}")

    # Being in PATH doesn't guarantee it loads: the library has dependencies.
    try:
        ctypes.WinDLL(located)
        say(OK, "api32.dll loads (dependencies resolved)")
    except OSError as exc:
        bad(f"api32.dll found, but failed to load: {exc}")
        return

    # find_library locates it by name, but WinDLL("api32.dll") without
    # the directory on the search path fails — verify pydiabas will work.
    dll_dir = str(Path(located).parent)
    added = False
    if hasattr(os, "add_dll_directory"):
        try:
            os.add_dll_directory(dll_dir)
            added = True
        except OSError:
            pass
    try:
        ctypes.WinDLL("api32.dll")
        say(OK, "loading by name also works — pydiabas will start without changes")
    except OSError:
        if added:
            warn("loading by name without add_dll_directory does not work, "
                 "but pydiabas passes the full path from find_library — this is normal")
        else:
            warn("loading by name does not work; if pydiabas fails — "
                 "run from the EDIABAS\\BIN directory")


def find_ediabas(explicit: str | None) -> Path | None:
    if explicit:
        return Path(explicit)
    if os.environ.get("EDIABAS_BIN"):
        return Path(os.environ["EDIABAS_BIN"]).parent
    for candidate in DEFAULT_EDIABAS:
        if (candidate / "BIN" / "api32.dll").exists():
            return candidate
    return None


def check_ediabas(root: Path | None) -> tuple[dict, dict]:
    head("EDIABAS installation")
    if root is None or not root.exists():
        bad("EDIABAS directory not found — pass `--ediabas <path>`")
        return {}, {}
    say(OK, f"installation directory: {root}")

    ini_path = root / "BIN" / "EDIABAS.INI"
    if not ini_path.exists():
        bad(f"missing {ini_path} — installation is incomplete")
        return {}, {}
    ini = read_ini(ini_path)
    interface = ini_get(ini, "Interface", "Configuration", "EDIABAS")
    ecupath = ini_get(ini, "EcuPath", "Configuration", "EDIABAS")
    simulation = ini_get(ini, "Simulation", "Configuration", "EDIABAS")
    say(OK, f"EDIABAS.INI: Interface={interface or '?'}, "
            f"EcuPath={ecupath or '?'}, Simulation={simulation or '?'}")
    if simulation not in ("", "0"):
        warn(f"Simulation={simulation} — EDIABAS is running in simulation mode, "
             f"it will not connect to a real car")
    if interface.upper() != "STD:OBD":
        warn(f"Interface={interface}: STD:OBD is expected for a K+DCAN cable")

    obd_path = root / "BIN" / "OBD.INI"
    obd = read_ini(obd_path) if obd_path.exists() else {}
    if not obd:
        bad(f"missing {obd_path} — nowhere to specify the OBD interface COM port")
        return ini, {}
    port = ini_get(obd, "Port", "OBD")
    hardware = ini_get(obd, "Hardware", "OBD")
    say(OK, f"OBD.INI: [OBD] Port={port or '?'}, Hardware={hardware or '?'}")
    return ini, obd


def check_cable(obd: dict, ini: dict, ediabas_root: Path | None) -> None:
    head("Cable and COM port")
    ports = system_ports()
    if ports:
        for com, device in sorted(ports.items()):
            say(OK, f"{com} <- {device}")
    else:
        warn("no COM ports in the system: cable is disconnected or driver is missing")

    configured = ini_get(obd, "Port", "OBD") if obd else ""
    if configured:
        if not ports:
            warn(f"OBD.INI specifies {configured}, but there are no ports in the system — "
                 f"plug in the cable and verify the port matches")
        elif configured.upper() not in ports:
            bad(f"OBD.INI specifies {configured}, but the system only has "
                f"{', '.join(sorted(ports))} — EDIABAS will not find the adapter. "
                f"Update {ediabas_root / 'BIN' / 'OBD.INI' if ediabas_root else 'OBD.INI'}")
        else:
            say(OK, f"port {configured} from OBD.INI is present in the system")

    adapters = adapter_info()
    if not adapters:
        warn("no FTDI/CH340/CP210x entries in the registry — "
             "looks like the cable has never been plugged into this machine")
        return
    for name, entry in adapters:
        port = str(entry.get("PortName", "?"))
        latency = entry.get("LatencyTimer")
        family = "FTDI" if name.startswith("FTDIBUS") else (
            "CH340" if "1A86" in name else "CP210x")
        # The Enum entry remains even after unplugging the device: only
        # DEVICEMAP\SERIALCOMM indicates whether it is currently present.
        present = port.upper() in ports
        state = "connected" if present else "not active right now"
        detail = f"{family} {port} ({state})"
        if latency is not None:
            detail += f", LatencyTimer={latency} ms"
        if not present:
            warn(detail + " — device was installed previously; "
                          "plug in the cable")
        elif latency is not None and int(latency) != 1:
            warn(detail + " — instructions require 1 ms, otherwise timeouts occur")
        else:
            say(OK, detail)


def check_sgdb(ini: dict, ediabas_root: Path | None,
               manifest: Path | None) -> None:
    head("Cluster SGBD and manifest verification")
    ecupath = ini_get(ini, "EcuPath", "Configuration", "EDIABAS") if ini else ""
    ecu_dir = Path(ecupath) if ecupath else (
        ediabas_root / "ECU" if ediabas_root else None)
    if not ecu_dir or not ecu_dir.exists():
        bad(f"ECU directory not found: {ecu_dir}")
        return

    wanted = ["KOMB87.prg", "KOMB87.PRG"]
    sgdb = next((ecu_dir / n for n in wanted if (ecu_dir / n).exists()), None)
    if sgdb is None:
        bad(f"{ecu_dir}\\KOMB87.prg is missing — nothing to read the cluster with")
        return
    digest = sha256(sgdb)
    say(OK, f"{sgdb}  {sgdb.stat().st_size} B")
    say(OK, f"sha256 {digest[:16]}…")

    if manifest and manifest.exists():
        table = json.loads(manifest.read_text(encoding="utf-8"))["files"]
        matches = [n for n, m in table.items() if m["sha256"] == digest]
        if matches:
            say(OK, f"matches manifest: {', '.join(matches)}")
        else:
            warn("this SGBD is not in firmware-manifest.json — "
                 "results may differ from those described in docs/research")

        # Other KOMB87.prg versions from the manifest: look up by size and state
        # explicitly which version it is — they were analyzed differently in docs/research.
        others = {n: m for n, m in table.items()
                  if n.upper().startswith("KOMB87") and n not in matches}
        if others:
            print("       other KOMB87.prg versions from the manifest:")
            for name, meta in sorted(others.items()):
                same_size = [p.name for p in ecu_dir.glob("*.prg")
                             if p.stat().st_size == meta["size"]]
                tail = (f"  <- similar by size: {', '.join(same_size)}"
                        if same_size else "  (not found)")
                print(f"         {name:<30} {meta['size']:>9} B{tail}")


def check_tools(ediabas_root: Path | None) -> None:
    head("Other BMW tools")
    checks = [
        ("Tool32.exe — manual job execution (primary path for reading)",
         [ediabas_root / "BIN" / "Tool32.exe"] if ediabas_root else []),
        ("NCS Expert (coding)",
         [Path(r"C:\NCSEXPER\BIN\NCSEXPER.EXE")]),
        ("NFS.exe (SP-Daten browser)", [Path(r"C:\EC-APPS\NFS\BIN\NFS.exe")]),
    ]
    for title, candidates in checks:
        found = next((p for p in candidates if p.exists()), None)
        if found:
            say(OK, f"{title}: {found}")
        else:
            warn(f"{title} — not found")

    # WinKFP: not just the exe matters, but also having images for our family
    # in its DATA directory — otherwise there is nothing to flash.
    winkfp = [Path(r"C:\EC-APPS\NFS\BIN\winkfpt.exe"),
              Path(r"C:\WINFKP\BIN\WinKFP.exe"),
              Path(r"G:\BMW Standard Tools\EC-APPS\NFS\BIN\winkfpt.exe")]
    for exe in winkfp:
        if not exe.exists():
            continue
        data = exe.parent.parent / "DATA"
        families = []
        if data.is_dir():
            # re.search, not match: the families are named BKOML2, DKOML2,
            # HKOML2, KOMBL2 — "KOM" is in the middle of three out of four.
            families = sorted(d.name for d in data.iterdir()
                              if d.is_dir() and re.search(r"KOMB|KOML", d.name))
        if families:
            say(OK, f"WinKFP: {exe} — images for our cluster are present: "
                    f"{', '.join(families)}")
        else:
            warn(f"WinKFP: {exe} — NO KOMBI family in {data} "
                 f"(BKOML2/DKOML2/HKOML2/KOMBL2): nothing to flash the cluster with")

    # INPA without an SGDAT directory is useless: exe is there, but no models.
    for load in (Path(r"C:\EC-APPS\INPA\BIN\INPALOAD.exe"),
                 Path(r"G:\BMW Standard Tools\EC-APPS\INPA\BIN\INPALOAD.exe"),
                 Path(r"G:\BMW Standard Tools\EC-APPS\INPA_FXX\BIN\INPALOAD.exe")):
        if not load.exists():
            continue
        sgdat = load.parent.parent / "SGDAT"
        count = sum(1 for _ in sgdat.rglob("*") if _.is_file()) if sgdat.is_dir() else 0
        e90 = any(sgdat.rglob("E90.*")) if sgdat.is_dir() else False
        if count >= 100:
            say(OK, f"INPA: {load} — models in SGDAT: {count}"
                    + (", E90 present" if e90 else ""))
        else:
            warn(f"INPA: {load} — only {count} file(s) in SGDAT: cannot select "
                 f"model, a different copy of INPA is needed for E90")


def check_installations() -> Path | None:
    """Resolve 'multiple installations': which EDIABAS is actually in use.

    Windows loads api32.dll in PATH order, and EDIABAS.INI from the directory
    pointed to by ediabas_config_dir. If those two places belong to different
    installations, config and library diverge: from the outside it looks like
    "INPA does not see the car" even though the files are formally correct.
    """
    head("EDIABAS installations: which one is active")
    entries = [p for p in os.environ.get("PATH", "").split(os.pathsep) if p]
    with_dll: list[Path] = []
    winner: Path | None = None
    for entry in entries:
        dll = Path(entry) / "api32.dll"
        if dll.is_file():
            if winner is None:
                winner = Path(entry)
            with_dll.append(Path(entry))
    if winner is None:
        bad("no directory in PATH contains api32.dll — EDIABAS is unavailable")
        return None
    say(OK, f"active library: {winner / 'api32.dll'}")

    # Duplicates and extra copies in PATH: harmless by themselves, but they
    # turn any ordering change into an inexplicable breakage.
    uniq = sorted({os.path.normcase(os.path.abspath(str(p))) for p in with_dll})
    if len(uniq) > 1:
        # Print unique directories: the same path in PATH often appears
        # twice with different casing and creates a false "there are many".
        uniq_dirs = sorted({str(p) for p in with_dll
                            if os.path.normcase(os.path.abspath(str(p))) in uniq})
        warn(f"{len(uniq)} different EDIABAS installations in PATH (first wins): "
             + "; ".join(uniq_dirs))
    if len(with_dll) != len(uniq):
        warn(f"duplicate EDIABAS entries in PATH ({len(with_dll)} entries, "
             f"{len(uniq)} unique directories) — worth cleaning up")

    cfg = os.environ.get("ediabas_config_dir") or os.environ.get("EDIABAS_CONFIG_DIR")
    if not cfg:
        warn("ediabas_config_dir is not set — EDIABAS.INI will be looked up "
             "differently (current directory/library directory)")
    elif os.path.normcase(os.path.abspath(cfg)) == os.path.normcase(
            os.path.abspath(str(winner))):
        say(OK, f"ediabas_config_dir={cfg} matches the active library")
    else:
        warn(f"ediabas_config_dir={cfg}, while the library loads from {winner} — "
             f"config and code come from different installations, a common cause of "
             f"'nothing works'")

    copies: list[tuple[Path, str, str, str]] = []
    for root in DISCOVERY_ROOTS:
        base = Path(root)
        if not base.is_dir():
            continue
        for dirpath, dirnames, filenames in os.walk(base):
            rel = os.path.relpath(dirpath, base)
            if rel.count(os.sep) >= 6:
                dirnames[:] = []
                continue
            if "EDIABAS.INI" in filenames:
                here = Path(dirpath)
                ini = read_ini(here / "EDIABAS.INI")
                obd = read_ini(here / "OBD.INI")
                copies.append((
                    here,
                    ini_get(ini, "Interface", "Configuration", "EDIABAS"),
                    ini_get(ini, "EcuPath", "Configuration", "EDIABAS"),
                    ini_get(obd, "Port", "OBD"),
                ))
    if copies:
        print("  installations found (Interface and port from their configs):")
        for here, interface, ecupath, port in copies:
            mark = " <-- active" if os.path.normcase(os.path.abspath(str(here))) == \
                os.path.normcase(os.path.abspath(str(winner))) else ""
            print(f"    {here}{mark}")
            print(f"        Interface={interface or '?'}, Port={port or '?'}, "
                  f"EcuPath={ecupath or '?'}")
            if interface and interface.upper() != "STD:OBD" and not mark:
                warn(f"{here} has Interface={interface}: if this directory ends up "
                     f"earlier in PATH, K+DCAN will stop working")
    return winner.parent if winner.name.upper() == "BIN" else winner


def scan_firmware(roots: list[str], manifest: Path) -> None:
    """The manifest is checked by hash: filenames in an installation differ from ours."""
    head("Proprietary files: lookup by manifest hash")
    table = json.loads(manifest.read_text(encoding="utf-8"))["files"]
    by_size: dict[int, list[str]] = {}
    for name, meta in table.items():
        by_size.setdefault(meta["size"], []).append(name)

    found: dict[str, list[str]] = {}
    size_seen: set[int] = set()
    hashed = 0
    for root in roots:
        if not Path(root).exists():
            warn(f"directory {root} does not exist — skipped")
            continue
        for dirpath, _dirs, filenames in os.walk(root):
            for fn in filenames:
                path = Path(dirpath) / fn
                try:
                    size = path.stat().st_size
                except OSError:
                    continue
                if size not in by_size:
                    continue
                hashed += 1
                size_seen.add(size)
                digest = sha256(path)
                for name in by_size[size]:
                    if table[name]["sha256"] == digest:
                        found.setdefault(name, []).append(str(path))

    say(OK, f"hashed: {hashed}; matched entries: "
            f"{len(found)} of {len(table)}")
    for name in sorted(found):
        say(OK, f"{name} <- {found[name][0]}"
                + (f" (copies: {len(found[name])})" if len(found[name]) > 1 else ""))

    # A file with matching size but a different hash is another version/localization,
    # not a missing file: do not confuse them, the conclusions differ.
    other_version = [n for n in sorted(set(table) - set(found))
                     if table[n]["size"] in size_seen]
    absent = [n for n in sorted(set(table) - set(found))
              if table[n]["size"] not in size_seen]
    if other_version:
        warn(f"different version ({len(other_version)}): "
             + ", ".join(f"{n} ({table[n]['size']} B)" for n in other_version))
        print("       Size matches, contents do not: a different revision is on")
        print("       disk. Check docs/research if you rely on these files.")
    if absent:
        warn(f"missing ({len(absent)}): {', '.join(absent)}")
        print("       Look for them in your SP-Daten/NCS/WinKFP installation and copy")
        print("       to local-firmware/ — after that "
              "`python tools/check_firmware/check_firmware.py` will work")


# ---------------------------------------------------------------------------

def main() -> int:
    ap = argparse.ArgumentParser(
        description="EDIABAS/BMW Standard Tools environment check",
        formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--ediabas", help="installation directory (default C:\\EDIABAS)")
    ap.add_argument("--manifest", type=Path,
                    default=Path(__file__).resolve().parents[2] / "firmware-manifest.json",
                    help="manifest of proprietary files")
    ap.add_argument("--firmware-scan",
                    help="comma-separated directories: look up manifest files by hash")
    args = ap.parse_args()

    print("Environment check for reading BMW instrument cluster (KOMB87 / EDIABAS)")

    check_python()
    active = check_installations()
    root = find_ediabas(args.ediabas) or active
    ini, obd = check_ediabas(root)
    check_cable(obd, ini, root)
    check_sgdb(ini, root, args.manifest)
    check_tools(root)
    if args.firmware_scan:
        scan_firmware([r.strip() for r in args.firmware_scan.split(",") if r.strip()],
                      args.manifest)

    head("Summary")
    blocks = [t for s, t in problems if s == "bad"]
    warns = [t for s, t in problems if s == "warn"]
    if not blocks and not warns:
        print("  everything is in place — you can run "
              "`py -3-32 tools/flasher/kombi_read_flash.py --ident`")
        return 0
    print(f"  critical: {len(blocks)}, warnings: {len(warns)}")
    for text in blocks:
        print(f"    X {text}")
    for text in warns:
        print(f"    ! {text}")
    if blocks:
        return 2
    print("\n  Warnings do not prevent bench verification, but without a cable "
          "`--ident` will not pass.")
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
