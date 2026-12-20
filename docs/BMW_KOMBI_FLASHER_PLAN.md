# Custom Firmware Flasher Application for the BMW KMBI_PL2 Instrument Cluster over D-CAN

**Project analysis and development plan.**
Target: BMW PL2 instrument clusters — `HKOML2`, `DKOML2`, `BKOML2`, `KOMBL2`
(E8x / E9x / E84 / E89), MCU **Fujitsu/Spansion MB90F395HA** (F2MC-16LX,
512 KB flash @ `0xF80000–0xFFFFFF`, 30 KB RAM).
Diagnostic SGBD: **`KOMB87.prg`**. Flashing script: **`08FLASH 8.01`**
(`080100HKOML2.ipo` / `080101DKOML2.ipo`).

This document relies solely on artifacts located in this project, plus explicitly
marked external sources. Everything that is a hypothesis is marked
"**hypothesis**"; everything else is a reproducible fact stating how it is
verified.

---

## Goal and Scope (confirmed by owner)

**Goal:** software capable of flashing **custom firmware
to the KMBI_PL2 instrument cluster over a cable, without a programmer** — the same product class
as `xHP Flashtool` (custom firmware for ZF 6HP/8HP transmissions over D-CAN) and
`MHD Flasher` (N54/N55 engines over OBD).

**What we are NOT doing:**

* we do not brute-force or break BMW RSA signing keys;
* we do not attempt to bypass `AUTHENTISIERUNG` head-on as an end in itself;
* we do not write our own flash stack from scratch if it can be avoided (§ 7.1).

**What this fundamentally changes.** `xHP` and `MHD` work **not** because they
broke cryptography, but because they exploit **unsigned
regions** — a documented attack class (MSD80/81, § 10.2): the signature
does not cover the entire image, only ranges from a table, and **the table itself is not
covered by the signature**. Thus, our task is not cryptanalysis, but **finding what the signature
does not cover**: an uncovered range, an uncovered range table, or
a patched bootloader. This is precisely hypothesis **H2** of the plan and precisely what
commercial flashers do.

**Implication for expectations:** this project is in the same class as `xHP`/`MHD`,
not in the "break RSA-1024" class. This substantially improves the odds.

**Scope (refined by owner):**

* **Target clusters — the entire PL2 lineup**: `HKOML2`, `BKOML2`, `DKOML2`, `KOMBL2`.
* **Environment for initial experiments** — a Windows PC with
  BMW Standard Tools (EDIABAS) installed.
* **What the custom firmware should do:**
  1. display **all available metrics** in both the upper and lower sections of the display;
  2. change the gear indicator: not just `D`/`S`, but `D1…D6`, `S1…S6`;
  3. display **8 gears** — a requirement for the ZF 8HP transmission swap;
  4. **strategic goal — a "firmware generator"**: the user selects their
     cluster (the program reads its version automatically), checks the desired
     options, and receives the firmware.

---

## 0. Executive Summary

1. **The stock flashing path is locked down.** Any flash modification breaks
   `FLASH_SIGNATUR_PRUEFEN`; before writing, `AUTHENTISIERUNG`
   (challenge-response) is mandatory. A custom image cannot be flashed via WinKFP/E-Sys.
2. **The barrier is specifically the signature, not authentication.** The `AUTHENTISIERUNG` secret
   *must* reside in `KOMB87.prg` (authentication runs offline, on every
   machine with WinKFP) — meaning it is recoverable. The private key for
   `NG_SIGNATUR_PRUEFEN` is held only by BMW. However, bypassing authentication remains
   a **necessary gate** for any write, so both tasks are required.
   **A second, independent barrier:** resident code with CPU vectors lives at
   `0xFFC000–0xFFFFFF`, which is **missing from all** 14 available
   `.0pa`/`.0ba` files. For some strategies, dumping it is not mandatory (H2 operates on
   the signature range table inside the application, which we do have), but for a
   "bootloader exploit" in the strict sense, it is mandatory.
3. **However, a nontrivial and apparently underestimated artifact was found:**
   `DKOML2/H01028K_0102FH.0ba` is **not** a chunk of application firmware
   (only 3 % overlap with `.0pa`), but a small standalone program
   (25,280 bytes) with its **own vector table**, where 38 out of 40 entries
   point to a single stub `0xF869D7` (entry 0 = `0xFFFFFFFF`, entry 9 =
   `0xF869D1`). This is either a **temporary programming kernel**
   ("flash kernel") or the **image of the bootloader itself (BSU)** — in either case,
   it is an executable image accepted by the cluster, and the KOMBI bootloader
   **is rewritable** (unlike C167 with mask-ROM). See § 4.3 and § 5, H4.
4. **Four paths**, ordered by "odds / cost":
   **(A)** reading `0xFFC000+` via the standard memory service `SPEICHER_LESEN` — yields a
   bootloader dump over D-CAN;
   **(B)** an MSD80-style "uncovered range" attack — **no keys required**,
   a candidate "pocket" (`0xFB9FF0–0xFBBFFF`, 8,208 B) has already been found;
   **(C)** patching the `.0ba` flash kernel;
   **(D)** a bootloader exploit proper in the strict sense.
   Paths **A and B** should be tested first: A — because it is cheap, B — because
5. **`komb87.prg` — ✅ OBTAINED AND ANALYZED** (4 versions available,
   including SP-Daten E89 v69.0, Rheingold, and Bimmergeeks in `прошивки приборок/SGBD/`).
   The files have been decoded, and all 140 jobs (133 documented in the SGBD + 7 undocumented) and exact KWP2000 telegrams of the flash procedures
   have been extracted into `KOMB87_SGBD_FINDINGS.md` and `KOMB87_JOBS.md`.


## 1. Inventory: What Is Already in the Project

### 1.1. Firmware Files (Intel HEX, plain ASCII, no container encryption)

| Directory | Files | Comment |
|---|---|---|
| `прошивки приборок/HKOML2/` | 10 × `.0pa`, `HKOML2.DAT`, `.HIS`, `.HWH` | High, 10 HW variants |
| `прошивки приборок/DKOML2/` | 4 × `.0pa`, **`H01028K_0102FH.0ba`**, `DKOML2.DAT`, `.HIS`, `.HWH` | DKG, 4 HW variants |
| `080100HKOML2.ipo`, `080101DKOML2.ipo` | `08FLASH 8.01` flashing scripts | differ by **exactly one byte** at offset `0x8046` (ECU type string, `H`↔`D`; verified with `cmp -l` 2026-10-24) → authentication logic is identical for both variants |
| `10flash.prg` | generic EDIABAS flash parameters (BIP 06.04.00) | not KOMBI-specific |

Control tables: `*.DAT` = Zusbauvorschrift (ZB-NR, TYP-NR, HW-NR, IX,
SW-NR), `*.HIS` = firmware history, `*.HWH` = hardware history.

### 1.2. Research Documentation

| File | Size | Contents |
|---|---|---|
| `BMW_KOMBI_PL2_RESEARCH.md` | 166 lines | consolidated technical reference (HW, classification, gear frame, C09/8HP, retrofit) |
| `прошивки приборок/HANDOFF.md` | 2914 lines | reverse-engineering log: framed/frameless gear display, descriptor engine, rendering, ADC, coolant temp |
| `прошивки приборок/ANALYSIS_NOTES.md` | 3286 lines | same, in greater detail (read first) |
| `прошивки приборок/KOMB87_JOBS.md` | 163 lines | **133 documented `komb87.prg` jobs** (out of 140 in the file; 7 undocumented in SGBD) with addresses and classification |
| `прошивки приборок/KOMB87_SGBD_FINDINGS.md` | — | **analysis of the obtained SGBD:** segment codes, routine IDs, telegrams, authentication modes, PAF/DAF |
| `BMW_KOMBI_PL2_BOOTLOADER_SIGNATURE_RU.md` | 517 lines | external research report: BMW signing schemes, public exploits, claim→status matrix, references (§ 10.7) |
| `D-CAN_TRANSPORT_RESEARCH.md` | — | external research report: byte-level host↔K+DCAN cable format, BMW-FAST, CAN addressing, existing implementations, architecture (§ 7) |

### 1.3. Tools (`прошивки приборок/tools/`)

- `parse_ihex.py` — `.0pa`/`.0ba` → memory map + segments. **Verified in this analysis.**
- `sgbd_disasm.py` — **SGBD job disassembler** (`.prg`): instruction addresses,
  resolved branch targets, decrypted byte dump. Wrapper around
  `decoderPrg.py`, added in this analysis. Used to analyze `komb87.prg`.
  `python3 sgbd_disasm.py SGBD/KOMB87_spdaten69.prg --job SPEICHER_LESEN`
- `kombi_read_flash.py` — **cluster memory reader via EDIABAS** (`api32.dll`
  + `pydiabas`): `SPEICHER_LESEN` job in a loop, raw `.bin` + coverage manifest,
  `--check` and `--ident` modes. Windows + 32-bit Python.
  `python kombi_read_flash.py --segment FLASH --start 0xFFC000 --end 0xFFFFFF --out boot.bin`
