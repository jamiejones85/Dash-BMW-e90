# Step-by-Step Guide: Dump the Protected Region of the Instrument Cluster

The goal of this stage is to obtain the **16,384 bytes** at addresses
`0xFFC000–0xFFFFFF`: bootloader, CPU vectors, and programming monitor. This is
the artifact without which we can neither understand the signature check nor
design a bypass. Everything else (`SPEICHER_SCHREIBEN`, patch, generator) starts
after it.

**Stage risk: zero.** We only read; we write nothing.

---

## Why Start in the Car Instead of on the Bench

The first test answers exactly one question: **does the cluster return the
`FLASH` segment via the standard job `SPEICHER_LESEN`?** The bootloader is not
tied to VIN or mileage, so the cluster **already installed in the car** is
sufficient to answer this. A donor unit and bench setup are not needed for this
step — we will only hook them up if necessary.

---

## What You Will Need

* a Windows PC with BMW Standard Tools installed;
* a K+DCAN cable;
* a vehicle with ignition turned on;
* 20–30 minutes.

---

## Step 0. Verify That the Communication Channel Already Works

This is the most important step: if INPA does not work, the script will not
work either, and you need to troubleshoot here rather than in Python.

1. Connect the K+DCAN cable to the OBD-II port and turn **ignition on** (do not
   start the engine).
2. Launch **INPA** → select your chassis → **Kombi** → read something simple
   (terminal status, mileage, version).

**Readiness criterion:** INPA displays data from the instrument cluster.

If it does not:

* ensure the FTDI driver is installed and the COM port properties have
  **Latency Timer = 1 ms** set — without this, timeouts will occur;
* check that the COM port number in `C:\EDIABAS\BIN\OBD.INI` (`[OBD]` section,
  `Port` key) matches the actual port;
* make sure ignition is on;
* make sure the cable is switched to **D-CAN** mode (for E9x after ~03/2007).

> **Where things live.** `EDIABAS.INI` defines the interface and ECU directory —
> in this installation the section is `[Configuration]` (`Interface=STD:OBD`,
> `EcuPath=C:\EDIABAS\ECU`). **There is no COM port in `EDIABAS.INI`**: when
> `Interface=STD:OBD`, the port is read from `OBD.INI`, section `[OBD]`. Both
> files live in `C:\EDIABAS\BIN`. Edit only `OBD.INI`, and only if the port does
> not match: everything else is already right if INPA/WinKFP/NCS Expert worked
> with this car — do not break the configuration.

---

## Step 1. Install 32-bit Python

You specifically need **32-bit**: the `pydiabas` library loads `api32.dll`,
which is 32-bit.

1. Download the **Windows installer (32-bit)** from python.org.
2. Verify:

```
py -3-32 -V
```

It should print a version number. If the command is not found, 32-bit Python was
not installed.

---

## Step 2. Install pydiabas

```
py -3-32 -m pip install pydiabas
```

---

## Step 3. Set Up the Script and Check the Environment

