# Dash-BMW-e90

> **🌐 [rzhavoezubilo.github.io/Dash-BMW-e90](https://rzhavoezubilo.github.io/Dash-BMW-e90/)** —
> the highlights of the project in one place: an interactive emulator of the
> cluster display, a reference of diagnostic jobs and firmware addresses, and
> the UART wiring guide for dumping the MCU flash.

Projects centered on the BMW E90 instrument cluster and displaying arbitrary
parameters on it.

Cluster: **KMBI_PL2** family (`HKOML2`, `BKOML2`, `DKOML2`, `KOMBL2`),
**Fujitsu/Spansion MB90F395HA** microcontroller (F2MC-16LX, 512 KB flash
at `0xF80000–0xFFFFFF`), diagnostic SGBD **`KOMB87.prg`**.

---

## Goal

Software that makes it possible to **flash custom firmware into the cluster
over a cable, without a hardware programmer** — the same class of product as
`xHP Flashtool` (custom firmware for ZF automatic transmissions over D-CAN)
and `MHD Flasher` (N54/N55 engines over OBD).

What the custom firmware should be able to do:

1. display **all available parameters** on both the upper and lower sections of the screen;
2. change gear indication: not just `D`/`S`, but `D1…D6`, `S1…S6`;
3. display **8 gears** — a requirement for the ZF 8HP transmission swap;
4. in the future — a **firmware generator**: the user selects their cluster
   (the program reads its version automatically), checks the desired parameters,
   and gets a ready-to-flash image.

**What this project does NOT do:** it does not brute-force or crack BMW's RSA
signing keys. The problem is in a different class: finding what **the signature
does not cover** (an uncovered memory range or an uncovered range table). That
is how commercial BMW flashers work.

---

## Status

The project is in the **reverse-engineering** phase. Reading and understanding
are possible; writing to the cluster is not yet implemented.

What has already been established:

* the protected region `0xFFC000–0xFFFFFF` (bootloader and CPU vectors) is
  **not written by any** stock `.0pa`/`.0ba` update file — so it must be
  dumped directly;
* the flashing protocol has been reversed from the SGBD: services
  `$23`/`$34`/`$36`/`$3D`, routines `$31` → `$02` ClearMemory,
  `$07` RequestForAuthentication, `$08` ReleaseAuthentication,
  `$09` CheckSignature, `$0A` status;
* there are **two separate signatures** — `PAF` (Programm) and `DAF` (Daten);
* D-CAN transport is handled by the `K+DCAN` cable itself; the host only needs
  BMW-FAST at 115200 8N1.

The immediate next task is dumping `0xFFC000–0xFFFFFF`:
[`docs/research/INSTRUCTION_READ_FLASH.md`](docs/research/INSTRUCTION_READ_FLASH.md).

---

## Structure

```
docs/                       Reverse-engineering results — the core of the project
  BMW_KOMBI_PL2_RESEARCH.md          consolidated reference for the PL2 platform
  BMW_KOMBI_FLASHER_PLAN.md          analysis, attack surface, roadmap
  D-CAN_TRANSPORT_RESEARCH.md        K+DCAN cable protocol, BMW-FAST
  BMW_KOMBI_PL2_BOOTLOADER_SIGNATURE_RU.md   BMW signing schemes, public exploits
  article/
    drive2_gear_box_article.html     finished Drive2 article with all updates
  research/
    ANALYSIS_NOTES.md                detailed reverse-engineering log (read first)
    HANDOFF.md                       summary of the log
    KOMB87_JOBS.md                   133 documented SGBD jobs (out of 140)
    KOMB87_SGBD_FINDINGS.md          SGBD breakdown: segments, routines, telegrams
    INSTRUCTION_READ_FLASH.md        step-by-step guide for Windows
    disasm/                          listings of key jobs

can-display/                Module for displaying parameters on a physical screen (Arduino / PlatformIO)
  src/, lib/, include/               MCU firmware, K-CAN and PT-CAN handlers
  cad/, docs/enclosure/              3D models and enclosure drawings (SCAD, STL, SVG)
  docs/                              CAN signal documentation, pinout

tools/                       All helper programs, one subdirectory per tool
  flasher/                          Application: reading and (eventually) writing
    check_bmw_env.py                   environment check: Python, api32.dll, EDIABAS,
                                       OBD.INI, COM port, cable, cluster SGBD
    kombi_read_flash.py                memory reading via EDIABAS api32.dll
  re/                                Firmware and SGBD decoders
    parse_ihex.py                      .0pa/.0ba → memory map
    dump_flat.py, diff_hex.py          image utilities
    f2mc_disasm.py                     F2MC-16LX instruction decoder
    f2mc_cfg.py                        recursive disassembler / function finder
    f2mc_batch.py, f2mc_family.py      batch analysis and family comparison
    f2mc_compare.py, f2mc_pairdiff.py  structural build comparison
    f2mc_icalls.py                     indirect call analysis
    sgbd_disasm.py                     SGBD (.prg) job disassembler
  check_firmware/
    check_firmware.py                  verify local images against the manifest
  patcher/, fujitsu_uart_flasher/,
  bitmap_tool/, bench_cluster_emulator/,
  ui_simulator/                      other utilities (see their READMEs)
  site/                              data generators for the website (see below)

site/                        Static website (GitHub Pages) — reference,
                             display emulator, UART wiring diagram. index.html,
                             reference/, emulator/, uart/. Some pages are
                             generated (see "Website" below) — do not edit by hand.

tests/                       Unit tests for tools/ (pytest)

firmware-manifest.json      SHA-256 checksums of images NOT stored in the repository
```

---

## What Is Not in This Repository

**Firmware images and SP-Daten files are not here and never will be.** `.0pa`,
`.0ba`, `KOMB87.prg`, `*.DAT`, `*.HIS`, and `*.HWH` are BMW property and may
not be redistributed. Vendor manuals are omitted for the same reason.

Instead, the repository contains [`firmware-manifest.json`](firmware-manifest.json)
with their SHA-256 checksums so results remain reproducible.

Place your own copies (from your BMW Standard Tools installation or SP-Daten
package) into `local-firmware/` and verify them:

```bash
python tools/check_firmware/check_firmware.py --list     # what is expected
python tools/check_firmware/check_firmware.py            # verify local-firmware/
```

---

## Quick Start

### Analysis Tools

Pure Python, no external dependencies. `sgbd_disasm.py` additionally uses the
SGBD container parser from [BimmerDaten](https://github.com/zer02dev/BimmerDaten):

```bash
git clone https://github.com/zer02dev/BimmerDaten
cd tools/re
python3 sgbd_disasm.py <path>/KOMB87.prg --list
python3 sgbd_disasm.py <path>/KOMB87.prg --job SPEICHER_LESEN
python3 f2mc_cfg.py <path>/9316169A.0pa --range 0xF9C000,0xFF0000 --json out.json
```

### Reading Cluster Memory

Requires **Windows**, BMW Standard Tools installed, and **32-bit Python**
(`pydiabas` loads the 32-bit `api32.dll`):

```bash
py -3-32 -m pip install -r tools/flasher/requirements.txt

# entire environment: Python, pydiabas, api32.dll, EDIABAS.INI, OBD.INI,
# COM port, cable driver, cluster SGBD in EcuPath
py -3-32 tools/flasher/check_bmw_env.py

# verify proprietary files against the manifest (by SHA-256: filenames in an
# SP-Daten installation differ from ours, so matching is done by content)
py -3-32 tools/flasher/check_bmw_env.py --firmware-scan "G:\SP-DATEN 67.1"

py -3-32 tools/flasher/kombi_read_flash.py --check
py -3-32 tools/flasher/kombi_read_flash.py --ident
py -3-32 tools/flasher/kombi_read_flash.py --segment LAR \
    --start 0xFFC000 --end 0x1000000 --out boot.bin
```

`check_bmw_env.py` checks the BMW Standard Tools installation; `--check` in
`kombi_read_flash.py` checks only Python and `pydiabas`. Exit codes:
0 — everything is in place, 1 — warnings (most commonly the cable is not
connected), 2 — critical, cannot proceed. The script does not query the cluster.

Detailed step-by-step instructions, including a K-CAN bench setup:
[`docs/research/INSTRUCTION_READ_FLASH.md`](docs/research/INSTRUCTION_READ_FLASH.md).

### Development: Lint and Tests

```bash
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements-dev.txt

ruff check tools tests   # static analysis
pytest -q                # unit tests (tests/)
```

CI (GitHub Actions, `.github/workflows/ci.yml`) runs both steps on every push
and pull request on Python 3.10 and 3.12. Tests cover pure logic
(`tools/re/parse_ihex.py`, `dump_flat.py`, `diff_hex.py`, `f2mc_disasm.py`,
`tools/check_firmware/check_firmware.py`) — everything that does not require
Windows, EDIABAS, or a connected cable.

---

## Website

The static website in [`site/`](site/) is a public reference layer on top of
`docs/`: a searchable SGBD job table, a KWP2000 service map, known patch
addresses, a cluster display emulator, and a UART wiring diagram. It is
published to GitHub Pages by the [`pages.yml`](.github/workflows/pages.yml)
Actions workflow on push to `main`
(after a **one-time manual setup**: Settings → Pages → Build and
deployment → Source → **GitHub Actions** — the workflow itself cannot enable
Pages via CLI).

Some pages are **generated** from sources that remain the source of truth
(the markdown reverse-engineering log, `tools/ui_simulator/`) — after editing
them, rebuild the site:

```bash
python3 tools/site/build_jobs_data.py   # docs/research/KOMB87_JOBS.md -> site/reference/jobs-data.js
python3 tools/site/sync_emulator.py     # tools/ui_simulator/index.html -> site/emulator/simulator.html
```

CI checks that both files are in sync (`--check`) on every push/PR — if
someone edits a source and forgets to rebuild the site, the build will fail.

To view locally without a server, simply open `site/index.html` in a browser
(the site is completely static, with no dependencies or build step).

---

## Related Projects

* [**bmw-e90-can-display**](https://github.com/RzhavoeZubilo/bmw-e90-can-display) —
  a separate project: an auxiliary display on an Arduino Nano that listens to
  PT-CAN/K-CAN and shows temperatures and voltage. Separate repository because
  it is standalone firmware with its own lifecycle.
* [DBC-mega-merge](https://github.com/Maseg535/E90-and-e8x-DBC-mega-merge-project) —
  E9x CAN signal definition database.
* [BimmerDaten](https://github.com/zer02dev/BimmerDaten) — EDIABAS `.prg` parser.
* [EdiabasLib](https://github.com/uholeschak/ediabaslib),
  [ediabasx](https://github.com/emdzej/ediabasx) — transport and VM implementations.

All of these are used as external dependencies rather than vendored into this repository.

---

## License

**GNU GPL-3.0** (see [LICENSE](LICENSE)).

This is not a formality: `tools/re/sgbd_disasm.py` uses the SGBD container
parser from BimmerDaten, which is a port of BimmerDis based on ediabaslib —
both licensed under GPL-3.0. Using that module makes the entire work a
derivative work, so the license was chosen deliberately and matches the
neighboring projects.

---

## Risk Warning

* **Do NOT run `SPEICHER_SCHREIBEN`, `FLASH_LOESCHEN`, or `FLASH_SCHREIBEN*`**
  until the recovery model is fully understood: a failed write can brick the
  cluster, and there is no recovery programmer available.
* All write experiments must be performed **only on a donor cluster**.
* The bootloader region `0xFFC000–0xFFFFFF` must never be overwritten under
  any circumstances until it has been fully analyzed.