- `dump_flat.py` — `.0pa` → flat binary (gaps = `0xFF`).
- `diff_hex.py` — byte-by-byte diff over a range.
- `f2mc_disasm.py` — F2MC-16LX instruction decoder. Completeness: `0x00–0x7F`
  (fixed + `0x6C` bit ops + `0x70–0x7F` addressing) — reliable; `0x6E`/`0x6F`
  (block transfers, extended ALU) — mnemonic only.
- `f2mc_cfg.py` — recursive disassembler/function finder. **Verified:**
  on the `0xFD0000–0xFE0000` window of `9316169A.0pa`, it finds 1110 functions,
  69,371 instructions.
- `f2mc_batch.py`, `f2mc_family.py`, `f2mc_compare.py`, `f2mc_pairdiff.py`,
  `f2mc_icalls.py` — batch analysis and cross-family DKOML2 ↔ HKOML2 comparison.
- `tools/F2MC-16LX/` — local clone of the Ghidra module
  [mehmooda/F2MC-16LX](https://github.com/mehmooda/F2MC-16LX) (SLEIGH spec,
  source of truth for the opcode table). For full analysis — escalate to
  headless Ghidra.

### 1.4. Related Projects Being Reused

- `BimmerDaten/decoderPrg.py` — **`.prg` decoder (BEST/1, XOR 0xF7)**.
  Used to produce `KOMB87_JOBS.md`. GPL-3.0, Python.
- `bmw-e90-can-display/` — Arduino project: `lib/Diag` constructs
  **single-frame ISO-TP requests** `0x600`/`0x608`, `lib/PtCan`, `lib/KCan`,
  `docs/diag-jobs.md` (**how to extract telegrams from SGBD**),
  `tools/sgbd_extract.py`.
- `DBC-mega-merge/` — BMW signal DBC database.
- `BimmerDaten/trc_coding.py`, `database.py` — FSW/PSW coding.

Note: **there is no ready-made D-CAN transport in the project.** Everything
available consists of a PT-CAN/K-CAN sniffer on MCP2515 and PC tools running
via EDIABAS. The application will have to be built from scratch or on top of `EdiabasLib` (see § 7).

---

## 2. How Flashing Works Today (Full Chain)

```
WinKFP  ──►  EDIABAS  ──►  K+DCAN cable  ──►  D-CAN 500 kbps  ──►  KOMBI
   │            │
   │            └─ script 08FLASH 8.01 (.ipo), 18 jobs
   └─ Zusbauvorschrift: HW-NR → exactly one .0pa
```

Job order in `.ipo` (from strings in the file itself, full list of 18):

| # | Job | Purpose |
|---|---|---|
| 1 | `UProgLesen` | read U-Prog |
| 2 | `GetDiagProt` / `SetDiagProt` | select diagnostic protocol (switch to D-CAN) |
| 3 | `SetEcuAdr` | ECU address |
| 4 | `VersionInfo` / `Ident` / `FehlerLoeschen` | identification |
| 5 | `AifLesen` / `HwReferenzLesen` / `DatenReferenzLesen` | AIF, HW- and Daten-Referenz |
| 6 | `ZifLesen` / `ZifBackupLesen` | Zulieferer-Info-Feld and its backup |
| 7 | **`PhysHwNrLesen`** | physical HW-NR → image selection |
| 8 | **`Authentisierung`** | `SERIENNUMMER_LESEN` → `AUTHENTISIERUNG_ZUFALLSZAHL_LESEN` → `AUTHENTISIERUNG_START` |
| 9 | **`LoescheFlash`** | `NG_FLASH_LOESCHEN`, wait `RoutineNotComplete` → OKAY |
| 10 | **`FlashSchreiben`** | `FLASH_SCHREIBEN_XXL`, `FLASH_SCHREIBEN_ADRESSE`, `FLASH_BLOCKLAENGE_DATEN`, `BufferAuffuellen` |
| 11 | `FlashSchreibenEnde` | end write |
| 12 | **`PruefeSignatur`** | `NG_SIGNATUR_PRUEFEN`, wait `RoutineNotComplete` → OKAY |
| 13 | `SGReset` | `STEUERGERAETE_RESET` |

Key strings from `.ipo` confirming the authentication scheme:

```
SERIENNUMMER_LESEN, SERIENNUMMER
AUTHENTISIERUNG_ZUFALLSZAHL_LESEN (3;
AUTHENTISIERUNG   Authentisierungsart :
    Asymetrisch  T_SMA
    Symetrisch   T_SMB
    Simple       T_SMC
  Key :  Schluessellaenge
NG_AUTHENTISIERUNG_START
```

That is: the ECU returns a random number; the tester replies with a signature; **the mode
(`SMA`/`SMB`/`SMC`) and key length are parameters**, not constants.

---

## 3. Three Barriers

### 3.1. `AUTHENTISIERUNG` (challenge-response)
`SERIENNUMMER_LESEN` → `AUTHENTISIERUNG_ZUFALLSZAHL_LESEN("3;0x<userID>")` →
`AUTHENTISIERUNG_START(<blob>)`. Judging by the documented BMW MS45 analog
(§ 10.1), the blob = EDIABAS header + **RSA-512 signature** (64 bytes) + `0x03`,
where the signature is computed as `MD5(userID ‖ serialNumber ‖ seed)^d mod n`.

### 3.2. `FLASH_SIGNATUR_PRUEFEN`
Called **after** writing as `$31` routine **`$09` CheckSignature** with
argument `BEREICH` ∈ {`Programm`, `Daten`}. From the `PROGRAMMIERSTATUS` table
in the SGBD, there are **two separate checks**:

| Code | Text |
|---|---|
| `0x05` | `Signaturprüfung PAF nicht durchgeführt` |
| `0x06` | `Signaturprüfung DAF nicht durchgeführt` |

**PAF** = Programm-Austausch-Datei, **DAF** = Daten-Austausch-Datei. This
structurally matches MS45, where the signature is called as `Daten;64` /
`Programm;64` — and this is the **basis for H2** (§ 5): if there are multiple checked
ranges specified by a table, it is critical whether the table itself is covered by the signature.
For KOMBI, no signature is publicly available — only BMW holds the key.

### 3.3. Authentication ≠ Signature — and This Changes the Entire Strategy

| | `AUTHENTISIERUNG` | `NG_SIGNATUR_PRUEFEN` |
|---|---|---|
| Who is verified | ECU verifies the **tester** | ECU verifies **its own firmware** |
| Where the secret lives | **On the tester** → must reside in `KOMB87.prg` (authentication runs offline, on every machine with ISTA/WinKFP) | **BMW** private key — does not exist anywhere |
| Recoverable? | **Yes, in principle**: since WinKFP authenticates without internet, the key material is in the SGBD | Only BMW — or bypass |
| What a bypass grants | right to **write** | right to **execute** |

**Implication to keep in mind:** bypassing `AUTHENTISIERUNG` by itself
is useless — `PruefeSignatur` is called in the same script and polled
in a loop until `RoutineNotComplete`, meaning it cannot be skipped. However, bypassing
authentication is a **necessary gate** for strategy B (§ 5, H4): flashing
a patched `.0ba`.

**Separate warning.** The sync byte `0x00` and response `0xC5` are
**Infineon C167** (MS42/MS43/ME7.x, BSL in mask-ROM), **not** F2MC-16LX.
For the MB90F395HA, no similar "entry byte" or commands like `0x0D` have been publicly
found. The C167 protocol must not be carried over to our cluster.

### 3.4. Protected Region and ABI
See § 4.1–4.3. Even with a signature, the bootloader cannot be overwritten — and that is precisely
where the vectors and, probably, the programming monitor live.

---

## 4. New Facts Obtained in This Analysis

### 4.1. Region `0xFFC000–0xFFFFFF` Is Not Written by Any File — Proven

Verified across **all 14** files (`4 × DKOML2 .0pa`, `9 × HKOML2 .0pa`,
`1 × .0ba`), `tools/parse_ihex.py`:

| Property | Value for all 14 files |
|---|---|
| maximum covered address | `0xFFBFEF` |
| bytes in `0xFFC000–0xFFFFFF` | **0** |
| "gap" at the end of each 64-KB bank (`0x…FFF0–0x…FFFF`) | **8 out of 8 banks** |
| low block `0x000000–0x00EFEF` | present only in DKOML2 (61,424 B) |