Copy `kombi_read_flash.py` to Windows, for example into `C:\kombi\`.

```
cd C:\kombi
py -3-32 kombi_read_flash.py --check
```

Expected result — all checks pass with no exclamation marks. If it says
`api32.dll not found in PATH`:

* add `C:\EDIABAS\BIN` to the `PATH` environment variable;
* **close and reopen** the cmd window (otherwise `PATH` will not be reloaded).

> **Python 3.8+ quirk.** `ctypes.WinDLL("api32.dll")` by bare name fails with
> "the specified module or one of its dependencies could not be found" even when
> the directory is in `PATH`: DLL dependencies are searched using the loader
> search directory list rather than `PATH`. This does not affect `pydiabas`,
> which passes the full path from `ctypes.util.find_library`; in your own
> `ctypes` code, do the same or call `os.add_dll_directory(r"C:\EDIABAS\BIN")`.

### Full Chain Verification

`--check` checks only Python and `pydiabas`. Everything else — the EDIABAS
installation, port, cable driver, and cluster SGBD — is checked by
`check_bmw_env.py`.

If you are working from `C:\kombi`:
```
cd C:\kombi
py -3-32 check_bmw_env.py
```

If you are running directly from the repository root (`Dash-BMW-e90`):
```
py -3-32 tools/flasher/check_bmw_env.py
```

It reads `EDIABAS.INI` and `OBD.INI`, compares the configured port against the
COM ports that actually exist, locates the cable in the registry
(FTDI/CH340/CP210x) along with its `LatencyTimer`, verifies `KOMB87.prg` in
`EcuPath`, and compares its hash against `firmware-manifest.json`. The script
**does not query the cluster** — neither the car nor the cable is required for
this check.

Exit codes: `0` — everything is in place; `1` — warnings (most commonly "no COM
ports found," meaning the cable is unplugged); `2` — critical, it will not work.

Useful flags:

```
--ediabas "D:\EDIABAS"                     alternate installation directory
--firmware-scan "G:\SP-DATEN 67.1"         where to search for manifest files
```

`--firmware-scan` searches for proprietary files **by hash rather than by
name**: in an SP-Daten installation they live under different paths
(`E89\data\HKOML2\9316169A.0pa`, `E53\ecu\KOMB87.prg`) and with different names
than in the manifest. It also distinguishes "file missing" from "different file
version" — this matters because `.DAT`/`.HIS`/`.HWH` from different SP-Daten
releases have the same size but different contents.

---

## Step 4. Verify Communication with the Cluster

Writes nothing; only reads identification data.

```
py -3-32 kombi_read_flash.py --ident
```

Expected result: the line `ECU identified: KOMB87` followed by fields
`ID_BMW_NR`, `ID_HW_NR`, `ID_SW_NR_FSV`, and others.

The script automatically tries ECU names (`KOMB87`, `KOMBI`, and their `.PRG`
variants), so you do not need to guess.

If an error occurs — **copy the entire text**, it is informative: EDIABAS
returns both the code and the description.

---

## Step 5. Dump the Region

```
py -3-32 kombi_read_flash.py --segment LAR --start 0xFFC000 --end 0x1000000 --out boot.bin
```

> **Important:** on E90, specifically use `--segment LAR` (the default). The
> `FLASH` segment is rejected by the cluster with `NRC 0x12 (InvalidFormat)`.
> The safe chunk size is 128 bytes (set by default; at 254 the K-CAN buffer
> overflows).

This is 128 calls and takes about 1–2 minutes. Progress is printed for each
block. On each failed call the script performs up to two retries.

At the end the script automatically prints a content check:

* percentage of `0xFF` and `0x00` bytes;
* the first 32 bytes of the range;
* the tail of the range (near `0xFFFFF0`).

**How to tell if it succeeded:** the tail **must not** be solid `0xFF` — that is
where the vector table lives on F2MC-16LX. If the entire range is `0xFF`, it
means the microcontroller hardware-protects Flash reads over OBD in application
mode (which was indeed confirmed on a real E90 unit, closing H1).

Two files are created:

* `boot.bin` — 16,384 bytes;
* `boot.manifest.json` — which addresses were actually read and where errors
  occurred.

---

## Step 6. Send the Result

`boot.bin` and `boot.manifest.json`. The manifest immediately shows whether the
dump is complete or has gaps — this affects analysis.

---

## If `FLASH` Is Not Returned

First make sure the job itself works at all by reading a different segment:

```
py -3-32 kombi_read_flash.py --segment NVRAM --start 0x000000 --end 0x000100 --out nvram_probe.bin
```

Interpretation:

| Result | What it means |
|---|---|
| `NVRAM` reads, `FLASH` does not | the `FLASH` segment is locked from reading by the application → bench setup or programmer required |
| nothing reads | communication problem, not a segment problem — go back to Step 0 |
| `FLASH` reads, but all `0xFF` | try `--segment FLASHX`, then `LAR` and `ROMX` |

Trying other segments is simply repeating the command with a different
`--segment`:

```
py -3-32 kombi_read_flash.py --segment FLASHX --start 0xFFC000 --end 0x1000000 --out boot_flashx.bin
```

---

## Bench Setup (Only If In-Car Fails)

On E9x the instrument cluster sits on **K-CAN**, not D-CAN. Therefore, on the
bench:

* power: `Kl.30` (+12 V), `Kl.31` (ground), `Kl.15` (ignition — without it the
  cluster may not wake up);
* bus: **K-CAN H/L, 100 kbps** — pins are taken from the cluster connector, not
  from OBD (OBD carries D-CAN, which connects to the cluster through a gateway
  rather than directly);
* **120 Ω** termination at the ends of the bus — without it "the bus stays
  silent";
* the K+DCAN cable must be switched into 100 kbps mode — this is not
  "out-of-the-box" behavior.

The wiring diagram is in Rheingold/ISTA on your disk.

---

## What NOT to Do at This Stage

* **Do not run** `SPEICHER_SCHREIBEN`, `FLASH_LOESCHEN`, `FLASH_SCHREIBEN*`,
  or `AUTHENTISIERUNG_START`. Writing is a separate stage with separate risk.
* Do not interrupt power during reading.
* Do not read `0xFFC000` using `--segment NVRAM` — that is a different segment;
  you will get garbage or an error.

---

## What Comes Next

1. I will analyze `boot.bin` with the project tools (`f2mc_cfg.py`,
   `f2mc_disasm.py`) and locate the `$31` routine dispatcher — it should handle
   ID `$02` (ClearMemory), `$07` (RequestForAuthentication), `$08`
   (ReleaseAuthentication), `$09` (CheckSignature), and `$0A` (status).
2. From there — the signature verification code and the **table of verified
   ranges**. This is the central question: if the table is not covered by the
   signature, the same path used by `xHP` and `MHD` opens up.
3. In parallel, without hardware: mapping the 40 pointers at
   `0xFFBF50–0xFFBFEF` to those routines.

---

## Note on C09 (Important for 8 Gears)

The fact that C09 does not fit every cluster does not make it useless — on the
contrary. **C09 contains a ready-made 8-gear implementation** (`D1..D8`,
`S1..S8`, `M1..M8`, character generator plus CAN decoder), and we **already
have it** in the HKOML2 images (`9280355A`, `9283869A`, `9316169A`). That means
we need C09 not as something to flash directly, but as a **reference
implementation** from which 8HP support can be ported into a custom build for a
specific board. That is exactly the job for the future "generator" and yet
another reason to dump the bootloader: without it, we cannot tell what exactly
is verified on the bytes we plan to patch.