This is not a coincidence, but a structural property of the format. The region
`0xFFC000–0xFFFFFF` (16 KB) is a resident area that cannot be updated over OBD.
According to the F2MC-16LX documentation, the interrupt vector table is located
in the upper addresses (the [F2MC-16LX additional technical information](https://www.infineon.com/assets/row/public/documents/30/57/infineon-cy90880-series-f2mc-16lx-hardware-manual-additionaltechnicalinformation-en.pdf)
lists vector addresses such as `FFFFBA`), meaning **the CPU vectors fall
specifically inside the uncovered region**.

**Implication for the project:** we do not have the bootloader/monitor in hand.
We need to obtain it (see § 5, H1/H3) — without it, there is nothing to design
an exploit against.

### 4.2. Application ↔ Bootloader ABI Table: 40 Entries × 4 Bytes @ `0xFFBF50`

`0xFFBF50–0xFFBFEF` = exactly 160 bytes = **40 pointers × 4 bytes (LE, 24-bit)**.
Breakdown:

| File | "stub" (default) | Real handlers |
|---|---|---|
| `HKOML2/9316169A.0pa` | `0x00FB9FC8` | `0x00FDA504`, `0xFDA516`, `0xFDA528`, `0xFDA53A`, `0xFDA54C`, `0xFDA55E`, `0xFDA570`, `0xFDA582`, `0xFDA594` |
| `HKOML2/9168320A.0pa` | `0x00FAFFA8` | `0x00FD73E3` … `0x00FD7473` (9 total, stride `0x12`) |
| `DKOML2/9347674A.0pa` | `0x00F9FFF8` | `0x00FF0099`, `0xFF0075`, `0xFF0087`, `0xFF002D`, `0xFF003F`, `0xFF00CF`, `0xFF00AB`, `0xFF00BD`, `0xFF0009`, `0xFF001B` |
| **`DKOML2/H01028K_0102FH.0ba`** | `0x00F869D7` (38 entries) | `0x00F869D1` (entry 9) |

Entry 0 in every `.0pa` is `0xFFFFFFFF` — and in `.0ba` as well.
Re-verified against the file from the 2026-10-05 manifest: in `9316169A.0pa`
there are **12 unique values** — `0xFFFFFFFF`, two different stubs
(`0x00FB9FC8` for 29 entries and `0x00FB9FC2` for entry 9), and 9 real
handlers `0x00FDA504…0x00FDA594` with stride `0x12`. In `.0ba`, entry 9 is the
only one that does not lead into a trap: `0xF869D1: JMPP [0xF859C2]`, i.e., a
working indirect jump through a pointer inside the second segment of `.0ba`
itself. This is a ready-made entry point for analyzing its code (see § 4.3).

**Interpretation (hypothesis, high confidence).** This is a handler table
published by the application and read by the resident region: the CPU vectors in
`0xFFC000+` transfer control through it. There are exactly 40 entries, of which
9–10 are real handlers (the rest are stubs). The stability of its location
(`0xFFBF50`, the last 160 bytes of the application area) and the fact that it is
**the only non-code segment in `.0ba`** make this hypothesis convincing.

**Implication:** this is a contract that any custom firmware must satisfy. It
is also the most convenient point for a targeted patch (§ 5, H4).

**Clarification after SGBD analysis.** The routine IDs the cluster must service
are now known exactly (`$31` → `$02` ClearMemory, `$07`
RequestForAuthentication, `$08` ReleaseAuthentication, `$09` CheckSignature,
`$0A` status; plus `$23`, `$34`, `$36`, `$3D`). This makes the `0xFFBF50` table
identifiable: search the firmware for the dispatcher matching these IDs and map
its handlers to the 9–10 "real" table entries. It looks like this is actually
the `NG_*` routine dispatch table, not simply interrupt vectors.

### 4.3. `.0ba` — Not an Application Fragment, but a Separate Program

Comparing `H01028K_0102FH.0ba` against each of the 4 DKOML2 `.0pa` files across
its own ranges (`0xF80000–0xF83820`, `0xF84050–0xF86A50`, `0xFFBF50–0xFFBFF0`):
**3% match** (882–913 out of 25,280 bytes). That is, `.0ba` is neither a
"piece" of the application nor an incremental delta of it.

What it writes:

| Segment | Length |
|---|---|
| `0xF80000–0xF8381F` | 14,368 |
| `0xF84050–0xF86A4F` | 10,752 |
| `0xFFBF50–0xFFBFEF` | 160 (vector table, **written last**) |

File header:
```
;Austausch-Datei    Programm
$REFERENZ 01028K0F130S H
$BSU_REFERENZ_NEW 0102FH O
$BSUTIME 0x0005 G
$CHECKSUMME B964 J
```

Target stub `0xF869D7` disassembles to **meaningful F2MC code** — a canonical
"trap" interrupt handler:

```
F869D7: 0800   LINK 0x00
F869D9: 60fe   BRA  0xF869D9      ; infinite loop
F869DB: 09     UNLINK
F869DC: 6b     RETI
```

**Two competing interpretations — they must be distinguished, as this affects the plan:**

- **(I) Temporary programmer kernel** (my hypothesis). `.0ba` is placed in the
  application's data region, redirects all interrupts to itself, and performs
  erase/write. Supporting argument: `0xF80000–0xF9BFFF` holds tables/data
  (`HANDOFF.md`, fact #5), while application code only begins at `0xF9C000`, so
  writing there does not destroy the running program.
- **(II) Image of the bootloader itself (BSU)** (external research hypothesis).
  In this case, `0xF80000–0xF86A4F` is the resident bootloader, and
  `$BSU_REFERENZ_NEW 0102FH` is its own version. Supporting argument: the
  `$BSU_*` field and the fact that bootloader rewriting is supported out of the
  box — something the C167 with a mask-ROM BSL does not have.

What both versions share — and what matters most to us: **`.0ba` is an official
executable image accepted by the cluster, and the KOMBI bootloader is
rewritable.** This is the best exploit candidate we have (§ 5, H4).

**Decisive test.** Running `f2mc_cfg.py --range` directly over `.0ba` yields
716–751 "functions" in 25 KB — obvious over-segmentation. Measured: total size
of accepted functions is 92,406 B vs. 25,280 defined bytes, i.e., **3.7x**
overlap, and **73%** of functions start inside another accepted function.
Importantly, the same mode on `.0pa` overestimates just as badly (5.6x, 29%
nested), so the function count from `--range` is completely unusable as a "this
is code" indicator — the prologue heuristic itself overcounts.

The two interpretations must be distinguished from real entry points: find code
in `.0ba` that talks to UART/`SIN`/`SOT` (version II — a serial bootloader) or
to the CAN/KWP2000 dispatcher (version I), and match the 40 pointers at
`0xFFBF50` against the `NG_*` routines. Start from entry 9 (`JMPP [0xF859C2]`)
— the only non-empty entry in `.0ba`'s table — and from the pointers inside the
second segment. By entropy, both `.0ba` segments are **code** (6.94 and 6.89,
stride-16 autocorrelation 7% and 4%), not tables: matching the criterion from
`HANDOFF.md` (code: 6.5–7.1).

What remains unresolved either way: who and how verifies the signature of
`.0ba` **itself**, and how the kernel coexists with the application at the
moment it itself is being overwritten. Analyzing `komb87.prg` and dumping the
protected region will answer this.

### 4.4. Low Block `0x000000–0x00EFEF` (DKOML2 Only) — Not Code

- 61,424 bytes, present **only** in the 4 DKOML2 files; absent from all HKOML2 files.
- The first 64 bytes look like a table of 16-bit values
  (`0x0A0F`, `0xFEFE`, repeated `0x580B`, then `0x577A`, `0x5784`, …).
- Values `0x577A…0x57E3` point to **11 records of 10 bytes** with the signature
  `B1 B7 81 4C 9A … 9B EC 55` — this is a fixed data format, not code (confirms
  and refines fact #6 from `HANDOFF.md`).
- A linear sweep "decodes" without errors, but produces nonsense — a typical
  sign of data.
- Entropy in 8-KB blocks: `0x0000–0x6000` ≈ 6.6–6.8 (dense data),
  `0x6000–0xA000` 3.4–4.3, `0xA000` and above — 0.15 or lower (nearly constant,
  periodic pattern/filler).

**Status: purpose unknown.** Crucially, this range **does not fall inside** the
internal flash window `0xF80000–0xFFFFFF`, so it is either a different memory
device or a different address space. The practical question — **whether the
flasher application must handle this block separately for DKOML2** — remains
open.

### 4.5. `.ipo` — A Separate, Currently Undecodable Container

`decoderPrg.py` fails on `.ipo` (`ValueError` while parsing the info section) —
the format is different. Entropy map of `080100HKOML2.ipo` (46,880 B):

| Range | Entropy | Printable | What it is |
|---|---|---|---|
| `0x0000–0x7FFF` | ~4.0 | 8–12% | **bytecode** |
| `0x8000–0xB71F` | ~5.4 | 65–74% | string/symbol table |

Found inside (verified via `grep` on the binary):

```
;ProzessorTyp =            (options: "Standard", "HC12DG128")
PABD-Modulname / -Revision / -Author / -SGFamilie / -SG_MAXANZAHL_AIF
PABD-ProgrammUndDaten
PABD-ProzessorTyp
PABD-AuffuellenSwitch
PABD-DynamischeMXBL
PABD-WiederaufsetzenBlockSwitch
PABD-WartenNachECUProgrammMode
PABD-TestSchluesselAuthentisierung   ← test authentication key
PABD-WiederaufsetzenSwitch
PABD-SgInnenTemperaturLesen
PABD-SgPhysHwNrLesen
```

Two practical conclusions:

1. **`PABD-TestSchluesselAuthentisierung`** — the flashing script has a built-in
   concept of a "test authentication key". If it is active for KOMBI, that is a
   ready-made bypass of `AUTHENTISIERUNG`. To be checked by decoding the PABD
   values.
2. **`ProzessorTyp` = `Standard` | `HC12DG128`.** The presence of `HC12DG128`
   (Motorola/Freescale HCS12) in a script for an **F2MC-16LX**-based cluster
   needs an explanation. Most likely, this is a table of supported types in the
   *universal* `08FLASH 8.01`, with `Standard` selected. However, it could also
   point to a **second processor** in the cluster. To be checked by decoding the
   `ProzessorTyp` value — compare with the unexplained low block in DKOML2 (§ 4.4).

### 4.6. `$CHECKSUMME`: Algorithm Not Reproduced (Blocker for H4)

Every file contains a directive line of the form `$CHECKSUMME <hex> <char>`:

| File | `$CHECKSUMME` | Data length |
|---|---|---|
| `HKOML2/9316169A.0pa` | `F69F C` | 499,568 |
| `HKOML2/9168320A.0pa` | `472B R` | 499,568 |
| `DKOML2/9213308A.0pa` | `B0F8 5` | 531,328 |
| `DKOML2/9347674A.0pa` | `99E4 1` | 546,112 |
| `DKOML2/H01028K_0102FH.0ba` | `B964 J` | 25,280 |

The trailing single character appears to be a **line check character** (every
`$`-directive has one: `$REFERENZ … H`, `$BSU_REFERENZ_NEW … O`,
`$BSUTIME 0x0005 G`, `$VALUE_UNUSED_BYTE 0xFF J`), rather than a checksum type.

**18 hypotheses tested across all 14 files, 0 matches:**
8-bit sum (plain and end-around carry), 8-bit XOR, 16- and 32-bit LE/BE word
sums, address-mixed sums, and 8 CRC-16 variants
(CCITT-FALSE, XMODEM, ARC, MODBUS, USB, KERMIT, DNP, DECT).

**Implication:** for H4 (patching `.0ba`), we will first need a separate task
to recover the `$CHECKSUMME` algorithm and the `$`-directive check-character
scheme. Without this, a modified image will not be accepted. This is a concrete,
bounded task (14 known "file → checksum" pairs provide a solid verifiable test
set), but it needs to be scheduled.

### 4.7. Ident Header Map (`0xF80000`) — For Image Selection Logic

Extracted across all 13 `.0pa` files:

| Offset | Field | Observation |
|---|---|---|
| `+0x00` | SW-ID, 12 bytes (×3) | e.g., `0102JU0F1F0S` |
| `+0x26` | HW-NR in BCD (×3) | `09 21 33 08` = `9213308` — **matches filename** |
| `+0x3B` | family discriminator | **DKOML2 = `0xE0`**; HKOML2 = `0xC0`/`0xC1`/`0xC2`/`0xC3` |
| `+0x42` | generation | `0x08` in all DKOML2 and early HKOML2; **`0x09`** in `9260849A`, `9280355A`, `9283869A`, `9316169A` |
| `+0x38` | unknown | values `0x6B`, `0x01`, `0x11` |

This gives the application a reliable **safety interlock**: verify the family
(`+0x3B`) and HW-NR (`+0x26`) before any write. Cross-flashing families is not
allowed.

---

## 5. Attack Surface: What Exactly to Exploit

Hypotheses are ordered by "odds / cost to verify" ratio.

### 5.0. Decision Fork That Determines the Path: Where the Edit Lands

Before choosing a bypass method, we need to understand **which region holds what
we want to modify**. That determines whether a signature bypass is needed at all.

| What we change | Where it lives | Realistic path |
|---|---|---|
| Calibrations, parameters, coding values | `NVRAM` (segment `0x03`), coding blocks | **unsigned** write — precedent already exists: `STEUERN_ANPASSEN_ACC_KENNLINIE_SVDO`, `STEUERN_ANPASSEN_LCD_KENNLINIE_SVDO`, `C_C_SCHREIBEN` |
| Data tables, character generator, fonts, Ident | application data region `0xF80000–0xF9BFFF` | if the range is **not covered** by the signature → **H2** |
| Rendering logic, behavior | application code `0xF9C000+` | almost certainly covered → **H2** via range-table spoofing, or **H4** (bootloader patch) |

Practical conclusion: if the goal comes down to calibrations, **no signature
bypass may be needed at all** — `SPEICHER_SCHREIBEN`/coding jobs are enough. If
code is being modified, we need the same class of attack used by `xHP`/`MHD`.

### 5.0.1. ★ What Part of the Stated Goal Is Achievable WITHOUT Bypassing the Signature

This is an important planning takeaway: **part of the goal is solvable today
with stock tools**, and should not be dragged into the exploit project.

**(a) Displaying 8 gears is likely already in factory software.**
Per [BMW_KOMBI_PL2_RESEARCH.md](BMW_KOMBI_PL2_RESEARCH.md) § 5, the cluster's
character generator and CAN decoder were updated to include **`D1..D8`, `S1..S8`, `M1..M8`**
specifically in coding index **`C09`** — meaning **8 gears are already supported
by the factory in C09**. For an 8HP swap, it may be enough to:

1. take a **`0102` generation** board (discriminator `0xF80042` = `0x09`):
   HW `9280355`, `9283869`, `9316169`, `4256458` for High, and `9283868`,
   `9316168`, `4256458` for Low;
2. flash stock **C09** via WinKFP — the image is BMW-signed, signature passes;
3. finish coding with NCS Expert using the vehicle's FA.

No exploit, no custom firmware. On `0101` generation boards (C08 and below),
this path is blocked by the `COAPI-2041: Wrong Hardware number` check — there, a
bypass will be required.

**(b) Some of the "gauges/readouts" are calibrations and coding.** Calibration
jobs `STEUERN_ANPASSEN_ACC_KENNLINIE_SVDO` / `..._LCD_...` write to NVRAM
**without a signature**, and `C_C_SCHREIBEN` is the standard coding mechanism.
Anything expressible as parameters can be done without an exploit.

**(c) A signature bypass is only needed for what does not exist in any factory
build** — primarily a fully customizable "any metric on any display line"
matrix. That is new logic in the code region.

### 5.0.2. What the "Firmware Generator" Goal Means Technically

This is the most important architectural consequence, and it must be factored in
early: **each HW variant is a separately compiled build**; a byte-level diff
between them shows ~80% differences (`HANDOFF.md`, fact #4). Therefore:

* there cannot be "one patch for all clusters" — the generator must operate
  **on each version separately**;
* consequently, the generator is first and foremost a system for **locating the
  same structure across different builds**, not a patch-application system;
* the foundation for this **already exists** in the project: `f2mc_cfg.py`
  (recursive disassembler), `f2mc_compare.py` (structural comparison using
  mnemonic-signature matching), `f2mc_family.py`, and `f2mc_pairdiff.py`. They
  are what solve the problem of "find table X in build Y."

Practical conclusion: the first version of the generator should be **about
reliable addressing, not patches** — being able to locate, for any of the ~13
versions: the symbol table, style attribute table, display slot tables, and
rendering entry points. Patching follows from that.

### H1. Reading the Protected Region via the Standard Memory Service — **Verified (Closed)**

**Results of the experiment on a live car (E90 VDO, HW 09, SW 199.73.224, ID_BMW_NR 9283870):**

1. **Segment `FLASH` (code `0x06`)**: rejected by the ECU with KWP2000 NRC 0x12 (`ERROR_ECU_SUBFUNCTION_NOT_SUPPORTED__INVALID_FORMAT`). The ECU also rejects `ROMI`, `ROMX`, `RAMIS`, `RAMXX`, `FLASHX`.
2. **Segment `LAR` (Linear Address Range, code `0x00`)**: the only supported segment for direct memory addressing.
3. **Chunk size**: the cluster's K-CAN buffer overflows at chunk size `254` (`IFH-0009` timeout); a stable working size is **128 bytes** (limit up to ~180 bytes).
4. **Reading RAM (`0x000000–0x000200`)**: works reliably via `LAR` with status `OKAY` and returns real processor memory data (100% coverage).
5. **Reading Flash (`0xFFC000–0x1000000`, 16 KB)**: returns `0xFF` across the entire region. The Fujitsu microcontroller (MB90F395HA / F2MC-16LX) has active hardware Flash read protection in normal operating mode (Application Mode).

**Conclusion:** hypothesis H1 is closed (reading protected Flash via the standard
OBD service `$23` is impossible). Research focus shifts to **H2** (uncovered
range / free area in `.0pa`) and analysis of the factory firmware `9283870A.0pa`
/ bootloader `.0ba`.

### H2. "Uncovered Range" Attack (MSD80-Style) — **Priority #2, No Keys Needed**

A publicly documented and **commercially deployed** attack class on BMW
(MSD80/MSD81, N54 engine — this is how all commercial flashers work: MHD, COBB,
OpenFlash):

1. There are **two** signatures — separately for software and calibration — and
   the signature covers **not the whole image**, but only the ranges listed in a
   **table** (example from the write-up: `80020000–8003FFFF`,
   `80040000–80053DFF`, `80080000–801FFC3F`).
2. **The range table itself resides in the ECU and is NOT covered by the signature.**
3. Attack: put the patch in an unchecked range → copy the original into free
   memory → edit the table so verification reads the original → **the signature
   passes**, while the patched version executes.

The author of the write-up states portability directly: *"Could possibly work
anywhere that the RSA table isn't covered by the signature itself"*.
Source: [SpoolStreet, "Technical — RSA Bypass Explained"](https://spoolstreet.com/threads/rsa-bypass-explained.9111/).

**Why this applies to us.** In MS45, `FLASH_SIGNATUR_PRUEFEN` is called with the
arguments `Daten;64` / `Programm;64` — meaning the checked ranges are
**parameterized**, and "whole-image signing" is not guaranteed. The job names in
KOMBI are the same.

**Pocket candidate — `0xFB9FF0–0xFBBFFF` (8,208 bytes).** Verified: this range
is **not written by any** of the 14 files (`.0pa` and `.0ba`); it sits right
between the end of the flash-routines block and the start of the application
block. Hypothesis: intentionally excluded from erase/write so the programming
routines do not overwrite themselves. If it is also not covered by the
signature, it is a ready-made "pocket."

What to verify: (1) which ranges the signature covers; (2) whether
`0xFB9FF0–0xFBBFFF` is among them; (3) whether `NG_FLASH_LOESCHEN` erases it;
(4) the size of verified blocks — indirectly from `FLASH_SIGNATURTESTZEIT` (the
`FLASH_ZEITEN_LESEN` job will give the real value and hint at the key size).

A separate, weaker precedent: calibration jobs
`STEUERN_ANPASSEN_ACC_KENNLINIE_SVDO` /
`STEUERN_ANPASSEN_LCD_KENNLINIE_SVDO` write to NVRAM **without a signature** —
that is a different memory, yet the fact that "unsigned writes exist" is
established.

### H3. Dumping the Protected Region with a Programmer (Fallback Path)

If H1 does not work: remove the cluster, put the MB90F395HA into
**Fujitsu standard serial on-board programming** mode (mode pins + `SIN`/`SOT`/`RST`
lines), and dump it with a **Fujitsu Flash Programmer AF2xx**. More
time-consuming, but gives a **guaranteed** result along with a full 512-KB
dump. This is the only path that does not depend on whether H1 works.

⚠️ **Important correction to `BMW_KOMBI_PL2_RESEARCH.md`:** the claim that
VVDI Prog / Orange5 / UPA-USB can be used for this is **not supported by any
source**. Moreover, in a dedicated thread
([otomotiv-forum](https://otomotiv-forum.com/threads/mb90f395ha-chem-prochitat.101505/))
specifically about MB90F395HA, users report that Orange5 **cannot read** the
chip and recommend the Fujitsu Programmer over UART. Exact mode-pin levels
specifically for MB90F395HA must be pulled from `PCW16e.pdf` / Hardware Manual
MB90390 — that is a separate small task.

### H4. Replacing/Patching the `.0ba` Programmer Kernel — Most Promising

We possess `.0ba` (see § 4.3) — a small executable program that the bootloader
**normally accepts** and hands control to. Attack outline if the "temporary
kernel" model is confirmed:

1. Patch `.0ba` (e.g., remove the signature-check call, or make the kernel write
   to `0xFFC000+`).
2. Recompute the file's `$CHECKSUMME` and the `$`-directive check characters
   (**algorithm not yet reproduced — see § 4.6; this is a mandatory
   prerequisite**).
3. Flash the modified `.0ba`, let the kernel write our image, then restore the
   stock `.0ba`.

This is the exact same attack class publicly documented for BMW F/G-series
("patched BTLD" → modified SWFL → restore original BTLD).

**Open questions:** whether the bootloader verifies the signature of `.0ba`
itself; in what order the kernel and application coexist; whether the kernel
requires a signature. `komb87.prg` + a dump of the protected region will answer
this.

### H5. Reprogramming Mode After Erase

The classic approach: put the cluster into programming mode and erase the
application so the device stays in the monitor (analogous to "brick → bootloader
mode" on routers, a trick used on MSD80/EDC17). The monitor then accepts an
image without verifying the application. Requires understanding
`NG_FLASH_LOESCHEN` logic and exactly what the monitor checks at startup.
**High risk of bricking** — only on a donor cluster.

### H6. Weakness in `AUTHENTISIERUNG`

**We no longer need to guess the mode.** The job
`AUTHENTISIERUNG_ZUFALLSZAHL_LESEN` (`$31` `$07` RequestForAuthentication)
returns **both the random challenge and the authentication type** — the SGBD
decodes the byte itself via the `AUTHENTISIERUNG` table (`0x01` Simple, `0x02`
Symetrisch, `0x03` Asymetrisch, `0xFF` Keine). A single query on a live cluster
settles the question.

**Where to look for the secret:** it is **not** in the SGBD — verified by
searching the decrypted `komb87.prg` (no `RSA`, no `MD5`, no key blobs; the only
"key"-related items are `ERROR_TESTER_SERIAL_NR` and CBS keys `KEY1…KEY15`,
which are not cryptographic). In `.ipo` there is the line
`AUTHENTISIERUNG_START ( SG-Schluessel ...)` — meaning **the caller passes the
key to the job**, and the candidates for storing it are `.ipo` itself (the CABI
script), WinKFP, or a DLL. For `Symetrisch` mode, the secret must be
recoverable; for `Asymetrisch`, BMW holds the private key, leaving only a
bypass.

Indirect confirmation of the scheme: `ERROR_TESTER_SERIAL_NR` — **the tester
serial number** participates in authentication, just as in the documented MS45
scheme (`MD5(userID ‖ serialNumber ‖ seed)`).

---
## 6. What Is Critically Missing

| # | Artifact | Purpose | How to Obtain |
|---|---|---|---|
| 1 | ~~**`komb87.prg`**~~ ✅ **OBTAINED** | exact telegrams for all flash jobs, `SPEICHER_*` segment codes, routine IDs, `PROGRAMMIERSTATUS` | 4 files copied to `прошивки приборок/SGBD/`, analysis — `KOMB87_SGBD_FINDINGS.md` |
| 2 | **`0xFFC000–0xFFFFFF` dump** | the bootloader itself: programming monitor, `NG_*` handlers, signature verification, CPU vectors | H1 (D-CAN) or H3 (programmer) |
| 3 | **Full 512 KB dump of one cluster** | verify what actually sits in the "holes" (`0x…FFF0–0x…FFFF`) and in `0xFB9FF0–0xFBBFFF` | H3 |
| 4 | D-CAN log of a real WinKFP flash | reference frame sequence, timings, `TesterPresent` | capture with a sniffer during a stock update of a donor unit |
| 5 | **`.ipo` (CABI) decoder** | key material: `.ipo` calls `AUTHENTISIERUNG_START ( SG-Schluessel …)`, meaning **the key comes from it**, not from the SGBD; plus `PABD-SG_AUTHENTISIERUNG` and `PABD-TestSchluesselAuthentisierung` | write a CABI decoder (§ 4.5); `decoderPrg.py` does not handle this format |
| 6 | `.0pa` without the `0xFB9FF0–0xFBBFFF` "hole" | understand why 8,208 bytes are never written; check whether it is a "pocket" for a patch (H2) | full dump (H3) |
| 7 | **`$CHECKSUMME` algorithm + check character of `$`-directives** | without it, no modified image can be rebuilt (H4) | separate task; baseline is 14 "file → checksum" pairs (§ 4.6) |

**Priority: 2 → 3.** Item 1 is closed — the files were obtained and analyzed
(`KOMB87_SGBD_FINDINGS.md`), which unblocked H1 and structurally confirmed H2.

### 6.1. Where to Get `komb87.prg` — ✅ closed

> **Status:** the files were found on external drives (4 files, 3 distinct versions),
> copied to `прошивки приборок/SGBD/`. Analysis — `KOMB87_SGBD_FINDINGS.md`.
> The section below is kept as a reference for "where to look for files like this".

`komb87.prg` is a **PC file**, not something stored inside the cluster. It is an SGBD
(Steuergerätebeschreibungsdatei): a compiled description of an ECU's diagnostic
jobs for EDIABAS. **It is not and cannot be inside the cluster** — a programmer
gives a flash dump (firmware), while the SGBD comes with the software. These are two different artifacts:

| Artifact | Where It Lives | How to Obtain |
|---|---|---|
| `komb87.prg` (SGBD) | on the PC, as part of the software | from SP-Daten / BMW Standard Tools — **no hardware required** |
| Bootloader `0xFFC000+` (firmware) | inside the MB90F395HA | only from hardware (§ 5, H1/H3) |

**Where to look on a machine with BMW Standard Tools:**

```
C:\EDIABAS\Ecu\komb87.prg
C:\EC-APPS\EDIABAS\Ecu\komb87.prg
<INPA>\EDIABAS\Ecu\komb87.prg
<SP-Daten>\E89\ecu\komb87.prg      (or ...\BASE\ecu\)
```

These are the exact paths searched by `BimmerDaten` (`inpa_parser.py`, `_detect_ecu_path`),
so there is no need to reinvent the search.

**The version is not critical.** The file is not tied to a VIN or a specific car —
it is the same for all E9x models. The project used SP-Daten E89 **v69.0** (see the header of
`KOMB87_JOBS.md` and `docs/diag-jobs.md`); any recent E-series package containing
`ecu/KOMB87.prg` will do — in the community, for example,
[v74.0 for all E-series](https://carmasters.org/topic/74737-делюсь-sp-daten-v740-для-всех-bmw-e-series/)
and [ready-made SP-Daten packages](https://binunlock.com/resources/sp-daten-data-packages-for-e-f-g-series-ista-ncs-winkfp-ready.250/) circulate.
SGBD files are BMW property; redistributing these packages is a legal gray area
(see § 9, item 5).

**Analysis tools are already ready** — as soon as the file is available:

1. `BimmerDaten/decoderPrg.py` — SGBD container (`0x9C` header, body
   XOR `0xF7`) → metadata, job list, bytecode. This is what produced
   `KOMB87_JOBS.md`.
2. `_research/ediabasx` — **complete BEST/2 VM reference**:
   `docs/sgbd-format.md` (container structure, `_EDIABAS_OBJECT` signature),
   `docs/vm-opcode-reference.md`, `docs/vm-opcode-handlers.md`,
   `docs/vm-reference.md`. This is what `decoderPrg.py` was missing for
   true disassembly of the `AUTHENTISIERUNG_START` and
   `SPEICHER_LESEN` bytecode.

⚠️ Important to set expectations: an SGBD is **bytecode executed on the PC**. It gives
the exact telegrams (service + ID + data) and `PABD` parameters, but **does not contain
the cryptography implementation**: for symmetric mode, the key/algorithm may live
in it or in a DLL; for asymmetric mode, the secret lives inside the ECU itself.

---

## 7. Application Architecture

### 7.1. Key Fact: The Cable Handles CAN Itself

The D-CAN/ISO-TP transport is implemented **in the K+DCAN cable firmware**, not on the host.
The PC sees a COM port; in D-CAN mode the host sends **the exact same
BMW-FAST telegram as on the K-line**, only at **115200 8N1**. Confirmed by the
`EdiabasLib` source (`EdInterfaceObd.cs`): concept `0x0110` (D-CAN) → `baudRate=115200`,
`parity=None`, `ParTransmitFunc = TransBmwFast`, writing directly to `SerialPort`.
There is no `EdInterfaceDcan` class — D-CAN is a "concept" inside
`EdInterfaceObd.cs`; CAN framing is only needed for "smart" adapters
(`EdCustomAdapterCommon.CreateCanTelegram`) or a real CAN bus.

**Practical consequence:** a "custom D-CAN stack" is not a CAN controller and not
ISO-TP, but **~300–400 lines**: BMW-FAST framing + timings + adapter
probing. This radically changes the evaluation of option (a).

| Option | Pros | Cons |
|---|---|---|
| **(a) Custom Python transport (`pyserial`)** | ~300–400 lines; cross-platform; this layer is needed anyway as a logger and "second opinion" | flashing cannot be reproduced over bare KWP2000 (§ 2) |
| **(b) `EdiabasLib` (C#/.NET)** | includes a BEST/2 interpreter → `FLASH_*` / `AUTHENTISIERUNG_*` work "just like BMW's" | **GPL-3.0** (copyleft, taints a closed-source product); requires .NET (pythonnet / sidecar) |
| **(c) Wrapper around EDIABAS / `api32.dll`** | minimal risk, stock jobs "out of the box" | Windows-only; requires **32-bit Python**; Tool32 batch mode is not documented/confirmed → shell-out is unreliable |

**Verdict:** for reading and actuation (H1/H2 reconnaissance) — **(a)**: fast and
safe, and the layer is needed as a logger anyway. For **flashing** — **(b)** (if the
product is open-source/internal) or **(c)**; option (a) "alone" for
flashing is viable only if you are prepared for lengthy SGBD reverse engineering and have hardware
recovery ready.

**Important:** flashing is an orchestration of ~15 jobs across two SGBDs with status
checks, challenge-response, and signature verification. Bare KWP2000 "erase + write"
**cannot replace it** — another argument against writing flash logic from scratch.

### 7.1.1. Byte Format to Implement

**BMW-FAST telegram** (what gets sent to the cable):

```
short:        [0x80|len] [TGT] [SRC] [data...] [sum8]
long:         [0x80] [TGT] [SRC] [len_lo] [data...] [sum8]
len >= 0x100: [0x80] [TGT] [SRC] [0x00] [len_hi] [len_lo] [data...] [sum8]
```

- `SRC` = tester address = **`0xF1`**; `TGT` = ECU address (placeholder `$FF` in SGBD).
- Checksum is an **8-bit SUM**, **not XOR** (XOR is only for DS2/KWP1281).
- Example: `STATUS_TANKINHALT` KOMBI (`$21 0x0A`) → `82 <TGT> F1 21 0A <sum>`.
  This exact format is independently confirmed by local SP-Daten analysis
  (`bmw-e90-can-display/docs/diag-jobs.md`).

**CAN addressing:** request is always `0x600|0xF1 = 0x6F1`; response is
`0x600|ECU_address` (ECU `0x12` → response `0x612`). The ECU address is passed
in the payload, meaning ISO-TP **extended addressing** is used.
Functional `0x6F0`/`0x7DF` for BMW D-CAN was **not found** in the code.

**Adapter probing** (telegrams to "virtual ECU `0xF1`", response = echo + payload):

| Command | Response Meaning |
|---|---|
| `82 F1 F1 FE FE sum` | `resp[4]` = ignition |
| `82 F1 F1 FD FD sum` | `resp[4..5]` = adapterType, `resp[6..7]` = version |
| `82 F1 F1 FB FB sum` | `resp[4..11]` = serial number |
| `82 F1 F1 FC FC sum` | `resp[4]` = voltage ×0.1 V |

**Initialization in D-CAN:** there is no separate "magic" sequence —
open **115200 8N1**, assert DTR/RTS, send BMW-FAST with `TGT` = ECU address;
the cable handles CAN itself. (For K-line, baud/parity/flags are written first
via an adapter telegram — not needed on E9x after ~03/2007.)

**Pitfalls** (all confirmed in code): the echo of your own transmission arrives
before the response and is checked byte-for-byte; DLC is always 8 padded with `0x00`;
response `0x78` (response pending, 5000 ms timeout, 2 retries) is **critical during
flash erase**; `TesterPresent 0x3E` in a background thread; timings
W1–W5/P1–P4; for FTDI — **latency timer = 1 ms**, otherwise timeouts occur.

**Power during flashing:** external charger/PSU, ignition on, engine off,
hold **≥ 13.0–13.5 V** (BMW charger vendor specifies 14.2 V) for the entire procedure,
do not interrupt.

**Useful precondition:** KOMBI itself reports board voltage
(`STATUS_KLEMMENSPANNUNG`, `$21 0x21`, mV) — and the adapter also measures it
(`82 F1 F1 FC FC`).

**Still unconfirmed:** the KOMB87 diagnostic address (taken from
`ECU_ADR_*` in the SGBD or set via the `SetEcuAdr` job) — read from your
SP-Daten; measured throughput (estimate: ISO-TP carries 6–7 bytes per
consecutive frame → realistically **5–25 KB/s**, ~256–260 KB image → a few minutes
end-to-end).

### 7.2. Target Architecture

```
┌────────────────────────────────────────────────────────┐
│ CLI / GUI                                              │
├────────────────────────────────────────────────────────┤
│ Session orchestrator: EnterProgrammingMode → Auth →    │
│ Erase → Write → Verify → Reset                         │
├──────────────┬──────────────────┬──────────────────────┤
│ Transport    │ KWP2000          │ Image handling       │
│ pyserial     │ services         │ .0pa/.0ba/.bin       │
│ 115200 8N1   │ $21 $23 $27 $2E  │ Intel HEX ↔ flat     │
│ BMW-FAST     │ $30 $31 $34 $36  │ memory map           │
│ + Tester     │ $3E $37 $11      │ Ident header         │
│   Present    │ NR78 handling    │ $CHECKSUMME          │
├──────────────┴──────────────────┴──────────────────────┤
│ Safety: family/HW-NR check, backup, dry-run,           │
│ confirmation, logging, recovery                        │
└────────────────────────────────────────────────────────┘
```

Required modules in addition to transport:

- **`BmwFastCodec`** — assemble/parse telegrams and `sum8` (§ 7.1.1).
- **`AdapterProbe`** — adapter detection and voltage check (table above).
- **`Kwp2000Session`** — timings, echo, `NR78`, background `TesterPresent`.
- **Memory map and image validator** — foundation already exists (`parse_ihex.py`):
  family at `+0x3B`, HW-NR at `+0x26`, generation at `+0x42`, bounds
  check, reject any overlap with `0xFFC000+`.
- **"Job → request bytes" table**, extracted offline from SP-Daten —
  the project already has `bmw-e90-can-display/tools/sgbd_extract.py`.
- **Backup before writing**: first read and save everything readable
  (including attempting `SPEICHER_LESEN`), and only then erase.
- **`--dry-run` mode**: run the entire sequence without writing.
- **`.0ba` handling**: build/patch, recalculate `$CHECKSUMME`.
  Foundation — `parse_ihex.py` + `dump_flat.py` (plus reverse Intel HEX assembly).
- **Decoders**: `.prg` — reuse `BimmerDaten/decoderPrg.py`;
  `.ipo` — write one (see § 4.5).

**For actual flashing**, layer (a) is not recommended alone: a sensible design is
your own transport (a) for read/actuation/logging plus a **sidecar** using (b)
or (c) for `FLASH_*` orchestration over JSON-RPC. This pattern is already implemented
in `ediabasx` (`ediabasx serve` + client).

### 7.3. Reverse-Engineering Tools (for Bootloader Analysis After Dumping)

Ready: `f2mc_cfg.py` (recursive disassembler), `f2mc_compare.py`,
verified instruction decoder. If more is needed — build the Ghidra module
`tools/F2MC-16LX/` (Gradle + JDK) and run headless analysis; this provides
function recovery and cross-references missing from the Python scripts.
An annoying but known gap: `0x6E`/`0x6F` in `f2mc_disasm.py`
(block moves and extended ALU) — needed for flash programming code,
worth finishing first.

---

## 8. Roadmap

### Phase 0 — Preparation and "Cheap" Answers (days)
1. ~~Obtain `komb87.prg` and place it in the project.~~ ✅ **done** — 4 files,
   3 versions, in `прошивки приборок/SGBD/`.
2. ~~Analyze jobs with `decoderPrg.py`: `SPEICHER_LESEN`, `SPEICHER_SCHREIBEN`,
   `AUTHENTISIERUNG_*`, `FLASH_*`. Record services, IDs, and segment codes.~~
   ✅ **done** — see `KOMB87_SGBD_FINDINGS.md`; wrote
   `tools/sgbd_disasm.py`.
3. **Map the 40 pointers `0xFFBF50–0xFFBFEF` to `NG_*` routines.**
   ✅ **Task simplified:** the routine IDs are now known from the SGBD
   (`NG_FLASH_LOESCHEN` = `$31` `$02`, `NG_AUTHENTISIERUNG_ZUFALLSZAHL` =
   `$07`, `NG_AUTHENTISIERUNG_START` = `$08`, `NG_SIGNATUR_PRUEFEN` = `$09`,
   status = `$0A`) — what remains is finding the dispatcher for these IDs in the firmware and
   matching its handlers to the table entries. Opens H2 and H4.
4. **Disassemble `0xF869D7`** — the stub referenced by 38
   out of 40 entries, and determine the valid code range in `.0ba`.
   Do not start with `--range` (it produces garbage, see § 4.3), start from the real entry
   points: `0xF869D1` (entry 9, `JMPP [0xF859C2]`) and pointers inside the
   second segment `0xF84050–0xF86A4F`.
5. **Inspect the `0xFB9FF0–0xFBBFFF` region** — check whether it is erased by
   `NG_FLASH_LOESCHEN` and covered by the signature. This is a candidate "pocket" for H2.
6. **Estimate signature verification work** via the `FLASH_ZEITEN_LESEN` job
   (`FLASH_SIGNATURTESTZEIT`) — indirectly gives the key size order too.
7. Check whether `.0da` files exist for KOMBI — there may be a separate
   signature structure there (analogous to `Daten;64` in MS45).
8. Record the results in a new `KOMB87_FLASH_JOBS.md`.

### Phase 1 — Read Experiments (days)
9. Call `SPEICHER_LESEN(FLASH|FLASHX, 0xFFC000, 0x4000)` on a
   **donor** cluster.
10. Use the same method to try reading the `0xFB9FF0–0xFBBFFF` "hole".
11. If data is obtained — go to Phase 3. If not — Phase 2.

### Phase 2 — Programmer Dump (weeks, if Phase 1 fails)
12. Disassemble the cluster and take a full 512 KB dump in serial on-board
    programming mode (Fujitsu `AF2xx`; exact mode-pin levels are in
    `PCW16e.pdf`).
13. Compare with `.0pa`: which addresses are covered, what is in the "holes", what is in `0xFFC000+`.

### Phase 3 — Protected Area Analysis (weeks)
14. Disassemble `0xFFC000–0xFFFFFF` (`f2mc_cfg.py` / Ghidra).
15. Locate: diagnostic service handler, calls to `NG_FLASH_LOESCHEN` /
    `NG_FLASH_SCHREIBEN` / `NG_SIGNATUR_PRUEFEN` / `AUTHENTISIERUNG_*`,
    signature verification code and the **table of verified ranges** (key to H2),
    and boot branch selection logic.
16. Implement `0x6E`/`0x6F` in the decoder if needed.

### Phase 4 — Attack Vector Verification (weeks)
17. **H2** (priority: no keys needed): determine covered ranges,
    check the "pocket", build an MSD80-style patch.
18. **H4** (`.0ba` patch) — only after solving `$CHECKSUMME` (§ 4.6)
    and **after taking a full dump with an external programmer** (`.0ba` is the
    only copy of the bootloader; without a dump, a brick cannot be recovered).
19. **H5** — only on donor hardware, with a recovery plan ready.

### Phase 5 — Application MVP
20. Custom transport: `BmwFastCodec` + `AdapterProbe` + `Kwp2000Session`
    (timings, echo, `NR78`, background `TesterPresent`); image validator,
    backup, `--dry-run`.
21. Flashing orchestration — **via sidecar** (EdiabasLib) or `api32.dll`;
    do not write custom flash logic (§ 7.1).
22. Full flashing sequence on a donor cluster.
23. GUI/CLI, documentation, failure recovery.

---

## 9. Risks and Safety Rules

1. **Bricking.** An irreversible error in the protected area renders the cluster
   inoperable without a programmer. Any write must be performed only on a donor
   cluster until the sequence is fully proven.
2. **Power.** Flashing requires stable voltage; a voltage sag causes
   flash corruption. A power supply/charger is mandatory, along with
   voltage monitoring (KOMBI has its own ADC, `STATUS_KLEMMENSPANNUNG`,
   `$21 0x21` — usable as a precondition).
3. **Cross-flashing families.** The HW sets for DKOML2 and HKOML2 are **disjoint**
   (verified against `*.DAT`/`*.HWH`), the "hardware → firmware" mapping is
   strictly 1:1. The application must strictly validate the family (`+0x3B`) and
   HW-NR (`+0x26`) before writing.
4. **Do not touch `0xFFC000+`.** Until the bootloader is analyzed, any
   write there = guaranteed brick.
5. **Legal aspect.** Signature bypass and redistribution of BMW keys are
   legally sensitive topics. Researching and working on your own hardware is
   one thing; publishing keys/exploits is another.
6. **Reversibility.** Before Phase 5, every step must have a rollback path: full
   dump before writing, preserving the original `.0ba`, ability to restore
   stock firmware via WinKFP (as long as the bootloader is intact, stock updates
   still work).
7. **`.0ba` is the only available copy of the bootloader.** Before doing anything
   with it, take a full dump with an external programmer. There is **no** publicly
   confirmed brick recovery for this cluster.
8. **Loss of stock updatability.** Modifying the bootloader can permanently
   break dealer ISTA/WinKFP updates, even if the cluster
   remains functional.
9. **Auto-backup is not a recovery image.** In the MS45 equivalent
   (`nfsx`) it explicitly states: *"BMW's design doesn't include host-side firmware
   backup"*, and *"a failure mid-transfer can brick the ECU"*. Do not rely
   on what was read before writing being guaranteed to restore the device.

---

## 10. External Sources and Existing Solutions

### 10.1. Direct Publicly Solved Analog: BMW MS45
- [emdzej/nfsx](https://github.com/emdzej/nfsx) — reconstruction of BMW NFS/WinKFP
  (TypeScript), including [the MS45 flashing scheme description](https://raw.githubusercontent.com/emdzej/nfsx/refs/heads/main/docs/ms45-flashing.md).
- [terraphantm/MS45-Flasher](https://github.com/terraphantm/MS45-Flasher) —
  **private RSA exponents are published** (`Checksums_Signatures.cs`, GPL-3.0).

From these: access uses RSA-512, `MD5(userID ‖ serialNumber ‖ seed)`, signature
`c = hash^d mod n`, packed LSW-first (BE within each 4-byte word);
access blob = 25-byte EDIABAS header + 64-byte signature + `0x03`
= **90 bytes**; firmware signature uses a **separate** RSA-512 key pair, `concat`
of signed segments → `MD5` → `^d mod n`; post-flash call
`FLASH_SIGNATUR_PRUEFEN` with arguments `Daten;64` / `Programm;64`;
CRC — CRC-32/MPEG-2 (polynomial `0x04C11DB7`, non-reflected).

**This is an architectural analog, not transferable keys:** the job names in `KOMB87.prg`
match, but keys for KOMBI have never been publicly released.

Ecosystem by the same author, useful as an implementation reference:
[ediabasx](https://github.com/emdzej/ediabasx) — EDIABAS/BEST/2 interpreter
with K+DCAN / J2534 / ENET transports;
[inpax](https://github.com/emdzej/inpax) — INPA/IPO bytecode interpreter;
[ncsx](https://github.com/emdzej/ncsx) — NCS Expert.

⚠️ It also documents C167 boot-mode (`0x00`/`0xC5`,
[bootmode.md](https://raw.githubusercontent.com/emdzej/nfsx/refs/heads/main/docs/bootmode.md)) —
**this does not apply to our instrument cluster** (§ 3.3).

### 10.2. Documented Attack Class #1: "Uncovered Range" (MSD80/81)
- [SpoolStreet, "Technical — RSA Bypass Explained"](https://spoolstreet.com/threads/rsa-bypass-explained.9111/) —
  the signature only covers ranges listed in a table, and **the table itself is not covered
  by the signature**; this is how all commercial N54 flashers work. Direct quote on
  portability: *"Could possibly work anywhere that the RSA table isn't covered
  by the signature itself"*. Also noted there: older BMW ECUs used RSA-512, which was
  "cracked by brute force," and modified files are signed with the leaked key.
  **Basis for our H2.**

### 10.3. Documented Attack Class #2: Bootloader Replacement (BTLD)
- "Unlock DME/EDC flashing with E-Sys patched BTLD files"
  ([binunlock.com](https://binunlock.com/r/unlock-dme-edc-flashing-with-e-sys-patched-btld-files.72)) —
  flash a patched bootloader (without signature verification) → flash the modified
  SWFL → restore the original BTLD. **The checksum of the modified
  file still must be valid** (in our case, that is `$CHECKSUMME`, § 4.6).
  Conceptually applicable to H4.

### 10.4. F2MC-16LX / MB90F395HA Hardware Documentation
- F2MC-16LX **Flash Programming Manual** v02.00 —
  [Infineon](https://www.infineon.com/dgdl/Infineon-F2MC-16LX_Flash_Programming_Manual-Programming+Specifications-v02_00-EN.pdf?fileId=8ac78c8c7d0d8da4017d0f66d5f1561f).
- `PCW16e.pdf` — pinout table for "Fujitsu standard serial on-board
  programming" — [fujitsu.com](http://www.fujitsu.com/downloads/MICRO/fma/pdfmcu/PCW16e.pdf).
- F2MC-16LX **Flash Sector Protection** (key mechanism for evaluating
  bootloader rewritability) —
  [Infineon KB](https://community.infineon.com/t5/Knowledge-Base-Articles/F2MC-16LX-How-to-use-well-the-sector-protecting-function/ta-p/259172).
- Programming Manual `CM44-00201-3E` —
  [bitsavers](https://bitsavers.trailing-edge.com/components/fujitsu/f2mc-16/F2MC-16LX/CM44-00201-3E_F2MC-LX_Programming_Manual.pdf).
- Hardware Manual, additional technical information (vector addresses) —
  [Infineon](https://www.infineon.com/assets/row/public/documents/30/57/infineon-cy90880-series-f2mc-16lx-hardware-manual-additionaltechnicalinformation-en.pdf).
- Fujitsu/Cypress application note on flash MCU programming —
  [cypress.com/file/249676](http://www.cypress.com/file/249676/download).
- F2MC-16LX Ghidra module — [mehmooda/F2MC-16LX](https://github.com/mehmooda/F2MC-16LX).
- Discussion on reading the MB90F395HA specifically —
  [otomotiv-forum](https://otomotiv-forum.com/threads/mb90f395ha-chem-prochitat.101505/).

⚠️ **Caveat:** PDFs were not read line by line during research
(the tool does not parse them) — titles and snippets were used instead. The exact
mode pin levels for MB90F395HA must be confirmed manually against `PCW16e.pdf`.

### 10.5. D-CAN Transport
- [D-CAN_TRANSPORT_RESEARCH.md](D-CAN_TRANSPORT_RESEARCH.md) — full transport
  research report (host↔cable format, BMW-FAST, addressing, review of
  implementations, architectural options, pitfalls).
- `EdiabasLib` — [uholeschak/ediabaslib](https://github.com/uholeschak/ediabaslib)
  (C#/.NET, **GPL-3.0**; `EdInterfaceObd.cs` — core, concept `0x0110` = D-CAN;
  BEST/2 interpreter, meaning `FLASH_*` jobs run "just like BMW's").
- `ediabasx` — [emdzej/ediabasx](https://github.com/emdzej/ediabasx)
  (TypeScript; cleanest specification — `packages/interface-serial/src/kdcan/*`;
  K+DCAN / J2534 / ENET transports; JSON-RPC server as a sidecar pattern).
- `pydiabas` — [BembelBytes/pydiabas](https://github.com/BembelBytes/pydiabas)
  (Python, **MIT**, ctypes wrapper around `api32.dll`; requires **32-bit Python**
  and Windows + EDIABAS).
- `garagediag` — [tooming/garagediag](https://github.com/tooming/garagediag)
  (Python: DS2, K-line OBD, **ready-made ISO-TP**; no D-CAN).
- `QFLASH21` — [batko15/QFLASH21](https://github.com/batko15/QFLASH21)
  (TS + Web Serial; real BMW DDE4 flashing over K-line/KWP2000).

⚠️ **No ready-made PyPI package exists specifically for the host side of BMW D-CAN/K+DCAN over serial** —
`can-isotp` / `udsoncan` / `python-can` require a CAN bus,
whereas K+DCAN is not a SocketCAN device. Only `pyserial` is needed.

### 10.6. Community and E9x Cluster Precedents
- [veikkos/e90-can-cluster](https://github.com/veikkos/e90-can-cluster) —
  documents that coolant temperature is only available via the debug menu, and
  oil temperature only on High clusters.
- [HeinrichG-V12/E65_ReverseEngineering](https://github.com/HeinrichG-V12/E65_ReverseEngineering) —
  CAN-ID table; **independently confirms `0x1D2` = "Display gearbox data"
  from EGS**, matching our reverse engineering of the box/frame mechanism.
- [ilicmiljan/open-can-controller](https://github.com/ilicmiljan/open-can-controller) —
  remapping an existing gauge slot to display coolant temperature.
- [Perfekt Toolbox](https://binunlock.com/r/bmw-e6x-e9x-kombi-cluster-configuration-toolbox.368/) —
  calibration of E6x/E7x/E8x/E9x clusters (including switching the "MPG/consumption" needle to
  oil temperature) using stock mechanisms.
- Discord "Arduino-Tacho Gang" ([invite](https://discord.gg/UQFsS9D6kq)) —
  mentioned in the `veikkos` README; likely place where the
  "frame / no-frame" mechanism is already known.

### 10.7. Full External Research Report
Expanded version with a full "claim → status (confirmed /
isolated / our analysis / not found)" matrix and all links:
[BMW_KOMBI_PL2_BOOTLOADER_SIGNATURE_RU.md](BMW_KOMBI_PL2_BOOTLOADER_SIGNATURE_RU.md).

**Key negative result:** no public exploit, bypass of
`NG_SIGNATUR_PRUEFEN`, leaked keys, KOMBI bootloader dump, or
custom E9x cluster firmware project has been **found**. The problem is not publicly solved —
there is nothing to build on, but the niche is wide open.

---

## 11. One-Table Summary

| Question | Answer |
|---|---|
| Can custom firmware be flashed using stock tools? | **No** — `AUTHENTISIERUNG` + `FLASH_SIGNATUR_PRUEFEN` |
| What actually blocks execution: authentication or signature? | **Signature.** The authentication secret is inside `KOMB87.prg` and is recoverable; only BMW has the signing key |
| Is the problem solved publicly? | **No.** No bypasses, keys, dumps, or custom E9x cluster firmware projects |
| Is there a bootloader in the project to analyze? | `0xFFC000–0xFFFFFF` — **no**, not in any of the 14 files; however `.0ba` is a **candidate bootloader image (BSU)**, and we have it |
| What is the cheapest and most decisive step? | ~~Obtain `komb87.prg`~~ ✅ obtained and parsed. Remaining: `SPEICHER_LESEN("FLASH", 0xFFC000, 254)` via EDIABAS/Tool32 — **parameters are already known** |
| What was learned from the SGBD? | Segment codes (`FLASH=0x06`), routine IDs (`$31` `02`/`07`/`08`/`09`/`0A`), `$23`/`$34`/`$36`/`$3D`, **two separate signatures PAF and DAF**, and that **the ECU itself reports the authentication mode** |
| Which path requires neither keys nor a dump? | **H2** — MSD80-style "uncovered range" attack; candidate "pocket" `0xFB9FF0–0xFBBFFF` (8,208 B) already found |
| What is the most promising "proper" approach? | Patching `.0ba` (H4) — but first we need the `$CHECKSUMME` algorithm and a full backup dump |
| How ready is the tooling? | Reverse engineering — **ready** (`f2mc_cfg.py` verified: 1110 functions across 64 KB); D-CAN transport — **missing from the project** |
| How complex is a custom transport? | **Moderate:** the cable firmware handles CAN; the host only needs serial 115200 8N1 + BMW-FAST + timings — roughly 300–400 lines |
| Can flashing be implemented on bare KWP2000? | **No.** It orchestrates ~15 jobs across two SGBDs with challenge-response, 4 status checkpoints, and signature verification |
| Main risk | Bricking when writing to `0xFFC000+`; `.0ba` is the only copy of the bootloader; work strictly on a donor unit |
