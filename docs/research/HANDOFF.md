# Handoff: BMW KOMBI (PL2) firmware reverse engineering — gear indicator box/no-box

## Goal

Two BMW E9x instrument clusters ("KOMBI", Siemens VDO, PL2 hardware family)
render the selected automatic-transmission gear letter (P/R/N/D) differently:

- **DKOML2** (owner's cluster, sourced from an E92 335i, retrofitted into an
  E90 318i) shows the gear letter **inside a square/box frame**.
- **HKOML2 / "E9XHIGH"** (a comparison "high"-trim cluster) shows the **same
  letter with no box**, plain text.

Already proven, with hard evidence, that this is **not** a BMW coding
(FSW/PSW) setting — full byte-level diff of the NCS Expert coding blob
(NETTODAT dumps) for both clusters showed the relevant flags
(`SPA_IST_GANG_ENABLE`, `GETRIEBE_ART`) are bit-identical, and none of the
16 parameters that do differ relate to gear display. So the difference is
baked into the **firmware** (or, initially considered, hardware — now ruled
out, see below).

The end goal: find the exact code/data responsible for the box, understand
it well enough to explain *why* it differs, and ideally show it can be
changed (e.g. to also drive the box appearance for other repurposed display
elements — this ties into a broader side-goal of the owner: eventually
adding fast-access board-voltage and coolant-temp readouts to a normally
visible cluster slot, using the same class of firmware understanding).

## Hard facts established so far (do not re-derive, just use)

1. **Chip confirmed by physically reading the package marking on both real
   clusters**: both DKOML2 and HKOML2 use the **identical silicon**,
   Fujitsu/Spansion **`MB90F395HA`** (F2MC-16LX core, MB90390 series). Only
   the manufacture date-code lot differs (2010 vs 2011) — same die, same
   mask. **This means the box/no-box difference is 100% software, not
   hardware capability.** Datasheet: 512 KB flash, 30 KB RAM, 24 MHz,
   24-bit address space, QFP-120.
2. The `.0pa` / `.0ba` files under `DKOML2/` and `HKOML2/` are the actual
   flash-programming images used by BMW's NCS Expert / WinKFP tooling to
   flash these clusters. Format: **plain ASCII Intel HEX** (records start
   with `:`), no container encryption. Confirmed and parsed with
   `tools/parse_ihex.py`.
3. Both firmwares use **banked 24-bit addressing**, consistent with the
   F2MC-16LX architecture:
   - a small **low bank `0x000000–0x00EFEF`** (~60 KB) present **only** in
     the DKOML2 export (`9213308A.0pa` etc.). Contents only partly
     understood — see fact #6, the earlier "vector table + dispatch code"
     reading did not hold up.
   - ~9 **upper banks `0xF80000–0xFFBFEF`** (~64 KB each, ~500 KB total) —
     present in **both** DKOML2 and HKOML2 exports. The application logic
     does live here, but only from `0xF9C000` on; see fact #5 for the
     measured code/data split.
   - HKOML2's exports do **not** include a low bank at all in what was
     provided. Unknown whether it's just not exported (shared/common
     across variants) or genuinely missing a file — worth asking the owner
     if there's additional exported material from WinKFP/ISTA for HKOML2.
4. **Naive byte-level diffing does NOT work here** (unlike the coding
   blob, which is small structured tables at fixed addresses). Evidence:
   - Diffing DKOML2's own 4 hardware-variant files
     (`9213308A/9242397A/9283870A/9347674A.0pa`, all nominally "the same"
     box-style cluster, just different physical PCB part numbers) against
     each other shows **~80% of bytes differ** in the upper banks. Each
     hardware part number is a **separately compiled and linked** firmware
     build, not a relabeled copy.
   - The low bank is more stable: `9242397A` and `9283870A` are **byte-for-
     byte identical** there; `9213308A` differs 18%, `9347674A` differs 45%.
   - Conclusion: comparing DKOML2 vs HKOML2 raw bytes will not "just show"
     a single flag the way the coding diff did. Need actual disassembly /
     structural comparison (function-level), not byte-level.
5. **Memory map (corrected 2026-08-03, measured -- supersedes the earlier
   guess that code starts at `0xF80000+0x26`):**
   - `0xF80000-0xF9BFFF` (~112 KB) is **tables/data**, not code: entropy
     3.2-5.1 with 17-62% byte self-correlation at stride 16.
   - `0xF9C000-0xFEFFFF` (~340 KB) is the **real code region**: entropy
     6.5-7.1, 2-9% self-correlation. Both firmwares agree on this split.
   - The ASCII project stamp at `0xF80000` is real, but what follows it is
     data, not logic. Disassembling `0xF80000` as code is wasted effort --
     that also explains why rendering that bank as an image looked like
     "noise": it was the wrong region.
   - Data-region differences worth a look (may be significant, may be just
     build layout -- unverified): `0xF88000-0xF8FFFF` is populated in DKOML2
     but 60%+ erased in HKOML2; `0xFEC000-0xFF7FFF` is fully erased in
     HKOML2 but populated in DKOML2.
6. **The low-bank "interrupt vector table + trampolines" reading is NOT
   confirmed -- treat it as disproven-ish (revised 2026-08-03).** The bytes
   at `0x55B3` and every 10 bytes after are fixed-layout records:
   `B1 B7 81 4C 9A <2 varying bytes> 9B EC 55`. They do not decode as code:
   the trailing `55` is `MOVX A,io`, which needs one more byte and so eats
   the first byte of the next record. That is a **data table**, and the
   "10 bytes per handler" match was pattern-fitting. Also, the real
   F2MC-16LX vector table lives at the top of bank `0xFF`, not at address 0.
   Don't build on the low bank; the code that matters is in `0xF9C000+` and
   is present in BOTH firmwares anyway.
7. Chip's official architecture reference: Fujitsu Programming Manual
   `CM44-00201-3E` (F2MC-16LX), available on bitsavers:
   https://bitsavers.trailing-edge.com/components/fujitsu/f2mc-16/F2MC-16LX/CM44-00201-3E_F2MC-LX_Programming_Manual.pdf
   — use this to verify/extend opcode handling, it's the ground truth.
8. A community-made **Ghidra processor module** for F2MC-16LX already
   exists (disassembly works, pcode is partial/incomplete per its own
   notes): https://github.com/mehmooda/F2MC-16LX — its
   `data/languages/F2MC.slaspec` file is a complete, authoritative,
   human-readable opcode table (SLEIGH DSL). `tools/f2mc_disasm.py` in this
   folder was hand-ported from that file. If the hand-rolled disassembler
   turns out insufficient, the next escalation is to actually build this
   Ghidra module (Gradle + JDK, both available in a typical dev sandbox)
   and run full Ghidra headless analysis instead of the MVP script.
9. Dead ends already explored, don't repeat:
   - `ECUFunctions/*.xml` in the BMW disk's ISTA install and `DiagDocDb.sqlite`
     (ISTA's documentation DB) — the sqlite file is **encrypted** (header
     doesn't match SQLite magic bytes), and ECUFunctions XML is just
     parameter-name translation cache. Neither has chip/hardware info.
   - WDS (Wiring Diagram System) fundamentally documents wiring/connectors,
     not internal PCB/chip design — even a working WDS session was very
     unlikely to reveal the MCU part number (this was confirmed moot once
     the chip was ID'd by physically reading the package).
   - String-searching the `.0pa` files for chip-family markers (H8S, F2MC,
     MB90, C167, V850, etc.) gave false positives (coincidental hex-digit
     matches inside the Intel HEX data, not real text labels) before the
     chip was identified physically. Physical inspection was the only
     reliable path — don't waste time trying to re-derive chip ID from the
     binary alone if it's ever in question again.

## Files in this folder

```
DKOML2/                  Intel HEX flash images + metadata for the "box" cluster
  9213308A.0pa, 9242397A.0pa, 9283870A.0pa, 9347674A.0pa   -- 4 HW-variant firmware images
  DKOML2.DAT             -- valid HW/SW-index combinations ("Zusbauvorschrift")
  DKOML2.HIS             -- flash history log
  DKOML2.HWH             -- hardware history log
  H01028K_0102FH.0ba     -- bootloader/flash-programming image

HKOML2/                  same, for the "no box" / "high" cluster (9 HW variants)

080100HKOML2.ipo,
080101DKOML2.ipo         NCS Expert flash-programming job scripts (bootloader
                         logic: Authentisierung -> FLASH_LOESCHEN -> FLASH_SCHREIBEN
                         -> signature check). Confirms: writing a patched image back
                         via the official flash job requires passing a challenge-
                         response auth AND a post-write signature check
                         (FLASH_SIGNATUR_PRUEFEN in komb87.prg) -- a naive "patch and
                         reflash via WinKFP" plan will very likely be rejected unless
                         that signature scheme can be satisfied or bypassed. Treat
                         firmware patching as a read/understand exercise for now, NOT
                         a "flash it back" plan, until that's solved.

10flash.prg              generic EDIABAS flash-parameter job file (BIP 06.04.00,
                         2007) -- not KOMBI-specific, mentions "Power-PC" only in a
                         generic multi-ECU AIF-size comment. Not a useful lead.

ANALYSIS_NOTES.md        Running research log -- READ THIS FIRST, it has the full
                         narrative history of the investigation with more detail
                         than this handoff doc.

tools/
  parse_ihex.py          Intel HEX -> {address: byte} dict + segment list.
                         `python3 parse_ihex.py <file.0pa>` to inspect any file.
  dump_flat.py           .0pa -> flat binary (gaps filled 0xFF), for feeding a
                         disassembler or Ghidra/IDA import.
                         `python3 dump_flat.py <in.0pa> <out.bin> [lo] [hi]`
  diff_hex.py            byte-level diff of two .0pa files over an address range,
                         grouped into contiguous runs.
                         `python3 diff_hex.py <a.0pa> <b.0pa> [lo] [hi]`
  f2mc_disasm.py         F2MC-16LX instruction decoder (see below).
                         `python3 f2mc_disasm.py <flat.bin> [start_addr] [count]`
  f2mc_cfg.py            Recursive-descent disassembler / function finder.
                         Follows CALL/JMP/branches, stops at RET, emits a
                         function table with mnemonic-sequence signatures.
                         `python3 f2mc_cfg.py <f.0pa> --range 0xF9C000,0xFF0000 --json out.json`
                         `python3 f2mc_cfg.py <f.0pa> --func 0xFA012D`  (dump one function)
  f2mc_batch.py          Analyze ALL variants of both families in parallel.
                         Auto-detects the code region per file by entropy.
                         `python3 f2mc_batch.py /tmp/fw DKOML2/*.0pa HKOML2/*.0pa`
  f2mc_family.py         Family-level comparison with a built-in control:
                         reports within-family vs across-family agreement,
                         then signatures unanimous in one family and absent
                         from the other.  `python3 f2mc_family.py /tmp/fw`
  f2mc_pairdiff.py       Re-pairs family-discriminating functions by sequence
                         similarity and prints the differing region, since a
                         one-instruction change otherwise appears as two
                         unrelated entries.  `python3 f2mc_pairdiff.py /tmp/fw`
  f2mc_compare.py        Structural DKOML2-vs-HKOML2 comparison from two
                         f2mc_cfg JSON dumps. Filters to call-confirmed
                         entries in the code region, then matches on
                         operand-free mnemonic signatures.
                         `python3 f2mc_compare.py dk.json hk.json`
  F2MC-16LX/             Cloned github.com/mehmooda/F2MC-16LX -- the SLEIGH
                         spec used as ground truth for the opcode table.
```

## State of `f2mc_disasm.py` — what works, what doesn't

**Solid / verified by hand-tracing:**
- All fixed-length opcodes `0x00–0x6B` (NOP, MOV/MOVW/MOVL/MOVX variants,
  ADD/SUB/CMP/AND/OR/XOR families, PUSHW/POPW, BRA/JMP/JMPP/CALL/CALLP/RET/
  RETP/INT/INTP/RETI).
- The `0x80–0xFF` short register-form block (very regular nibble-based
  encoding: `MOV`/`MOVW`/`MOVX` to/from `R0-R7`/`RW0-RW7`, `MOVN`,
  `CALL VCT4[n]`, `Bcc rel`).
- Instruction **length** computation for everything above is correct (this
  matters most for staying byte-aligned during a linear sweep).

**Approximate / needs real work:**
- ~~`0x6C` (bit ops)~~ — **DONE (2026-08-03)**, see below.
- `0x6E` (block move / fill / scan: MOVSI/MOVSD/MOVSWI/MOVSWD/SCEQI/SCEQD/
  FILSI/FILSWI) — mnemonic-only, no operand rendering.
- `0x6F` (extended ALU ops incl. MUL/DIV/ROLC/LSL family on `@A`/bank
  registers) — mnemonic-only in most cases, some length special-cases
  hardcoded from spot-checking the spec, not exhaustively derived.
- **`0x70–0x7F` — DONE (2026-08-03).** Full addressing-mode decode ported
  from `F2MC.slaspec`'s `ear`/`earw`/`earl`/`v70var` productions (the repo
  is cloned locally at `tools/F2MC-16LX/`). Implemented in `disasm_70()` +
  `_ext_addr_operand()`/`_ext_operand()`/`_H3_TABLE` in `f2mc_disasm.py`.
  Renders real operands: `@RWn+d8`, `@RWn+d16`, `@RWn+RW7`, `@DTB:RWn` /
  `@ADB:RW2` / `@SSB:RW3` (bank is hardwired to the register index for the
  `b34=1` indirect form — RW0/RW1→DTB, RW2→ADB, RW3→SSB), PC-relative
  `REL[addr]`, absolute `[addr16]`. Verified: all 4096 `(opcode, byte2)`
  combinations decode without exceptions with sane instruction lengths;
  spot-disassembly of real DKOML2 code produced plausible instructions.
  Known simplification: prefix-override bytes (`PCB:`/`DTB:`/`ADB:`/`SPB:`,
  opcodes `0x04-0x07`) that would override the default DTB bank on
  `@RWn+d8`/`@RWn+d16` forms are not tracked across instructions (decoder
  is per-instruction, not stateful) — operands from those forms are
  rendered without an explicit bank tag.
- **`0x6C` (bit ops) — DONE (2026-08-03).** The most important group for this
  project: every lamp/indicator/flag in cluster firmware is a bit, so "does
  this display element get a box?" most likely lives as a
  `SETB`/`CLRB`/`BBC`/`BBS` on a display flag byte. Byte2 layout: `[7:5]`
  operation, `[4:3]` addressing mode (0=io 1B, 1=dir 1B, 3=addr16 2B, 2=not
  defined by the spec), `[2:0]` bit number. **A real length bug was found and
  fixed here**: operation 7 is `WBTC` in io mode (NO trailing rel byte) but
  `SBBS` in addr16 mode (WITH one) — the old code always added the rel byte
  for operation 7, which would shift every following instruction by one.
  Still not done: `0x6E`/`0x6F` (rare, mnemonic-only).

**Other bugs found and fixed while building the CFG tool (2026-08-03):**
- `JMP`/`CALL addr16` (`pcaddr16`) ignored the bank. For code in bank `0xF8`
  the target is `0xF8xxxx`; the bare `addr16` was being printed. Now taken
  from PCB, i.e. the instruction's own bank.
- PC-relative targets were computed flat. The F2MC-16LX PC is 16-bit inside a
  bank and does NOT carry into the bank number — added `pcrel()` and moved
  all 8 target computations onto it.
- In `0x70-0x7F` the PC-relative form was computed from the end of the
  instruction; the spec says `reloc = inst_start + d16`, i.e. from the start.
- Cosmetic: `f"[0x{fmt_imm(...)}]"` printed a doubled prefix (`[0x0x1234]`).
## State of `f2mc_cfg.py` (recursive-descent) — works, validated

Follows `CALL`/`CALLP`/`JMP`/`JMPP`/conditional branches, stops at
`RET`/`RETP`/`RETI`, memoizes decoded instructions, and emits a function
table (entry, size, calls, mnemonic-sequence signature). A far `JMP` (other
bank, or >0x4000 away) is treated as a tail call rather than inlined —
otherwise one jump merges half a bank into a single "function".

Seeding: scan for `LINK #imm8` (0x08, the standard frame prologue) plus
pointers from the `CALL VCT4` tables.

**Validation on bank `0xFA0000-0xFB0000`:**

| | DKOML2 | HKOML2 |
|---|---|---|
| LINK seeds | 1025 | 776 |
| clean functions (reach RET, not truncated, <5% junk) | 971 (94.7%) | 757 (97.6%) |
| undecodable bytes | 3 of 137046 insns | 0 of 125514 |

Sample output — reads like real code (an interrupt-disabled critical section):

```
FA012D: LINK 0x00           ; prologue
FA012F: AND CCR, 0xBF       ; disable interrupts
FA0131: BBC [0x037F]:2, ... ; test a bit
FA0136: SETB [0x036B]:3
FA013D: BZ ...
FA013F: SETB [0x036B]:4     ; "yes" branch
FA0145: CLRB [0x036B]:4     ; "no" branch
FA0149: OR CCR, 0x40        ; re-enable interrupts
FA0178: UNLINK / RETP       ; epilogue
```

Known limitations: indirect flow (`JMP @A`, `JMP earw`, `CALL earw`, `JCTX`)
ends a path unresolved; bank-override prefixes aren't tracked across
instructions; `CALL VCT4[n]` resolves only for n=8..15 (the pointer table is
in the top 32 bytes of a bank and the `.0pa` exports stop at `0xXXFFEF`).

## ★ PRIME CANDIDATE FOUND (2026-08-03): gear-indicator attribute table

A 4-byte field sits immediately before the gear-indicator character table in
the data region, and it separates the two families perfectly:

| Family | 4 bytes before the character table | Variants |
|---|---|---|
| DKOML2 (box) | **`01 02 01 01`** | **4 of 4** |
| HKOML2 (no box) | `00 00 00 FF` (filler) | **9 of 9** |

**13 of 13 firmwares, no exceptions.** Not build noise: each of the 13 files
places the table at its own address (different link layout), yet the contents
of this field track the family exactly.

The character table itself is identical in both families (61 bytes):

```
" 1234567         <>      1234567     PRPN NND        SM     C"
      ^^^^^^^                ^^^^^^^      ^^^^^^^^        ^^
      gear numbers           numbers      P R N D         Sport/Manual
```

**How it was found:** not by disassembly, but by ASCII-string search in the
`0xF80000-0xF9BFFF` data region (the one the entropy map identified as
tables). The `PRND`+digits string exists in both firmwares; comparing its
surroundings exposed the 4-byte difference.

**Code-side confirmation.** Every indexed table lookup (the idiom
`ZEXTW; ADDL A,#imm32; MOVL RL2,A`) was enumerated: 41 in DKOML2, 36 in
HKOML2. The gear-display table group maps one-to-one between families:

| DKOML2 | HKOML2 | contents |
|---|---|---|
| **`0xF83C60` <- code `0xFAFB83`** | **absent, zero references** | **`01 02 01 01`** |
| `0xF83C64` <- `0xFAFCCC` | `0xF82000` <- `0xFBF75F` | " 1234567..." |
| `0xF83C74` <- `0xFAFCBC` | `0xF82010` <- `0xFBF74E` | " <>" |
| `0xF83C78` <- 4 sites | `0xF82014` <- 4 sites | gear numbers |
| `0xF83C88` <- 2 sites | `0xF82024` <- 2 sites | " PRPN NND" |
| `0xF83C98` <- 2 sites | `0xF82034` <- 2 sites | " SM" |
| `0xF83CB8` <- `0xFBD0E3` | `0xF82054` <- `0xFBFC9C` | numeric table |

**Every table in the group has an exact counterpart except one.** DKOML2
performs one extra indexed lookup that HKOML2 does not.

The lookup (DKOML2 9213308A, inside function `0xFAFAA6`):

```
FAFB80: MOV  A, [0x0CFD]        ; index/selector from RAM
FAFB83: ZEXTW
FAFB84: ADDL A, 0x00F83C60      ; + base = the 01 02 01 01 block
FAFB89: MOVL RL2,A              ; RL2 = &attr[index]
FAFB8B: MOV  A,@RL2+0x00        ; A = attr[index]
FAFB8E: MOVW [0x0CF6],A         ; result to RAM 0x0CF6
```

RAM tracing: `0x0CFD` (index) has 3 accesses, all inside the gear module
(`0xFAF824` write, `0xFAFB80` read, `0xFAFDA7` write). `0x0CF6` (result) has
4 writes and exactly **one** read -- a getter at `0xFAFEFD` ("if condition
return 0, else return RAM[0x0CF6]").

**Why this is probably the feature.** The DKOML2 board is marked
`PL2-DKG E89` -- DKG = Doppelkupplungsgetriebe, the dual-clutch box. The
frame around the gear letter is most likely the standard DKG gear-display
style, i.e. a deliberate variant feature. `01 02 01 01` looks like a
"render style per index" table for 4 indices.

**NOT yet proven:** the path from `RAM[0x0CF6]` to the actual frame drawing.
What IS proven: (a) the field separates the families across all 13
firmwares, (b) it sits inside the gear-indicator data group, (c) DKOML2 has
a dedicated lookup for it while HKOML2 has no reference to that location at
all, (d) it is the only table in the group without a counterpart.

## Negative result: the 96 "same shape" functions were a dead end

Worked through as planned. The tightest candidates turned out to be:

1. **Equivalent codegen.** Pair `0xFA2545`/`0xFA16B2`: box does
   `MOVN A,#3; ANDW A`, no-box does `AND A, 0x03` -- the same "mask with 3".
2. **The same thing hidden by operand width.** Pair `0xFA66BA`/`0xFA57D7`
   (similarity 0.9997): box masks `& 0x0001`, no-box `& 0xFF01`. Looks like
   a real difference, but the result is stored with a **byte** instruction
   (`MOV @RW5+0x00,A`), so the high bits are discarded and both masks are
   equivalent.
3. **Diff-alignment artifacts.** With repeated mnemonics SequenceMatcher
   picks an arbitrary insertion point, so the "difference" lands on an
   instruction present in both.

The "different compiler versions" hypothesis was tested and **rejected**:
the `MOVN->ANDW` idiom occurs at 93.6 vs 95.2 per 10k instructions, and
mnemonic distributions match overall (ratios 0.89-1.21).

A methodology bug was also fixed: box-only functions were initially matched
only against nobox-only functions, but a function can be present in SOME
HKOML2 variants and land in neither list. Matching against the full HKOML2
pool (1971 signatures from 9 variants) cut "103 unique" down to 62. The
largest of those, `0xFEC638`, disassembles to a peripheral-shutdown routine
(clears `IO[0x2D]`, `IO[0x5E]`, `IO[0x50]`... per mask bit) -- unrelated to
display.

**Lesson:** mnemonic-sequence comparison is simultaneously too coarse (it
drops the operands where constants live) and too brittle (any equivalent
re-encoding breaks the hash). Searching the DATA was far more productive
than searching the code.

## Cross-check against the DBC-mega-merge project (2026-08-03)

`~/Work/Develop/BMW/DBC-mega-merge`
(github.com/Maseg535/E90-and-e8x-DBC-mega-merge-project) had NOT been used
in the firmware work before -- an oversight, it is directly relevant.
386 messages, 430 signals, with empirical HIL-bench additions.

**`0x1D2` (466) `TransmissionDataDisplay`, EGS -> Kombi:**

| Signal | Bits | Meaning |
|---|---|---|
| `ShiftLeverPosition` | 0-3 | 1=P, 2=R, 4=N, 8=D (HIL-validated) |
| `GearAct` | 12-15 | raw-4 = gear 1..6, only in Sport/Manual |
| **`ShiftLeverMode`** | **32-33 (2 bits)** | **0=Drive/Normal, 2=Sport/Manual** |
| `xFF` | 40-47 | **M3 DCT-specific mode byte**; always 0xFF on ZF 6HP19 |

DBC comment: *"Dashboard shows D1-D6 in Normal, S1-S6 in Sport, M1-M6 in
Manual."*

**Two independent matches with the attribute table found in firmware:**

1. `ShiftLeverMode` is a **2-bit** field -> 4 possible values. The table
   `01 02 01 01` is exactly **4 bytes**. A 2-bit field indexing a 4-byte
   table fits.
2. The firmware character table maps onto the documented behaviour:
   `" 1234567  <>  1234567  PRPN NND  SM  C"` -- gear digits, the letters
   `P R N D`, and **`SM`** = Sport / Manual, precisely the modes the DBC
   documents.

`0x304` (772) `GearDisplay` enumerates selector states (0xE3=Park,
0xC2=Reverse, 0xD1=Neutral, 0xC5..0xCA=Gear1..6). DKG is its own bus node
with `0x0B8 Torque_request_DCT`, `0x37D Status_DKG`, and `0x3B1
TransmissionData3` (the last one received by Kombi).

**Community corroboration.** e90post / NA M3 / SpoolStreet threads agree
that DCT/DKG cars show the gear differently in the cluster, and that
attempts to get the DCT gear display on a normal automatic **by coding
alone have failed** -- which matches this project's own earlier proof that
the FSW/PSW blobs are bit-identical. External sources therefore
independently support the conclusion that this is a cluster-variant trait,
exactly what the 4/4 vs 9/9 split of `01 02 01 01` shows.

**What did NOT work (do not repeat).** Trying to locate the CAN filter
table in the firmware failed two ways: (a) searching CAN IDs as 2-byte
values is pure noise -- in 500 KB any byte pair occurs dozens of times, so
every ID "appears" in every firmware; (b) searching for runs of ascending
IDs at a constant stride returns artifacts (incrementing byte patterns like
`0B1 0B3 0B5 0B7...`), and the high "% known to DBC" only reflects how
dense real IDs are in the 0x0A0-0x0C0 range. The right approach: the
MB90F395HA has an **on-chip CAN controller**; message IDs are written by
init code into its I/O registers, so look for that init code, not for a
constant table in the data region.

**github.com/topics/e90** -- 8 repos, little new: `veikkos/e90-can-cluster`
and `ilicmiljan/open-can-controller` were already in this document's
reference list (veikkos confirms the cluster shows gear + a "gear
extension" M/S/P/A/N, but documents neither the box nor trim differences);
`Maseg535/E90-and-e8x-DBC-mega-merge-project` is the local DBC project
above and is by far the most useful; the rest
(`kmalinich/node-bmw-client`, `nberlette/bmw-dbc`,
`TeksuSiK/e87-cluster-simhub`, `foxpress-design/BimmerDimmer`) are bus/sim
tooling with no bearing on firmware internals.

## ★ 0x1D2 parser found; the 0x0CFD hypothesis is REFUTED but the chain closes

**Method:** not by hunting the CAN ID (that had already failed) but backwards
from the variable. `0x0CFD` had two writers; `0xFAFDA7` turned out to be a
bulk reset (`MOVN A,#0` then a run of stores). The real source is `0xFAF824`
inside function `0xFAF7FF`.

```
FAF801: CLRB [0x2632]:0          ; clear "message updated" flag
FAF805: [0x4140] & 0x0F -> [0x0D02]    ; B0 bits 0-3
FAF80D: [0x4141] >> 4   -> [0x0D01]    ; B1 bits 4-7
FAF817: [0x4144] & 0x0F -> [0x0D00]    ; B4 bits 0-3
FAF81F: [0x4141] & 0x03 -> [0x0CFD]    ; B1 bits 0-1   <-- our index
FAF827: BBS [0x09FB]:3, FAF856         ; coding-bit gate
FAF82C: [0x4145] nibbles -> [0x0D07]   ; B5
FAF856: BBS [0x2632]:0, FAF801         ; updated mid-read -> re-read
FAF85D: RET
```

The `CLRB flag` ... `BBS flag, loop` bracket is a lock-free re-read loop --
how you read a buffer an ISR can overwrite, confirming `0x4140` is a CAN
receive buffer.

**Field-by-field against DBC `BO_ 466` (DLC 6):** B0 bits 0-3 =
`ShiftLeverPosition`; B1 bits 4-7 = `GearAct`; B4 bits 0-3 covers
`ShiftLeverMode`; B5 = `xFF` (the M3 DCT byte). Six consecutive bytes
`0x4140-0x4145` are read and the DBC DLC is 6. Five independent fields match.

**REFUTED:** `0x0CFD` is **not** `ShiftLeverMode`. That signal lives in byte
4 (bits 32-33) and the firmware puts it in `0x0D00`. `0x0CFD` is **byte 1,
bits 0-1** -- and the DBC does not describe bits 8-11 of `0x1D2` at all
(0-3 = ShiftLeverPosition, 4-7 = its XOR, 12-15 = GearAct). So it is an
**undocumented 2-bit field**. The shape of the hypothesis (a 2-bit field
from 0x1D2 indexes the 4-byte table) held; the specific field did not.

**Third independent family split.** Scanning all 13 firmwares for the idiom
`MOV A,[src]; MOVN A,#3; ANDW A; MOV [dst],A`: the extraction from
`[0x4141]` is present in **4 of 4** DKOML2 and **0 of 9** HKOML2. The source
address `0x4141` is identical across all four DKOML2 builds while the
destination moves (`0x0CFD`, `0x0B11`, `0x0B23`, `0x0B24`) -- so the buffer
sits at a fixed address rather than being compiler-allocated.

**Side by side.** HKOML2 (9119936B, `0xFBF39E`, buffer base `0x0332`) parses
the same message with the same layout -- B0 low nibble, B1 high nibble,
B4 (= base+4) low nibble, then the same coding-bit gate -- and **differs by
exactly one extraction: DKOML2 additionally takes B1 bits 0-1.** DKOML2 also
handles B5 (the DCT byte) whereas HKOML2's gate body is empty (its branch
targets the very next instruction).

**The data path is now closed except for the last hop:**

```
CAN 0x1D2, byte 1, bits 0-1     (undocumented; only DKG clusters read it)
  -> RAM[0x0CFD]                (FAF824)
  -> index into table 0xF83C60  (FAFB84, ADDL A,#0x00F83C60)
     contents: 01 02 01 01      (4/4 DKOML2, 0/9 HKOML2)
  -> RAM[0x0CF6]                (FAFB8E)
  -> getter 0xFAFEFD            (its only reader)
  -> ??? rendering              (still unproven)
```

Three independent family splits now support it -- the data table, the lookup
into it, and the CAN field feeding it -- each 4/4 versus 0/9.

**Worth contributing back to the DBC project:** `0x1D2` byte 1, bits 0-1 is
an undocumented 2-bit signal read only by DKG clusters, driving the gear
display style. The DBC currently leaves bits 8-11 of that message undefined.


## ★★ CHAIN CLOSED: code that draws the box found (2026-08-03)

The getter for `0x0CF6` is the function with entry **`0xFAFEB3`** (not `0xFAFEFD`, which is
an instruction inside it). It returns the attribute only if
`([0x09FB] >> 6) == 2` (a two-bit coding field), otherwise 0.

**Exactly one caller: `0xFE6197`**, inside function **`0xFE616F`** — and this
turned out to be the gear-indicator rendering code. Markers: `CBNE A, 0x20`
(comparison against an ASCII space from the character table found above), building a string of
1 or 2 characters (`D` vs `D3`/`S4`), centering
`SUBW A,@RW3-0x0E; NEGW A; LSRW A` = `(width − text_width)/2`.

The attribute is placed in `RW6` (`FE619C`) and used in three places:

```
FE6257: A=RW6 / CMPW #2 / BNZ →   ; if 2 — tick the blink timer:
FE625C:   now=[0xF9FF7A]; if now-[0x180C] > 50 -> toggle [0x2CDE]

FE62DD: A=RW6 / CMPW #1 / BZ  → FE62EC   ; attribute 1 -> draw box
FE62E2: A=RW6 / CMPW #2 / BNZ → FE6346   ; not 2 -> no box
FE62E7: A=[0x2CDE] / BZ       → FE6346   ; 2: box only during blink phase
FE62EC: ─────── box-drawing block ────────
FE6346: ─────── text only, no box ────────
```

Block `FE62EC`:

```
FE62EC: MOVL A,0xAAAAAAAA -> CALLP [0xFDBA65]   ; 50% dither pen pattern
FE62F9: PUSHW RW0,RW2, #2      -> CALLP [0xFDBE94]  ; horizontal line (top)
FE630A: PUSHW RW0,RW2, RW4-1   -> CALLP [0xFDBE94]  ; horizontal line (bottom)
FE6318: PUSHW RW2, #3, A-2     -> CALLP [0xFDBED7]  ; vertical line (left)
FE6329: PUSHW RW0, #3, A-2     -> CALLP [0xFDBED7]  ; vertical line (right)
FE633A: ...                    -> CALLP [0xFDBC98]  ; then the text itself
```

That these are horizontal and vertical was verified directly in the primitives. Both
offset coordinates by the window origin (`[0x1716]`=X, `[0x1718]`=Y):
- `0xFDBE94` adds X to **two** arguments and Y to **one**
  → two X coordinates + one Y = **horizontal line** (→ `0xFDEA3B`)
- `0xFDBED7` adds X to **one** and Y to **two**
  → one X + two Y = **vertical line** (→ `0xFDEAC2`)

Two horizontal + two vertical = **a rectangular outline around the
gear character. This is the box we were looking for.**

### Full chain from bus to pixels

```
CAN 0x1D2, byte 1, bits 0-1      undocumented field, read only by DKG
  -> RAM[0x0CFD]                 FAF824   (4/4 DKOML2, 0/9 HKOML2)
  -> attr = [0xF83C60][index]    FAFB84/FAFB8B, table 01 02 01 01
  -> RAM[0x0CF6]                 FAFB8E
  -> getter 0xFAFEB3             gate ([0x09FB]>>6)==2
  -> render 0xFE616F, attr->RW6  FE619C
  -> attr==1 : steady box
     attr==2 : blinking box (period 50 ticks)
     otherwise : text only, no box
  -> box = 2 horiz. + 2 vert. lines = rectangle
```

The table values `01 02 01 01` now read meaningfully: indices 0, 2, 3
give **1** (steady box), index 1 gives **2** (blinking box). HKOML2 has no
table, no lookup, and never computes the attribute — the box-drawing branch
is never reached.

### Caveat on what is proven

The line primitives (`0xFDBE94`/`0xFDBED7`) and the `0xAAAAAAAA` pattern are present in
**both** families (the pattern appears 6-8 times in each firmware) — they are
general-purpose and used by other UI elements. The difference is not
the presence of drawing code, but that HKOML2 never computes the attribute
that would enable this branch. That is precisely what the three independent
family splits confirm, with scores of 4/4 versus 0/9.


## ⚠️ CORRECTION from the owner (2026-08-04): the box is NOT tied to transmission type

Denis reported empirical data refuting the "box = DKG display style"
interpretation:

- his car has a **regular ZF 6HP automatic**, yet the square is drawn;
- according to a poll of other owners, the square is also present with **GM 6L45**.

Tying it to DKG was a stretch: it was based on the board marking
`PL2-DKG E89` and forum discussions rather than on the code. **Consider it refuted.**

### But the code predicted this — we should have noticed earlier

The table at `0xF83C60` is exactly 4 bytes `01 02 01 01`, and the index is masked
`& 0x03` (maximum 3). That means:

| Index | Attribute | What is drawn |
|---|---|---|
| 0 | 1 | solid box |
| 1 | 2 | **blinking** box |
| 2 | 1 | solid box |
| 3 | 1 | solid box |

**There is no 0 value in the table.** Since `attr==1` and `attr==2` both lead into
the box-drawing block (`FE62DD`/`FE62E2`), whenever this branch runs, the box is
drawn ALWAYS, regardless of transmission. Owner observations are completely
consistent with this.

**What the 2-bit CAN field actually does:** it selects not "box or no box," but
**solid vs. blinking**. Blinking occurs only at index 1
(timer at `FE6257`, period 50 ticks, phase in `[0x2CDE]`).

Bottom line: the box/no-box difference is determined **solely by the firmware variant**
(DKOML2 vs. HKOML2), not by which transmission is installed in the car. All three
family splits of 4/4 vs. 0/9 say exactly that.

### The only "no-box" path inside DKOML2 itself

Getter `0xFAFEB3` returns 0 (no box) if
`([0x09FB] >> 6) != 2` **AND** `DIR[0x71] < 4` (`0xFC8D66` is simply
`MOV A, DIR[0x71]; RETP`). With a 6-speed transmission, the second condition is
false, which is why the box appears. This is a more interesting lever than the
CAN field — and worth digging into for the project's end goal.

### Is a log from the car needed?

To explain the square — **no**, the code closes the question. A log would only
answer the narrow question of whether field `0x1D2` byte 1 bits 0-1 ever takes
the value 1 on a specific car (in which case the box should blink).

**Cheaper model check, no hardware needed:** has the owner ever seen the square
blink? If not, the field on his car is never equal to 1. That falsifies or
confirms the analysis for free.


## Analysis of 0x09FB and DIR[0x71] (2026-08-04)

The owner has never observed blinking → field `0x1D2` byte 1 bits 0-1 on his car
is never equal to 1. Consistent with the table: indices 0/2/3 produce a solid box.

### 0x09FB — central configuration byte

**133 reads and ZERO writes** across the entire code region (neighboring addresses
`0x09E2`, `0x09F2`, `0x09F4`, `0x09F8` have normal read/write pairs — so this is
not a search artifact). That means the byte is populated at initialization via a
block copy rather than a normal write.

Used throughout the firmware:
- **bit 3** — gates roughly thirty behaviors (`BBS/BBC [0x09FB]:3`),
  including handling of byte B5 in the `0x1D2` unpacker
- **bits 4 and 5** — checked separately (`MOVB A,[0x09FB]:4/:5`)
- **bits 6-7** — 2-bit value, compared against 2 in the box getter

### DIR[0x71] = address 0x0171

`DIR` is the direct page, effective address `DPR:adir`. The instruction
`MOV DPR,A` (`6F 14`) is **absent** in the code region (95 matches of the byte
pair turned up only in the data region `0xF88xxx` — coincidental).
That means DPR remains at its reset value `0x01`, and `DIR[0x71]` = `0x0171`.

**7 reads, zero writes** — also a configuration value. All seven are in a tight
block `0xFC8CAD-0xFC8D66`, where it is used as an **index into three function
pointer tables**:

```
FC8CAD: A = DIR[0x71] ; ZEXTW ; A *= 2
FC8CB4: ADDL A, 0x00F84084      ; base (two others: 0xF84078, 0xF8406C)
FC8CBB: MOVW A,@RL2+0x00        ; load pointer
FC8CBF: CALL RW4                ; indirect call
```

The tables are spaced 12 bytes apart → 6 entries each → **range DIR[0x71] = 0..5**.
Boundary function `0xFC882C` substitutes 6 by default (`MOVN A,#6`), which is
consistent. `0xFC8D66` is a trivial accessor `MOV A, DIR[0x71]; RETP`.

### ⚠️ Comparison direction: the community spec is unreliable

For `CMPW A` (opcode 0x2B), `F2MC.slaspec` contradicts itself: flags V and C are
computed from `AL - AH`, while Z/N are computed from `AH - AL`. This is exactly
the case where the module itself notes that pcode is incomplete.

**Resolved empirically**, using code with unambiguous semantics (`0xFE627D`):
`RW0` there is 1 or 2 (number of characters), and the branches yield widths
`0x1C`=28 and `0x25`=37. Two characters must get the wider box. Therefore `BLE`
triggers when `RW0=1` — meaning the pattern `MOVN A,#k; CMPW A; Bcc` reads as
**"loaded_value cc k"**, not the other way around.

### Resulting box condition

```
attr = 0 (NO box)  <=>  ([0x09FB] >> 6) != 2  AND  DIR[0x71] < 4
otherwise               attr = table[index] = 1 or 2 -> box is drawn
```

With a 6-speed transmission, `DIR[0x71]` (range 0..5) is at least 4, so the box
is drawn — **this agrees with both the owner's ZF 6HP and the reports about
GM 6L45**. The model predicts what is observed.

### Practical takeaway

Inside DKOML2 itself, a "no-box" path exists, but it is controlled by **two
configuration values, not by code and not by the CAN field**. Code does not write
either one — both are loaded during initialization.

Important caveat: the fact that they are not written in the code region **does
not prove** that the source is specifically coding (FSW/PSW). It could be EEPROM,
a block copy through pointers, or initialization code outside the scanned range.
Must be verified separately.

Indirect consideration: byte-for-byte identical coding blocks on both clusters
would mean these values are the same in both, i.e., they are **not the cause**
of the box/no-box difference (the cause is the presence of the attribute table).
Still, they remain a potential lever for controlling the box.


## Searching for initialization code of 0x09FB / 0x0171 — hit a wall (2026-08-04)

What was checked and what came back:

1. **No direct writes anywhere in the entire image** — neither `MOV [0x09FB],A`
   (0x53) nor `MOVW` (0x5B), including the low bank. Not just in the code region.
2. **DPR is not reassigned** — `MOV DPR,A` (`6F 14`) is absent from the code
   region; 95 matches of the byte pair occurred only in the data area `0xF88xxx`
   and are coincidental. Therefore `DIR[0x71]` = `0x0171`.
3. **No writes to DIR[0x71]** — not a single aligned one (7 references, all reads).
   Two candidates in the low bank (`0x000D17`, `0x001677`) were not checked for
   alignment — the low bank has not yet been disassembled as code.
4. **Immediate loads of nearby addresses** (`0x09F0`, `0x09D6`, `0x09F5`...)
   lead not into initialization, but into the **diagnostics layer**: nearby is
   `MOVSI` (block move) with buffers and identifier `0xE7`, plus
   `CLRB [0x09F1]:1`. So the `0x09Dx-0x09Fx` block is serviced by diagnostics,
   and `0x09FB` lies inside it.

**Conclusion:** both values are written by a block copy whose destination address
is computed at runtime (typical for applying coding via a table of elements).
This cannot be extracted statically without analyzing either the low bank as code
or the diagnostic handler that writes coding.

### What would actually help (requested from the owner)

- **NETTODAT FSW/PSW from both clusters** — raw bytes of the coding block.
- **SPDATEN for KOMBI** — FSW/PSW descriptions: parameter names and their byte/bit
  layout.

Specific question for this data: is there a coding parameter occupying **2 bits**
with value **2** (candidate for `[0x09FB]` bits 6-7), and a parameter that is a
**small index 0..5** (candidate for `0x0171`)? Plus check whether they map to
already known names like `GETRIEBE_ART` / gear count.

Note: byte-for-byte identical NETTODAT on both clusters means these values are
identical in DKOML2 and HKOML2 — i.e., they are **not the cause** of the
box/no-box difference. But they remain a potential lever for controlling the box.


## ★ NETTODAT + SPDATEN analysis (2026-08-04)

### Previous conclusion "coding blocks are byte-for-byte identical" — REFUTED

The owner provided traces and rightly questioned the earlier check.
Files: `high box.trc` = DKOML2 (chip 1051, board `PL2-DKG E89`),
`high no box.TRC` = HKOML2 (chip 1121, board `E9XHIGH`). Both clusters are
"high" — that refers to the trim/feature tier (extended vs. base low), not the
firmware name; there is no contradiction with earlier conclusions.

**297 bytes in each, 31 differ.** They are not identical.

### Byte 0 of each block is a checksum (XOR)

Verified: `byte0 == XOR(remaining bytes)` in **15 blocks out of 16**
(the exception is `003B0200`). Independent confirmation: the SPDATEN name table
contains the parameter `CSUM_ST_ANZEIGE_1` (0x0098) — "checksum of
Steuerung_Anzeige_1".

So 9 of the 31 differences are a consequence, not a cause. **There are 22 real
differences.**

### Block names obtained from KMBI_PL2.C09

File `SP-Daten 69.0/E89/daten/KMBI_PL2.C0[5-9]` — coding description for the
PL2 KOMBI family. Blocks are extracted by the signature
`30 00 00 00 00 00 00 <length> 00 <name>\0`.

**Mapping verification:** the block order and sizes in the file matched the
blocks in the trace exactly for all 11 present blocks (18, 64, 9, 2, 12, 19,
30, 6, 20, 32, 11 bytes). Match on two independent criteria.

| Address | Size | Block name |
|---|---|---|
| `00300000` | 18 | Steuerung_Anzeige_1 |
| `00300100` | 64 | Check-Control |
| `00300200` | 9 | WEG |
| `00300300` | 2 | Ausstattung_1 |
| `00300400` | 12 | CHECKCONTROL_ALIVE |
| `00300500` | 19 | Tank_Prozess |
| `00300600` | 30 | Tank_Input |
| `00300700` | 6 | ACC |
| `00300800` | 20 | Aussentemperatur |
| `00300900` | 32 | CBS_01 |
| `00305000` | 11 | Ausstattung_PL2 |
| `00310600`, `003B0200`, `003C03/04/0F` | | not in C09 (different SG/index) |

### 22 real differences

| Block | Byte | box | nobox | Assessment |
|---|---|---|---|---|
| **Steuerung_Anzeige_1** | **14** | **00** | **02** | **top candidate** |
| Check-Control | 61 | 7F | 7E | 1 bit |
| CHECKCONTROL_ALIVE | 1,3,4 | | | history/counters |
| ACC | 5 | F6 | FA | |
| Aussentemperatur | 18 | 36 | 18 | calibration |
| CBS_01 | 3,16,23 | | | service intervals |
| **Ausstattung_PL2** | **5,9,10** | | | **candidate (equipment)** |
| `003B0200` | 0,2,5,7 | | | unknown block |
| `003C0300` | 1,2,3 | | | unknown block |
| `003C0400` | 2,3 | | | unknown block |

Most differences are expected for two used clusters from different cars:
mileage, service counters, calibrations. Two blocks stand out:
**`Steuerung_Anzeige_1`** ("display control", byte 14 differs by exactly one
bit: `00` on the cluster with the box vs. `02` without) and
**`Ausstattung_PL2`** ("PL2 equipment").

### ❌ What could NOT be done

Bit-level parameter names (`PARZUWEISUNG_FSW`) were not extracted. The BMW
DATEN format is not fully reverse-engineered: an attempt to decode records by
signature `30 00 00 00` produced obvious false positives (every record returned
`HEIMLEUCHTEN_NSW` — in reality it was re-reading block headers rather than
parameter assignment records). Guesses are not added to the notes.

The name table, however, was parsed successfully: `SWTFSW03.dat`, 8066
KEYID→name pairs; the rule is that **KEYID is the 2 LE bytes immediately before
the name string** (verified: `A_MAX`=0x0C7C and `A_MIN`=0x0C7D are consecutive,
and so are `A_MAX_DSC`=0x1138 / `A_MIN_DSC`=0x1139).

**Practical workaround:** the owner has `ncsdummy.zip` and an NCS Dummy shortcut
on the drive — that tool reads C0x/SWT natively and will show the bit-level
names without reverse-engineering the format. Cheaper than finishing the parser.

### Decisive experiment (reversible)

On **your own** DKOML2 cluster, change `Steuerung_Anzeige_1` byte 14 from `00`
to `02` (NCS Expert will recompute the XOR checksum itself) and check whether
the box disappears.

This is consistent with the firmware analysis: a "no-box" path was found there,
gated by configuration values (`([0x09FB]>>6) != 2` AND `DIR[0x71] < 4`), so
coding could in principle turn the box off on DKOML2.

**The reverse — enabling the box on HKOML2 via coding — still should not work**:
all 9 HKOML2 variants lack the `01 02 01 01` attribute table itself, meaning the
box-drawing code is not there. If the experiment shows otherwise, the firmware
analysis is wrong and will need to be revisited.


## ★★ CLOSED VIA SPDATEN: [0x09FB] bits 6-7 = GETRIEBE_ART (2026-08-04)

### How it succeeded (after our own format reverse-engineering failed)

I could not reverse-engineer the BMW DATEN format myself. I solved it using the
existing parser from `~/Work/Develop/BMW/BimmerDaten` (`daten_parser.py`). The
key I missed on my own: parameter records are tagged with **`0x12 0x00` at
offset +2**, groups with `0x06 0x00`, and `wortadr` is the byte offset within
the block.

Important: the actual coding index of the owner's cluster is **C08**
(NCS Expert shows `KMBI_PL2.C08 / A_PL2KMB.IPO / KOMB87.PRG`),
not C09, which I analyzed first.

### All 22 real differences named — and NONE is about the gear indicator

| Block | Byte | Parameter | box | nobox |
|---|---|---|---|---|
| Steuerung_Anzeige_1 | 14 | **DSC_VARIANTE** | wert_01 | 0x02 |
| Check-Control | 61 | KL_PREDRIVE_AUSWAHL_1 | wert_03 | wert_01 |
| CHECKCONTROL_ALIVE | 1,3,4 | ACC_ALIVE_ZAEHLER, ACC_ID_MONITOR, EPS_ALIVE_MONITOR, EPS_ID_MONITOR | | |
| ACC | 5 | TEMPOMAT_SETZ_ANZ_DAUER | wert_02 | 0x0A |
| Aussentemperatur | 18 | AUSSENTEMP_ANZ_FEHLER_1 | wert_03 | wert_01 |
| CBS_01 | 3,16,23 | CBS_GELB, CBS_STAT_11H, CBS_EINH_01H | | |
| Ausstattung_PL2 | 5 | LICHT_AUT_WERT_1/2/3 | aktiv | nicht_aktiv |
| Ausstattung_PL2 | 9 | DZM_UMRECHNUNG | wert_02 | wert_03 |
| Ausstattung_PL2 | 10 | FLA_VERBAUT | aktiv | nicht_aktiv |

DSC, cruise control, temperature sensor, service intervals, automatic lights,
tachometer scaling, high-beam assistant. **Nothing about the gear indicator.**

### All transmission parameters — IDENTICAL

| Parameter | Group | Byte | Mask | box | nobox |
|---|---|---|---|---|---|
| SPORT_ANZEIGE | Steuerung_Anzeige_1 | 5 | 02 | 0x02 | 0x02 |
| MOTORSPORT | Ausstattung_1 | 1 | 08 | 0x08 | 0x08 |
| **GETRIEBE_ART** | **Ausstattung_1** | **1** | **C0** | **0x40** | **0x40** |
| SPA_IST_GANG_ENABLE | CHECKCONTROL_ALIVE | 8 | 20 | wert_01 | wert_01 |

The project's original premise ("it's not about coding") is **confirmed** — but
now properly, parameter by parameter, rather than via the erroneous
"byte-for-byte identical blocks" claim.

### Key finding: identified what [0x09FB] bits 6-7 are

`GETRIEBE_ART` has mask **`0xC0` — bits 6-7**, and the firmware computes
`[0x09FB] >> 6` and compares it **with 2**. Parameter values per SPDATEN:

| Value | Meaning |
|---|---|
| 0 | handschalter (manual) |
| 1 | automatik |
| **2** | **ssg** (Sequentielles Schaltgetriebe) |

The check in getter `0xFAFEB3` literally means **"transmission type == ssg"**.
Both clusters are coded `automatik` (byte `0x4C`, bits 6-7 = 01 = 1),
so execution falls through to the second branch — checking `DIR[0x71] < 4`.

This is **independent confirmation of the firmware analysis from a completely
different source**: a 2-bit field at bits 6-7 compared against 2 was found first
in machine code, and then — at the exact same position with the exact same
semantics — in official BMW coding descriptions.

### ❌ Previously proposed experiment CANCELLED

I proposed changing `Steuerung_Anzeige_1` byte 14 from `00` to `02`, thinking it
was a candidate for controlling the box. **That was a mistake**: bit-level
analysis showed it is `DSC_VARIANTE` — the DSC variant, unrelated to the gear
indicator. The experiment is pointless and should not be run.

### Final, completely closed picture

```
Coding GETRIEBE_ART (Ausstattung_1 byte 1 bits 6-7) = automatik(1) on BOTH
   -> firmware: ([0x09FB]>>6) != 2 (not ssg)
   -> checks DIR[0x71]; for a 6-speed it is >= 4, so does NOT return 0
   -> attr = table[index from CAN 0x1D2 byte 1 bits 0-1]
        DKOML2: table 01 02 01 01 exists       -> attr = 1 or 2 -> BOX
        HKOML2: no table at all (0 of 9)       -> no box code   -> NO BOX
```

The box/no-box difference is determined **solely by the firmware variant**.
Coding does not set it and cannot set it.


## Search for the writer of DIR[0x71] and 0x09FB (2026-08-04): partial success

### ✅ Found startup routine and main()

`0xF9BC00-0xF9BC1F`:

```
F9BC0F: MOV A, 0x00 ; 6F 10   = MOV DTB, A    -> DTB = 0x00
F9BC13: MOV A, 0x01 ; 6F 14   = MOV DPR, A    -> DPR = 0x01
F9BC17: BBS IO[0xA1]:6, self  ; wait for hardware flag
F9BC1B: CALLP [0xFECFEB]      ; main()
F9BC1F: BRA self              ; should never return
```

**Correction to previous statement:** I wrote that `MOV DPR,A` was absent from
the code. That is incorrect — it exists at `0xF9BC15`, just slightly below the
`0xF9C000` boundary I limited the search to. The conclusion
`DIR[0x71] = 0x0171` is confirmed, now by an explicit assignment rather than by
the reset value.

`main()` = `0xFECFEB`: port initialization (writes 0xED via pointer table
`0x9F68..0x9F7C`, configures `IO[0xB0/B1/B6]`), then a single call to `0xFEC7CA`.

### ✅ RAM 0x09FB IDENTIFIED: it is Ausstattung_1 byte 1

Proven not by finding the writer, but by **content correspondence**. Parsing
`KMBI_PL2.C08` gives the layout of byte 1 of block `Ausstattung_1`:

| Bits | Parameter | How the firmware accesses it |
|---|---|---|
| 0-1 | ACC_AUSSTATTUNG | — |
| 2 | KUEHL_MTL_AKTIV | — |
| **3** | **MOTORSPORT** | `BBS/BBC [0x09FB]:3` — roughly 30 sites |
| **4** | **SCHALT_PKT_BC** | `MOVB A,[0x09FB]:4` (0xFAD7F3, 0xFE9754) |
| **5** | **SCHALT_PKT_DAUERHAFT** | `MOVB A,[0x09FB]:5` (0xFAD7E6, 0xFE9761) |
| **6-7** | **GETRIEBE_ART** | `[0x09FB] >> 6`, compared with 2 |

**Every** bit position accessed by the firmware corresponds to a specific coding
parameter. Matching across 4 independent bit positions rules out coincidence.
`RAM[0x09FB]` is a copy of `Ausstattung_1` byte 1.

This also explains why bit 3 gates dozens of behaviors: it is MOTORSPORT
(M package), which naturally affects many display elements.

### ❌ Writer NOT found; origin of DIR[0x71] NOT established

What was checked without success:
1. There are no aligned writes to `0x09FB` or `0x0171` **anywhere** — neither
   addr16 form nor dir form, neither in the high bank nor in the low bank.
2. The call tree from `main()` terminates at 16 functions: dispatch goes through
   indirect calls (`CALL VCT4`, `CALL RWn` via pointer tables) that the walker
   does not resolve.
3. Block moves (`0x6E`): out of 116 aligned ones, only 3 operate near the
   `0x09xx` region, and all are in the diagnostics layer (`0xFABExx-0xFAC0xx`);
   none writes to `0x0171`.
4. The low bank is unreliable as a source: disassembled via LINK prologues, it
   yields incoherent code (`MOVW A, IO[0xF0]`, random `SUB`/`SWAP`). The only
   "write" `0x001677: MOV DIR[0x71],0xC3` is almost certainly data disassembled
   as code (value 0xC3 is outside the 0..5 range). Consistent with the earlier
   conclusion that the low bank is not code.
5. **`DIR[0x71]` is not from coding**: C08 contains no parameter with range 0..5
   resembling a variant index or gear count.

**Conclusion:** `DIR[0x71]` is a runtime-computed variant index (it indexes three
tables of 6 function pointers each, i.e., selects a display "strategy"), not a
coding value. Where it comes from remains open.

The most likely write mechanism for both values: a generic coding-application
loop iterating over a descriptor table and writing to a computed address. To find
it, we need to resolve indirect calls — i.e., build a full call graph with
pointer-table parsing.


## Call graph via pointer tables (2026-08-04): mechanism found, writer is not

Wrote `tools/f2mc_icalls.py`: finds pointer tables by the idiom
`ADDL A,#base` -> `MOVL RLn,A` -> `MOVW A,@RLn` -> indirect `CALL/JMP`,
expands them, and adds the targets as entry points.

**Expansion result — negative:** 18 tables, 35 new entry points,
but only **+85 reachable instructions**. Indirect calls turned out not to be the
missing link.

### Additional gaps closed

- Region **`0xFF0000-0xFFC000`**, which I had never scanned before
  (previously capped at `0xFF0000`): 258 functions, 6972 instructions. No writes
  to `0x09FB`/`0x0171` there either.
- Across the **entire image** (178,298 instruction addresses checked):
  no direct writes to these two addresses in any addressing mode.

### ✅ Found the real mechanism: a descriptor-driven engine

The firmware does not write configuration with direct instructions — it is
**table-driven**:

```
FABF36: MOVW RW1, 0x09E4        ; RW1 = address of pointer variable
FABF39: MOVL A, 0x00F8379A      ; 32-bit descriptor address in flash
FABF3E: MOVL @DTB:RW1, A        ; RAM[0x09E4] = 0xF8379A
...
FABF4D: MOVL A, @DTB:RW1        ; load pointer back
FABF4F: MOVL RL2, A
FABF51: MOV  A, @RL2+0x0A       ; descriptor field +0x0A, mask 0x0F
FABF62: MOVW A, @RL2+0x04       ; field +0x04
FABF67: MOV  A, @A              ; indirect dereference
```

And **tables of direct-page RAM addresses** were found at `0xF81D44` and
`0xF82596`: an ascending sequence
`0x016C, 0x016D, —, 0x016F, 0x0170, `**`0x0171`**`, 0x0172 ... 0x0178`.
So `0x0171` is an entry in a "where to store the value" table, and it is written
by a generic descriptor loop rather than a named instruction. This explains why
no operand-address search found anything.

### Correction: the low bank is not a RAM image

`main()` executes `MOVW RW0,[0x9F68]` and writes through the loaded pointer. At
address `0x009F68` in the image sits `FEFE` (filler). That means the pointer
table is populated at runtime, and the `.0pa` low bank is **neither code nor a
RAM image**, but filler/service area. One more confirmation that disassembling
the low bank as code is pointless.

### What remains open

The specific loop writing `0x0171` and `0x09FB`. It lives inside this engine;
to finish reading it, we need to decode the descriptor format at `0xF8379A`
(fields +0x04 and +0x0A are already visible) and the address tables at
`0xF81D44`/`0xF82596`.

This does not affect the box conclusions: the origin of `0x09FB` is already
proven independently — by the match of every used bit field with the coding
parameters of `Ausstattung_1` byte 1.

## ★ Descriptor format at 0xF8379A decoded (2026-08-04)

The format was determined not by guessing from bytes, but from **the code itself** — function
`0xFABF32`, which iterates over the table:

```
ptr = 0xF8379A                     ; stored in RAM[0x09E4]
sum = 0x55 ; xor = 0x55
for i = 0..35:                     ; CMP A,0x24 -> 36 entries
    if (byte[ptr+0x0A] & 0x0F) == 1:
        for k = 1 .. word[ptr+0x02]-1:      ; k starts at 1, not 0!
            sum += byte[ word[ptr+0x04] + k ]
            xor ^= byte[ word[ptr+0x04] + k ]
    ptr += 12                       ; MOVN A,#12 ; ADDL A,ptr
```

This is the **coding block checksum verification routine**. The fact that `k`
starts at 1 rather than 0 directly confirms what was found earlier: byte 0
of each block is the checksum itself, so it is not included in its own calculation.

### Entry structure (12 bytes, 36 entries starting at 0xF8379A)

| Offset | Size | Meaning |
|---|---|---|
| +0x00 | u16 | offset (appears to be an EEPROM address) |
| +0x02 | u16 | **block length in bytes** |
| +0x04 | u16 | **block address in RAM** (DTB bank = 0) |
| +0x06 | u32 | source: when `type & 0x10 == 0`, pointer to default values in flash; when `!= 0`, pointer to handler code |
| +0x0A | u8 | type; low nibble == 1 → included in checksum |
| +0x0B | u8 | undetermined |

### "Coding block → RAM address" map

Entries 1–9 matched the trace blocks **in order and in length**:

| # | Length | RAM Address | Block |
|---|---|---|---|
| 1 | 18 | `0x13AA` | Steuerung_Anzeige_1 |
| 2 | 64 | `0x464E` | Check-Control |
| 3 | 9 | `0x0ED1` | WEG |
| **4** | **2** | **`0x09FA`** | **Ausstattung_1** |
| 5 | 12 | `0x0C34` | CHECKCONTROL_ALIVE |
| 6 | 19 | `0x11D7` | Tank_Prozess |
| 7 | 30 | `0x121D` | Tank_Input |
| 8 | 6 | `0x0EB2` | ACC |
| 9 | 20 | `0x2A1B` | Aussentemperatur |
| 30 | 32 | `0x0439` | CBS_01 |
| 33 | 11 | `0x0A94` | Ausstattung_PL2 |

### ✅ Third independent confirmation of [0x09FB]

Entry 4: length **2**, RAM address **`0x09FA`**. According to SPDATEN, block `Ausstattung_1`
is exactly 2 bytes long, and `GETRIEBE_ART` resides in its byte 1 →
**`0x09FA + 1 = 0x09FB`**.

Its origin is now confirmed in three independent ways:
1. all used bitfields match SPDATEN parameters;
2. the default value in flash (`0xF83955` = `00 08`: `MOTORSPORT`
   installed, `GETRIEBE_ART` = 0 = `handschalter` — a plausible factory
   default);
3. an explicit entry in the descriptor table.

### ✅ And third confirmation that DIR[0x71] is NOT coding

None of the 36 descriptors covers address `0x0171`. This agrees with the fact
that `KMBI_PL2.C08` has no parameter with range 0..5, and that there are no direct
writes to it anywhere in the image. `0x0171` is a runtime-computed
variable for selecting the display variant.

### Side benefit for the voltmeter / coolant temperature goal

The table provides a complete "coding → RAM" map for 36 regions. This is exactly
what will be needed to understand where the firmware stores values and which
regions can be reused.

Note: `0xFABF32` only verifies checksums. The procedure for **applying**
coding (loading from EEPROM into RAM) uses the same table, but
is located elsewhere; its specific loop has still not been found.


## ★★ Coding application procedure FOUND (2026-08-04)

The entire coding subsystem operating on descriptor table `0xF8379A`
has been found:

| Address | Role |
|---|---|
| `0xFABDF1` | apply **all 36 blocks** — outer loop `i < 0x24` |
| **`0xFABE0C`** | **apply ONE block: copy into RAM** |
| `0xFABE8E` | read block from EEPROM (fields `+0x00` offset, `+0x02` length, `+0x04` RAM address) -> `CALLP [0xFBD1A4]` |
| `0xFABF00` | verification: compares sums against `[0x09F6]`/`[0x09F5]`, result in `[0x09F8]` |
| `0xFABF32` | checksum calculation across blocks |
| `0xFBD1A4` | low-level non-volatile memory access layer |

### 0xFABE0C — actual application routine

```
desc = 0xF8379A + index*12           ; FABE1F CALLP multiply, FABE23 + base
RAM[0x09E4] = desc                   ; FABE28
if (type >> 4) == 1:                 ; FABE2F ASRW A,#4
    src = CALLP [desc+0x06]          ; FABE43 — call handler
else:
    src = pointer from desc+0x06     ; FABE4E — static defaults in flash
i = (type & 0x0F) ? 1 : 0            ; FABE5D — skip checksum byte
while i < word[desc+0x02]:           ; FABE83/88
    RAM[ word[desc+0x04] + i ] = src[i]   ; FABE6A..FABE7A
    i++
```

The key write instruction is `FABE7A: MOV @RW4+0x00,A`, where `RW4` is computed as
"block address from descriptor + i". That is why no search by
operand address ever found anything: the destination address is never hardcoded in an
instruction.

### Closing the loop on 0x09FB

For block `Ausstattung_1` (entry 4: length 2, RAM address `0x09FA`, type 0x01):
- `type & 0x0F` = 1, so `i` starts at **1** (byte 0 is the checksum)
- the loop runs while `2 > i`, meaning **exactly one iteration** executes
- it writes `RAM[0x09FA + 1]` = **`RAM[0x09FB]`**

This is the very byte containing `GETRIEBE_ART` (bits 6–7) and `MOTORSPORT` (bit 3).
The chain from EEPROM to the cell used by the firmware is completely traced.

### Default values in flash

The `+0x06` pointer in entry 4 is `0xF83955`, containing `00 08`. That is,
the factory default is: `MOTORSPORT` installed, `GETRIEBE_ART` = 0
(`handschalter`). Actually coded is `0x4C` = `automatik` + `MOTORSPORT`.

### Type split confirmed

- type `0x01` (high nibble 0) -> `+0x06` points to **data** in
  flash `0xF8xxxx` (default values);
- type `0x11` (high nibble 1) -> `+0x06` points to **code**
  (`0xFAxxxx`/`0xFBxxxx`/`0xFCxxxx`, starting with `CALLP`), which
  computes the contents. This makes sense for `CBS_01` and `CHECKCONTROL_ALIVE` —
  those hold counters, not constants.

### What this gives us for the project's side goal

A complete "coding -> RAM" map plus the discovered loading routine: we can see
which RAM regions are occupied by coding, where values come from, and where the
handlers live. This is the foundation for understanding where to hook in when adding
voltage and coolant temperature readings.


## ★ DIR[0x71] = state counter, not configuration (2026-08-04)

The answer is found: `0x0171` is never **assigned** — it is only
**incremented and decremented**. That is why all searches for a value write
were doomed.

Code (`0xFC8A82`, reachable only via dispatch tables, which is why it was not
found via prologues):

```
FC8A82: MOVW RW0, 0x0171          ; RW0 = variable address
FC8A85: MOV  A, @DTB:RW0          ; RW2 = old value
FC8A88: if [0x2AB6] != 0 -> exit
FC8A8F: loop:
          if [0x0171] >= target -> FC8AAD
FC8A95:   idx = [0x0171]
FC8A9C:   ADDL A, 0xF840EE ; MOVW A,@RL2 ; CALL RW4   ; "step up" handler
FC8AA9:   INC @DTB:RW0                                 ; <<<< increment
          BRA FC8AC3
FC8AAD:   DEC @DTB:RW0                                 ; <<<< decrement
FC8AB6:   ADDL A, 0xF840E4 ; MOVW A,@RL2 ; CALL RW4   ; "step down" handler
FC8AC3: target = CALL 0xFC882C
FC8AC7: if [0x0171] != target -> loop
FC8ACD: if [0x0171] != RW2:
FC8AD4:    MOV DIR[0x70], RW2      ; save previous state in 0x0170
```

**This is a state transition state machine.** The variable steps incrementally toward the
target value (supplied by `0xFC882C`), and on each step a
handler from a table is called: `0xF840EE` when incrementing, `0xF840E4` when
decrementing. The adjacent `DIR[0x70]` holds the previous state.

This explains everything at once:
- why there is not a single value write — only `INC`/`DEC`;
- why tables with exactly 6 entries are indexed — 6 states, each with its
  own entry/exit handlers (7 such tables already found:
  `0xF8406C`, `0xF84078`, `0xF84084`, `0xF840CC`, `0xF840D8`, `0xF840E4`,
  `0xF840EE`);
- why it is absent from the 36 coding descriptors — it is runtime state.

### ⚠️ Correction to previous interpretation

I assumed that `DIR[0x71]` "looks like the number of gears" and that the condition
`DIR[0x71] < 4` in the frame getter was related to the gearbox gear count.
**That is incorrect.** The variable is the index of the current cluster state/screen.
The condition in the getter means "show the frame only starting from state 4",
i.e., it is tied to the display mode, not the transmission.

The match with the owner's observation (6-speed gearbox -> frame is present)
still holds, but has a different explanation: in operating mode the cluster is in
state >= 4, not "because 6 gears >= 4".

### What remains unresolved

What exactly `0xFC882C` returns as the target state (it calls
`CALLP [0xFC8DDC]` and substitutes 6 by default). The meaning of the six states is not
yet decoded — that requires analyzing the handlers from the seven tables.


## ★ Handlers of the seven tables decoded: DIR[0x71] is the initialization level (2026-08-04)

### The structure turned out to be a 10x6 transition matrix

Not seven separate tables, but a regular grid: bases step by `-0x10`
(`0xF8406C`, `0xF84078`, `0xF84084`, `0xF84090` ... `0xF840CC`), each with
6 entries. The entries lead to a series of short stubs in bank `0xFC`, rows spaced
by `0x10`, with intra-row offsets `+0, +1, +4, +7, +10, +13`:

```
FC894D: RET                      ; first entry of each row — empty transition
FC894E: JMP 0xFC7E8A
FC8951: JMP 0xFC7E9F
FC8954: JMP 0xFC7FAA
FC8957: JMP 0xFC80B5
FC895A: JMP 0xFC81C0
FC895D: RET                      ; next row
...
```

The `DIR[0x71]` state machine uses two of them: **`0xF840E4` — step down**,
**`0xF840EE` — step up**.

| | Handlers |
|---|---|
| up | `FC885B`, `FC887A`, `FC88D2`, `FC88D5`, `FC88D8` |
| down | `FC88DB`, `FC88F2`, `FC890B`, `FC890E`, `FC8911` |

### Symmetry of the handlers reveals the meaning

```
up[0]   FC885B:  MOVN A,#4 ; CALLP [0xFEC4AB]     ; ENABLE peripherals (mask 4)
down[0] FC88DB:  MOVN A,#4 ; CALLP [0xFEC638]     ; DISABLE peripherals (mask 4)
```

`0xFEC638` is the function analyzed back at the beginning of the investigation: using mask
bits it shuts down peripheral registers (`CLRB IO[0x2D]:4`, `IO[0x5E]:2`,
`IO[0x50]:3`, `IO[0x52]:3`, `MOVW IO[0x7E],0` ...). Therefore `0xFEC4AB` is
its counterpart that enables the same peripherals.

The remaining handlers have the same character: `down[4]` ends with
`CLRB IO[0xA0]:4` (clearing a hardware output), `up[1]` sequentially
initializes subsystems with timings `0x14`, `0x07`, `0x0A` in
`[0x25E6]`/`[0x25E4]` and calls `CALLP [0xFECD8D]` with indices 5, 6, ...

**Conclusion: `DIR[0x71]` is the cluster power-up/initialization level (0..5).**
Stepping up brings subsystems online in stages; stepping down shuts them down in stages.
`DIR[0x70]` stores the previous level.

### What this means for the frame

The condition in the getter `DIR[0x71] < 4 -> return 0` means:
**do not draw the frame until the cluster has reached initialization level 4.**
It is a guard against drawing on an uninitialized/unwarmed cluster, not
anything related to the transmission.

### Correction to earlier conclusion

In the section on the 62 unique functions I analyzed `0xFEC638` and noted that
it is "a peripheral shutdown routine unrelated to the display".
**It IS related**: it is the shutdown step of the very display power sequencer
that gates drawing the frame. The link was not visible back then because
the function is reachable only through the transition matrix.


## ★ What each DIR[0x71] level does (2026-08-04)

The handler is indexed by the **current** state: `up[i]` runs on the
`i -> i+1` transition, `down[i]` runs on the `i+1 -> i` transition (the value
is decremented before reading the index).

| Transition | Handler | What it does |
|---|---|---|
| **0 -> 1** | `FC885B` | clears `DIR[0x78/79/7A]`, `CALL 0xFC7571`, **enables peripherals** `CALLP [0xFEC4AB]` with mask 4 |
| **1 -> 2** | `FC887A` | timings `[0x25E6]`/`[0x25E4]` = 0x14, 0x07, 0x0A; sequence of `CALLP [0xFECD8D]` with indices 5, 6 — staged bring-up of subsystems with checks |
| **2 -> 3** | `FC77F2` | largest step: 131 instructions, works with `IO[0x31]`, calls ~8 modules |
| **3 -> 4** | `FC7964` | 63 instructions; **the only one that touches the gear indicator module** (`0xFAFDC6`) |
| **4 -> 5** | `FC7A4E` | **`RET` — does nothing** |
| 1 -> 0 | `FC88DB` | **disables peripherals** `CALLP [0xFEC638]` with mask 4 (counterpart to 0xFEC4AB) |
| 2 -> 1 | `FC7AD6` | 75 instructions; touches the indicator module (`0xFAFDC4`) |
| 3 -> 2 | `FC7BD2` | 92 instructions, `IO[0x31]` |
| 4 -> 3 | `FC7CD9` | 45 instructions |
| 5 -> 4 | `FC8911` | `CLRB IO[0xA0]:4` (`0xFC7D8B` itself is `RET`) |

### Why the frame requires level >= 4

`0xFAFDC6` is the gear indicator module reset, called **only** on the
3 -> 4 transition:

```
FAFDC6: A = [0x09FB] >> 6         ; GETRIEBE_ART
FAFDCF: BZ -> exit                ; if == ssg (2), do nothing
FAFDD1: MOV  [0x0D04], 0x20       ; character = space
FAFDD6: MOV  [0x0D05], 0x20       ; character = space
FAFDDB: MOVW [0x0CF6], 0          ; CLEAR FRAME ATTRIBUTE
FAFDEA: MOV  [0x0CFC], 0
FAFDEE: RETP
```

So the indicator module is placed into its initial state specifically upon entering
level 4. Below level 4 it is not initialized, so the getter
returns 0 — there is nothing to draw. The `DIR[0x71] < 4` condition in the getter and this
reset are two sides of the same coin: **the gear indicator lives starting
at level 4**.

Also noteworthy: the reset is **skipped when `GETRIEBE_ART == ssg`**. The same
"gearbox type == sequential" check as in the frame getter: with `ssg` the
module behaves differently and is not blanked to spaces.

### Level 5 is practically empty

`up[4]` = `RET`. Nothing is turned on. Only on the way back
(`down[4]`) is `IO[0xA0]:4` cleared. It appears 5 is the "operating" level,
differing from 4 by a single hardware signal.

### Caveat

Levels 2 -> 3 and 3 -> 4 call 8+ modules each; I characterized them
structurally (size, peripherals touched, whether the indicator module is called),
but did not name every subsystem individually — that would require
analyzing each called module separately. This no longer affects the frame question.


## ★ Modules of the 2->3 and 3->4 transitions (2026-08-04)

### Architecture: each module has its own entry point per level

The 2->3 transition calls **38** functions; the 3->4 transition calls **28**. Their addresses come in
pairs: `0xFC9129`/`0xFC9135`, `0xFCA1CE`/`0xFCA1FC`, `0xFD2ED6`/`0xFD2F6F`,
and so on. **19 modules are paired** (adjacent addresses = one module),
19 appear only in 2->3, and 9 only in 3->4.

So the cluster is built as a set of subsystems, each with a
**separate entry point for each initialization level**, and the
`DIR[0x71]` state machine walks through all of them on each step.

### Paired modules (entry for level 3 / for level 4)

| Level 3 | Level 4 | Instr. | Characteristic addresses | What it is |
|---|---|---|---|---|
| `F9CEC9` | `F9CEC3` | 4/1 | `0x2A2A` | **Outside temperature** (inside `Aussentemperatur` block `0x2A1B..0x2A2E`) |
| `FCEDC0` | `FCEE3C` | 30/6 | `0x0ED2`, `0x0ED4` | **Odometer/distance (WEG)** (inside block `0x0ED1..0x0ED9`) |
| `FB6DAA` | `FB6DE7` | 34/**151** | `0x09FB`, `0x2632` | **Indicator group**: reads `GETRIEBE_ART` and update flag `0x2632`, same as in the `0x1D2` unpacker |
| `FD2ED6` | `FD2F6F` | 27/13 | `0x13A5..0x13A8` | near block `Steuerung_Anzeige_1` (`0x13AA`) |
| `FC55B8` | `FC55BB` | 25/11 | `0x1060`, `0x117E` | unidentified |
| `FCA875` | `FCA89F` | 9/9 | `0x126C`, `0x2FD1` | unidentified |
| `FDAB41` | `FDAB71` | 5/17 | `0x15E6`, `0x2AE8` | unidentified |
| `FD5CD/D2` | `F9D5E0/695` | | `0x032B..0x033A` | direct page, unidentified |
| `FA00A6` | `FA0095` | 14/3 | `0x036A`, `0x037F` | unidentified |
| `FAB644` | `FAB666` | 8/7 | `0x09BA`, `0x262C` | unidentified |
| `FC8DA3` | `FC8DA3` | 27/27 | `0x1172`, `0x25FA` | shared by both levels |
| others | | | | no distinguishing features |

### Modules only in 2->3

Most informative:
- `FC7686` (108 instr.) — **display control**: block
  `Steuerung_Anzeige_1` + `IO[0x32]`
- `FC7571` (99 instr.) — block `Ausstattung_1` + `IO[0x31]`
- `FEC638` (196 instr.) — **peripheral shutdown** (`IO[0x29]`, `0x2D`, `0x30`,
  `0x35`, `0x50`)

### Modules only in 3->4 — here is the key to the frame

- **`FAFDC6`** — gear indicator module reset (characters to spaces,
  frame attribute `[0x0CF6]` to zero). **Called only on this transition**
  — which is why the frame requires level >= 4.
- `FB6DE7` — 151 instructions, the largest module of the transition, works with
  `0x09FB` (`GETRIEBE_ART`)
- `FC8D9F` — `CLRB IO[0xA8]:2`

### Caveat on scope of analysis

The only modules reliably identified from the coding-descriptor RAM map are those
that access **inside** known blocks: outside temperature, distance/odometer,
indicator group, and display control. The others operate on their own
working variables, often located adjacent to a block but outside it —
they cannot be named from addresses alone. The table lists their entry points
and characteristic addresses so work can continue later.


## ★ Module FB6DE7 decoded (2026-08-04)

The largest module of the 3->4 transition (151 instructions). Turned out to be
the **state initializer for level-4 display elements**.

### Part 1: clearing the state table

17 repeated calls to `CALLP [0xFCF61B]` with arguments (address, 0, 3).
`0xFCF61B` itself was checked — it contains `FILSI`, so it is a **memory fill**
(`memset`). It clears 17 regions of 3 bytes each:

```
0BC0 0BC3 0BC6 0BC9 0BCC 0BCF | 0BD8 | 0BDE | 0BE7 | 0BED 0BF0 0BF3 |
0BF9 0BFC 0BFF 0C02 | 0C08
```

The step is mostly 3 bytes, but 6 and 9 in places — some entries are skipped, meaning
the table is sparse: not all elements are zeroed, only selected ones.

### Part 2: enabling two elements with a gearbox-type check

```
FB6ED5: A = [0x09FB] >> 6      ; GETRIEBE_ART
FB6EDE: BZ -> skip             ; if == ssg, block below does NOT execute
FB6EE0: SETB [0x0BB8]:6        ; enable element A
FB6EE4: CLRB [0x0BB8]:4        ; clear its "done" flag
FB6EE8: MOV  [0x0BA8], 0       ; clear counter A
FB6EEC: SETB [0x0BB8]:7        ; enable element B — ALWAYS
FB6EF0: CLRB [0x0BB8]:5
FB6EF4: MOV  [0x0BA9], 0       ; clear counter B
```

### What these elements are: one-shot timers

The consumer is `0xFB6F38`:

```
if not "done" and enabled:
    [0x0BA8] += 1 ; if > 0x20 (32)  -> mark done, disable
    [0x0BA9] += 1 ; if > 0x3C (60)  -> mark done, disable
```

So `[0x0BB8]` is a bitmask: bits 6/7 = "element active", bits 4/5 =
"finished". `[0x0BA8]`/`[0x0BA9]` are counters with thresholds of **32** and **60**
ticks. Both self-disable upon reaching their threshold — classic display
timeouts.

### Mirror point for ssg

At `0xFB6D4D` there is the same check, but **with the inverted condition**:

```
FB6D4D: A = [0x09FB] >> 6
FB6D56: BNZ -> skip              ; if != ssg, do NOT execute
FB6D58: SETB [0x0BB8]:6 ; CLRB [0x0BB8]:4 ; MOV [0x0BA8],0
```

So timer A is started **in both cases, but from different places**: for a
regular gearbox on the transition into level 4, and for `ssg` from a different point.
Timer B (60 ticks) always starts at level 4.

This is now the **third** place in the firmware that singles out
`GETRIEBE_ART == ssg` (the first two: frame attribute getter `0xFAFEB3` and
indicator module reset `0xFAFDC6`).

### Caveat

The purpose of the timeouts themselves (what exactly is displayed for 32 and 60 ticks) has not
been determined — that requires tracing what reads the "done" flags
(bits 4/5 of mask `0x0BB8`). The structure itself is completely clear.


## ★ Readers of bits 4/5 of mask 0x0BB8 (2026-08-04)

There are 19 total references to `0x0BB8`. Set/clear operations are inside the already-analyzed
`0xFB6DE7` and `0xFB6F38`; there are **two external readers**.

### Bit 4 (timer A, 32 ticks) -> ssg ONLY

`0xFB7986`, and the decisive part is the conditions before it:

```
FB7970: A = [0x09FB] >> 6      ; GETRIEBE_ART
FB7979: BZ  -> continue        ; ONLY if == ssg (2)
FB797B: JMP -> exit            ; otherwise skip the entire block
FB797E: BBS [0x0C31]:0 -> continue
FB7986: BBS [0x0BB8]:4 -> continue      ; only if timer A has expired
FB798E: ... actual work
```

So timer A (32 ticks) is a **delay before enabling the display branch
specific to the sequential gearbox**. Regular gearboxes never enter here
at all.

This is the **fourth** place where the firmware singles out
`GETRIEBE_ART == ssg`. Full list:
1. frame attribute getter `0xFAFEB3`;
2. indicator module reset `0xFAFDC6`;
3. timer A launch in `0xFB6DE7` / mirror point `0xFB6D4D`;
4. this branch at `0xFB7970`.

### Bit 5 (timer B, 60 ticks) -> showing element 0x1E

`0xFB7642`:

```
FB763B: A = [0x410E] & 0x0C ; BZ -> skip         ; CAN buffer byte
FB7642: BBC [0x0BB8]:5      -> skip              ; timer B has not expired
FB7647: BBC [0x0C39]:4      -> skip
FB764C: PUSHW 0x20 ; PUSHW 1 ; PUSHW 0x1E
FB7654: CALL 0xFB65C7                            ; show element 0x1E
```

`0xFB65C7` is the function that shows an element by ID (nearby, at
`0xFB7630`, is the same call with ID `0x1F`). `0x410E` lies in the
CAN receive buffer region (recall that `0x1D2` is unpacked from `0x4140`).

Meaning: element `0x1E` is allowed to be displayed only after 60 ticks have passed
since reaching level 4, and only when bus confirmation has arrived
and flag `[0x0C39]:4` is set. A classic
guard against displaying on an uninitialized/unwarmed system.

### Timer summary

| Timer | Threshold | What it gates |
|---|---|---|
| A (`0x0BA8`, bit 4) | 32 ticks | display branch **only for ssg** |
| B (`0x0BA9`, bit 5) | 60 ticks | showing element `0x1E` (plus CAN and flag conditions) |


## ★ 0xFB65C7 — showing an element by ID (2026-08-04)

### Signature and logic

`show_element(id, flag, cond)` — three words on the stack; the last `PUSHW`
before `CALL` is the first argument (element ID).

```
FB65CB: id = @RW3+0x04
FB65CF: if id == 8 -> exit
FB65D6: MOVN A,#3 ; MULUW A,RW1        ; id * 3
FB65DA: MOVEA RW4, @RW0+0x0BBA         ; &table[id]     <<< base 0x0BBA, stride 3
FB65DE: MOV A, @RW4+0x02               ; entry field +2
FB65E1: extract bit 4; if != 1 -> exit          ; element not registered
FB65F0: cond = @RW3+0x08
FB65F3: ADDW A, 0x2888 ; MOV A,@A ; & 1         ; bit from table 0x2888
FB65FC: if 0 -> exit                            ; condition not met
FB660B: special cases for id 5, 0x16, 0x20
...     CALL 0xFB628B
```

**Element table: `0x0BBA`, 3 bytes per element, indexed by ID.**
Matches module `0xFB6DE7`: it cleared `0x0BC0`, `0x0BC3`, `0x0BC6`... and
`0x0BBA + 3*2 = 0x0BC0`, meaning it zeroed elements numbered 2, 3, 4 and onward.
Bit 4 of entry byte `+0x02` = "element registered"; without it, the element is not
shown.

The second filter is a **bit condition table at `0x2888`**, indexed by
the third argument.

### Call catalog

| Call | Element | Flag | cond | Display condition |
|---|---|---|---|---|
| `FB7654` | `0x1E` (30) | 1 | `0x20` | `BBC [0x0C39]:4` + timer B |
| `FB76A9` | `0x0D` (13) | 0 | `0x1D` | `BBC [0x0C31]:4` |
| `FB76C0` | `0x19` (25) | 1 | `0x3B` | `BBC [0x0C39]:1` |
| `FB76D7` | `0x0A` (10) | 0 | `0x27` | — |
| `FB76E8` | `0x18` (24) | 1 | `0x0F` | `BBS [0x0BE6]:2` |
| `FB76F9` | `0x08` (8) | 0 | `0x2E` | `BBC [0x0C31]:4` |
| `FB771D` | `0x15` (21) | 1 | `0x11` | `BBC [0x13AF]:5` |
| `FB7734` | `0x17` (23) | 1 | `0x10` | `BBC [0x13AF]:5` |
| `FB774B` | `0x12` (18) | 1 | `0x13` | `BBS [0x0BE6]:2` |
| `FB7762` | `0x1A` (26) | 1 | `0x15` | `BBS [0x0BE6]:2` |
| `FB7774` | `0x23` (35) | 1 | `0x19` | `BBC [0x0C3C]:0` |

Element IDs actually used: `0x08, 0x0A, 0x0D, 0x12, 0x15,
0x17, 0x18, 0x19, 0x1A, 0x1E, 0x23`. They overlap with the list cleared in
`0xFB6DE7` (10, 18, 21, 23, 24, 26) — the same table.

### ⚠️ Correction to my wording

I wrote "elements 0x1E/0x1F/0x20". **That was imprecise**: `0x1E` is
indeed an element ID, while `0x20` in the same call is the third argument
(condition index), not an element. `0x1F` is an element ID in the call at
`0xFB7633`, which did not fall into my set of reachable addresses.

### What is NOT established

What each ID displays visually. For that we need to analyze `0xFB628B`
and how an element's contents are formed. The mechanism itself is completely clear.

### Value for the project's side goal

This is the sought-after "show an arbitrary element by ID" mechanism:
element registry `0x0BBA` (3 bytes per element, bit 4 of field +2 = enabled),
condition table `0x2888`, single entry point `0xFB65C7(id, flag, cond)`.
This is the place to look when trying to display on-board voltage and
coolant temperature in a stock slot.


## ★ How element content is generated: message queue (2026-08-04)

### 0xFB628B — content dispatcher

391 instructions; calls **35** renderer functions from the
`0xFAE924 ... 0xFAF2D8` family (the same module where the gear indicator lives).
A large chain of checks on the element number and state flags
(`[0x0BB1]`, `[0x0C78]`, `[0x0C79]`, `[0x410E]`), where each branch calls
its own renderer.

### 0xFAF5A5 — descriptor packing

Takes 4 arguments and **packs them into bitfields** of a struct on the stack:

```
FAF5A9: if arg1 == 0 -> exit
FAF5AD: local[-5] = (local[-5] & 0xCF) | 0x10
FAF5CF: local[-5] = (local[-5] & 0xF0) | (arg2 & 0x0F)
FAF5DF: local[-4] = (local[-4] & 0xFC) | (arg3 & 0x03)
FAF5EF: arg4 << 14 ...
        -> CALLP [0xF9EDEE]
```

That is, `0xFAF5A5(content_id, style4, mode2, flag)` assembles a compact
descriptor and passes it downstream.

### 0xF9EDEE — enqueueing into the ring buffer

```
F9EDF2: AND CCR,0xBF          ; critical section
F9EDF4: RW0 = [0x06CF]        ; head
F9EDF8: RW1 = head + 1
F9EDFB: RW4 = 0x2A (42)       ; ring size
F9EE02: DIVW A,RW1            ; (head+1) mod 42
F9EE04: A = [0x06D0]          ; tail
F9EE09: BZ -> exit            ; ring full — message is dropped
F9EE19: [0x06CF] = new head
F9EE1C: OR CCR,0x40           ; end of critical section
F9EE1E: head << 3             ; entry offset = index * 8
```

**Ring buffer of 42 entries × 8 bytes**, head `0x06CF`, tail `0x06D0`.
Consumer is around `0xF9EAB0` (reads and advances tail); queue reset is
`0xF9EEE0`/`0xF9EEE3` (zeros both indices).

### Complete content-generation chain

```
show_element(id, flag, cond)                     0xFB65C7
  registry 0x0BBA[id], bit 4 of field +2 = registered
  condition table 0x2888[cond], bit 0
    -> dispatcher                                0xFB628B
       -> one of ~35 renderers                   0xFAE9xx..0xFAF2xx
          -> descriptor packing                  0xFAF5A5(id, style, mode, flag)
             -> enqueue                          0xF9EDEE
                ring 42 x 8 bytes, head 0x06CF / tail 0x06D0
                   -> consumer ~0xF9EAB0 -> actual output
```

### Value for the secondary goal

The architecture turned out to be a **message queue**, not a direct write to
video memory. This is fundamental: to display your own value, you do not need
to touch the raster — it is enough to place a descriptor into the ring. Entry points:
`0xFAF5A5` (packing) and `0xF9EDEE` (enqueueing). Limitation: the ring holds
42 entries, and on overflow a message is silently dropped.

### What has NOT been established

The meaning of specific `content_id` values (for example `0xCF` from the call at `0xFB62D0`) and
the format of the 8-byte queue entry. That requires analyzing the consumer
around `0xF9EAB0`.


## ★ 8-byte queue entry format and consumer (2026-08-04)

### Ring buffer

| What | Address |
|---|---|
| buffer base | **`0x057C`** (`ADDW A, 0x057C` at `0xF9EE22`) |
| size | 42 entries x 8 bytes = 336 bytes (`0x057C..0x06CB`) |
| head (producer) | `0x06CF` |
| tail (consumer) | `0x06D0` |

The producer copies the entire entry: `RW0=8 ; MOVSI` from a struct
assembled by the caller. So the **entry format = the struct built by
`0xFAF5A5`**.

### Entry format (8 bytes)

| Offset | Size | Contents |
|---|---|---|
| +0 | 2 | **`content_id`** (16-bit, arg1) |
| +2 | 1 | 0 |
| +3 | 1 | bits 7-6 = arg4, bits 5-4 = `01`, bits 3-0 = arg2 (style) |
| +4 | 1 | bits 1-0 = arg3 (mode) |
| +5..+7 | 3 | 0 |

How byte +3 is assembled (`0xFAF5A5`):
```
FAF5AD: (x & 0xCF) | 0x10          ; bits 5-4 := 01
FAF5CF: (x & 0xF0) | (arg2 & 0x0F) ; bits 3-0 := arg2
FAF5EF: arg4 << 14, SWAP, ZEXT     ; (arg4 & 3) << 6
FAF5FC: (x & 0x3F) | ...           ; bits 7-6 := arg4
```

Byte +4: `FAF5DF: (x & 0xFC) | (arg3 & 0x03)`.
Bytes +2, +5..+7 are zeroed (`FAF5B8`, `FAF5C1`).

### Consumer

Reads the entry at pointer `RW1` and dispatches it to the renderers:

```
F9EA9D: MOVW A, @DTB:RW1       ; +0 = content_id
F9EA95: MOV  A, @RW1+0x04 ; &3 ; +4 = mode (2 bits)
F9EAA0: CALLP [0xFD7530]       ; renderer, variant 1
   or
F9EAAB: CALLP [0xFD75B0]       ; renderer, variant 2
F9EAB0: [0x06D0] = ([0x06D0]+1) mod 42   ; advance tail
```

The final renderers are **`0xFD7530`** and **`0xFD75B0`**.

### Summary: complete path from "show element" to pixels

```
show_element(id, flag, cond)               0xFB65C7
  registry 0x0BBA[id] (bit 4 of field +2), conditions 0x2888[cond]
    -> dispatcher                          0xFB628B  (35 renderers)
       -> descriptor packing               0xFAF5A5(content_id, style, mode, flag)
          -> enqueue into ring             0xF9EDEE
             buffer 0x057C, 42 x 8 bytes, head 0x06CF / tail 0x06D0
                -> consumer                ~0xF9EAB0
                   -> renderers            0xFD7530 / 0xFD75B0
```

### What has NOT been established

The meaning of specific `content_id` values (what exactly, say, `0xCF` draws)
and how the renderers `0xFD7530`/`0xFD75B0` turn it into an image —
that is the next level, a separate task.


## Reviewed 11 drive2.ru articles "Coding with Meaning" (2026-08-04)

A sequential series (parts 1-11) on BMW E60/E63/E89 coding.
Most of it is general theory (FA/VO structure, identifiers, SSD files
for virtual simulation), with almost nothing directly about the E90/E9x KOMBI
or the frame. However, three parts provide concrete techniques applicable to the project.

### Part 6 (l/9267919) — DIRECT PRECEDENT for the project's secondary goal

The author repurposes the **fuel consumption gauge (KVA) to show oil
temperature** by editing NETTODAT — which is exactly the technique needed for
a voltmeter and coolant temperature.

- Block at address `0x3105`, 18 (0x18) bytes: byte 0 — checksum,
  byte 1 — initial needle position, byte 2 — damping factor,
  bytes 3-12 — five 16-bit input-range points, bytes 13-22 — stepper-motor
  control points, byte 23 — configuration bits.
- **Bit 0 of byte 23 — needle-function selector**: `0` = economizer
  (fuel consumption), `1` = oil temperature. Changing byte `0x6E` → `0x6F`
  switches the entire function of the needle.
- Range points in little-endian, with offset: `76 00 94 00 A8 00 BC 00 DA 00`
  → 118/148/168/188/218, minus offset 48 → 70-170°C.
- Tooling: Tool32 + `codierdaten_lesen` + `KOMB60.PRG` (E60/E63; for E89
  we use `KOMB87.PRG`, the same class of tools).

**Conclusion: BMW has a built-in mechanism for "same needle/indicator,
different physical quantity," controlled by a single configuration bit.**
Direct analogy for the project: you do not necessarily have to draw a new element
from scratch — you can check whether an existing needle/numeric field already
has a built-in function selector.

### Part 7 (l/9423788) — block map of the 0x31xx address family

```
0x3100  speedometer
0x3101  cruise-control slider
0x3102  fuel gauge
0x3103  tachometer
0x3105  KVA / oil temperature (see part 6)
```

**Matches the address family in our own traces** —
`00300000`, `00300100`, etc. in the `Steuerung_Anzeige_1`/`Check-Control` block
belong to a different SGBD (KOMBI PL2, not KOMB60), but the general addressing
principle of "needle/element = block at a fixed offset" is confirmed on another
cluster family.

### Part 11 (l/487094372416880761) — KEY TECHNIQUE: uncovering hidden parameters

The author finds an **undocumented but actually used byte**
(`00380017h`, value `9Dh`) in a section marked `UNBELEGT`
("unassigned"), and **adds a custom parameter name for it**
(`AC_EC_SPANNUNG`) to the FSW/PSW dictionaries plus an entry in the `.Cxx` index — after
which NCS Expert starts displaying it and lets you modify it like a regular
coding parameter.

Criterion for distinguishing "truly unused" from "hidden but live":
**"truly unused areas generally contain values like FFh"**.
A non-zero / non-FF byte in an `UNBELEGT` area is a candidate for a
hidden parameter.

**Direct applicability to the project:**
1. The undocumented field we found — `0x1D2` byte 1 bits 0-1
   (read only by DKG clusters) — can be **formally registered**
   using the same technique: give it a name in SWTFSW/SWTPSW and add an entry in
   `KMBI_PL2.C08`, after which it becomes visible and editable in
   NCS Expert like a regular parameter, not just as a byte in NETTODAT.
2. The same technique works for finding **other** hidden parameters in
   KOMBI PL2 blocks — look for non-`FF` bytes in `UNBELEGT`/reserved areas
   using the same heuristic.
3. Independently confirms the `PARZUWEISUNG_FSW` format
   (`BLOCKNR×100h + WORTADR`, `MASKE`), which we already deduced earlier via
   BimmerDaten — agreement between two independent sources.

### Other parts (1-5, 8-10) — general theory, not directly applicable

Parts 1-3: FA/VO structure, identifiers, manual NETTODAT editing
(general principles already applied in the project).
Part 4: editing E60 KOMBI coding directly via Tool32 (address
`00310100h`), bypassing standard NCS restrictions — the same class of technique
we used to read `KMBI_PL2`, but for E60/E63, not our
E89 family.
Part 5: automating checksums when coding via NETTODAT —
useful to know during practical editing (no need to compute XOR manually).
Parts 8-10: SSD files for simulation without a car, coding index (CI)
identifiers, SWT dictionary structure — background theory that
confirms our completed analysis, but offers no new practical path.

### Summary

The most valuable parts are Part 6 (precedent for switching a needle's function) and
Part 11 (technique for uncovering/registering hidden parameters). Both are directly
applicable to the next step of the project: searching `KMBI_PL2` for
undocumented non-zero bytes as hidden-parameter candidates
(including possibly an existing switch for "display
on-board voltage" or "coolant temperature" on one of the numeric fields,
not just on the needles).


## Search for non-FF bytes in uncovered areas of KMBI_PL2.C08 (2026-08-04)

No direct list of `UNBELEGT1`/`UNBELEGT2` entries was found in the binary — those
names appear once as part of the generic `.Cxx` format schema template
(alongside `CODIERDATENBLOCK`, `KENNUNG_K`, etc.) present in every
KOMBI PL2 index, rather than as a list of actually reserved addresses for
this specific one. There are no actual entries of that type for our index.

Took a practical route with the same goal: found trace block bytes **not
covered by any named parameter** in `KMBI_PL2.C08` (329
parameters total) and checked them for non-`FF` values. 76 positions out of 297 bytes
were uncovered and non-zero/non-FF. **Most are not hidden
parameters**, and it is important not to confuse them:

### Category 1: likely table/array data rather than individual parameters

`WEG` (bytes 2,4,6,8), `Tank_Prozess` (bytes 10-18), and `Tank_Input` (bytes
10-28) have parameters in C08 (5, 11, and 7 respectively), but those cover
only part of the block — the rest look like contiguous meaningful numbers
(`2C 3A 40 46 18 29 31 37` in Tank_Prozess), resembling the range-point array
from the drive2 article (parts 6/7 — five 16-bit points for the fuel
needle). BimmerDaten's simple line-by-line parser only decodes
single-byte bitfield parameters and does not extract such arrays as a single named
parameter. **That does not mean no parameter exists** — most likely
it does exist, just as an "array" type that our parser does not decode.
`CHECKCONTROL_ALIVE` bytes 9,10 (`0x00` in both traces) look like
genuine padding/reserved bytes.

### Category 2: genuine candidates — isolated unlabeled bits inside otherwise coded bytes

| Block | Byte | Covered by mask | Free | Value (box=nobox) |
|---|---|---|---|---|
| **Steuerung_Anzeige_1** | **17** | none (0 parameters) | entire byte | **`0x0F`** — a whole unnamed byte in the "display control" block |
| Ausstattung_PL2 | 10 | `0x3F` (FLA_VERBAUT, etc.) | `0xC0` (bits 6-7) | `0b11` |
| ACC | 5 | `0x4F` (TEMPOMAT_SETZ_ANZ_DAUER + one more) | `0xB0` (bits 4,5,7) | `0b1011` in upper nibble |
| Check-Control | 63 | `0x01` | `0xFE` (bits 1-7) | `0x00` |

**The strongest candidate is `Steuerung_Anzeige_1` byte 17.** It is the
"display control" block (35 named parameters across the other 17
bytes), yet byte 17 is not covered by any of them at all, while holding a
non-FF value `0x0F` that is identical on both clusters. By the criterion from
the drive2 article (part 11) — "truly unused areas generally contain
FF" — this byte does not fit that criterion, making it a
candidate for an undisclosed parameter in the exact sense described in the article.

### ⚠️ Important caveat

None of the candidates appear by block name to be related to
on-board voltage or coolant temperature — there is nothing similar among the names.
The values `0x0F`/`0b11`/`0b1011` could be anything: a manufacturer's
internal field, a version, or reserved for future use, rather than
a "toggle for the desired feature." Both candidates yield the **same** value
on both clusters — so testing a hypothesis about a byte's meaning by toggling its
value (as in the article, part 11: add a name to SWTFSW and C08, set
`wert_02`, recode, and observe what changes) can only be done
in practice, experimentally, on your own car.

### How to use this next (if you decide to try)

The technique from drive2 part 11 is applied as follows:
1. Add a new KEYID→name pair to `SWTFSW03.dat` (for example,
   `SA_TEST_BYTE17`).
2. Add a `PARZUWEISUNG_FSW` entry to `KMBI_PL2.C08` pointing to
   `Steuerung_Anzeige_1` byte 17, mask `0xFF`, and in `SWTPSW03.dat` add
   values `wert_01` (0x0F, current) / `wert_02` (different, for testing).
3. Recode via NCS Expert on **your own** cluster (not a production one
   without a backup) and observe what changes on the screen or in behavior.

This is the first verification step for an experiment, not a guarantee that byte 17 is
connected to the project's goal (voltmeter/coolant temperature). Significance can only be confirmed
empirically.


## ★ 0xFD7530 and 0xFD75B0 analyzed: two different rendering mechanisms (2026-08-04)

Both accept `content_id` (the first field of the queue entry, `@RW3+0x06`) and
represent **two independent paths** from `content_id` to calling the
final "painting" primitive. Shared detail: both contain the
idiom `LSLW,#0x0E; LSRW,#0x0F` — extracting **bit 1** of a byte.

### 0xFD7530 — path via direct descriptor table

```
FD7534: id = entry+0x06
FD7537: if [0x4642]==0 -> exit                 ; global "subsystem ready" flag
FD753C: if id==0 -> exit
FD7540: RL2 = CALLP [0xF9EF7C](id)             ; descriptor = &0xF825B2 + id*8
FD754D: flag = @RL2+0x07, bit 1
FD7559: CALL 0xFD421A(flag)                    ; if flag==1: check
                                               ;   IO[0xD5] bit 1 (ADB bank) —
                                               ;   looks like "peripheral/font
                                               ;   ready"
FD755E: if check failed -> exit
FD7562: limit = CALLP [0xF9E892](id)           ; table 0xF81A72[id]:
                                               ;   0xFFFF if id>=0x2D0
                                               ;   or table entry != 0
FD7568: if limit >= 0x1E0 (480) -> A=1, else bit-test in
FD757C:   bitmap 0x464F[limit>>3], bit (limit&7)
FD7599: if condition not met -> exit
FD75A7: CALL 0xFD4DDF(id, arg+0x08, arg+0x0C, arg+0x0A)   ; <<< FINAL CALL
```

**`0xF825B2`** is a static descriptor table ("one 8-byte entry per
`content_id`", indexed by `id*8`), apparently resources/font/content-type
metadata. **`0x464F`** is a bitmap of allowed `content_id` values (or their
derivatives, `limit`), up to 480 positions (60 bytes).

### 0xFD75B0 — path via display-slot pool

A different architecture: not a static table keyed by `id`, but a **pool of active
"slots"** — table `0x43BC`, 10-byte entries, word `+0x00` = which
`content_id` currently occupies the slot, byte `+0x09` bit 1 = "active" flag.

```
FD6042: linear scan over slots via iterator FD49CD/FD4B26(1,4,1),
        compare table[slot].content_id == target id -> return slot
        index or 0xFF if not found
FD75B0: slot = FD6042(id)
  if slot not found (0xFF):
    CALL 0xFD49CD(2,4,1)        ; attempt to allocate a new slot via iterator
  else:
    confirm table[slot].id == id (could have been reused)
    clear active flag (AND ...,0xFD -- clear bit 1)
    CALL 0xFD514C(slot, id)     ; <<< FINAL CALL — render into slot
    if slot is occupied by another id -> free old one (0xFD4B26) and
    retry, up to 0xFF
```

This is a classic **display-element pool manager**: the screen has a
limited number of simultaneously active "slots" (likely display lines/cells);
`content_id` is bound to a slot dynamically, and older ones are
evicted when space runs out.

### Summary: two rendering styles

| | `0xFD7530` | `0xFD75B0` |
|---|---|---|
| Table | `0xF825B2`, static, 8 B/entry, indexed directly by `id` | `0x43BC`, slot pool, 10 B/entry, `id` searched/assigned dynamically |
| Validity check | bitmap `0x464F` + IO readiness | slot occupancy |
| Final call | `0xFD4DDF(id, x, y, ...)` | `0xFD514C(slot, id)` |

Likely reason for the split: `0xFD7530` is for content with a fixed
screen position (`id` uniquely determines placement, static table);
`0xFD75B0` is for content that competes for a limited number of
identically formatted places (for example, lines of a list or Check-Control
message queue, rather than permanent fields like the speedometer).

### Analysis boundary — intentionally stopped here

`0xFD4DDF`, `0xFD514C`, `0xFD49CD`, and `0xFD4B26` (the drawing primitives and
pool iterator themselves) were **not disassembled**. That is the next level — moving
from "content dispatching" to actual pixel/segment writes.
At this point enough is established for the practical goal: to
display a number on screen, you must either (a) obtain a `content_id` that
already has an entry in `0xF825B2` and an enabled bit in `0x464F`, or
(b) go through the slot manager `0x43BC`. Both paths are guaranteed to be
validated against garbage: the check chain (readiness, bitmaps,
slot occupancy) protects against rendering nonexistent content, not
something that can be bypassed blindly.


## ★ 0xFD4DDF and 0xFD514C analyzed: reached the generic layer (2026-08-04)

### 0xFD4DDF — two-line content dispatcher

400+ instructions. Works with the same slot pool `0x43BC` as `0xFD75B0`,
but **reserves/uses TWO slots per `content_id`** — note the characteristic
pair of calls at the tail:

```
FD4F3D: CALL 0xFD514C(slot, 1)     ; line 1
FD4F46: CALL 0xFD514C(slot, 2)     ; line 2
```

This fits two-line content (for example, title + body of a
Check-Control message), unlike `0xFD75B0`, which occupies a single
slot.

At the very end, after the slot operations, a final trio of calls runs:

```
FD5129: RW0 = CALLP [0xF9F400](id, arg2)   ; stub -- ONLY RETP, does nothing
FD5135: CALLP [0xF9F322](RW0, id, 0)
FD5141: CALLP [0xF9F471](RW0, id, 0)
```

**`0xF9F400` turned out to be an empty stub** (`LINK; RETP` with not a single
meaningful instruction) — along this specific pipeline path the value is not
computed here; it was already prepared higher up the call stack (in the
unanalyzed `FD4578`/`FD4888`/`FD4994`/`FD4814`/`FD48B6`/`FD492D`/
`FD4C98`).

### 0xF9F322 / 0xF9F471 — not formatters, but cached buffers

Both are structured identically: a "key/buffer" pair in RAM (`[0x073C]`/`[0x073F]` for
the first, `[0x0706]`/`[0x0709]` for the second). If the new key matches the
previous one, work is skipped (the value is already in the buffer from last time).
If it differs, `0xFCF66E(buffer, source)` is called.

**`0xFCF66E` is `strcpy`**: copies bytes from source to destination
up to the null byte. A pure string utility with nothing
display-specific about it.

```
FCF670: dest = arg1 ; src = arg2
FCF676: loop: dest[i] = src[i] ; if src[i]!=0 continue
```

### Summary of vertical trace

Traced the chain 9 levels down — from the CAN message to this point:
```
CAN 0x1D2 -> RAM 0x09FB -> attribute getter -> show_element ->
dispatcher -> descriptor packing -> ring queue -> consumer ->
FD4DDF/FD75B0 (slot manager) -> F9F322/F9F471 (buffer+cache) -> strcpy
```

**At this point the code has become a completely generic string-buffering layer**,
not specific to the gear indicator or to any single content
type — it is infrastructure shared identically by all `content_id`
values. The actual value computation (reading a sensor/counter,
converting a number to text) happens **before** this point, in functions
specific to each content type that have not yet been analyzed:
`FD4578`, `FD4888`, `FD4994`, `FD4814`, `FD48B6`, `FD492D`, `FD4C98`.
None of them contained a division (`DIVUW`/`DIVU`) — meaning that
number formatting, if it happens here, does not use digit-by-digit
arithmetic, but something else (a lookup table, BCD, or lies even deeper).

### Recommendation for continuing (if you decide to)

Descending further vertically into `FD4DDF`/`FD514C` is unproductive — it is
shared infrastructure. **A faster path toward the voltmeter/coolant goal**:
take an existing numeric `content_id` that already displays a similar
value (for example, outside temperature — known to be handled by
`F9CEC9`/`F9CEC3` from the level 3->4 transition, tied to the
`Aussentemperatur` block), locate its entry in descriptor table `0xF825B2`
(via the formula `id*8`), and trace its own formatting path —
that will show a concrete, working example of "sensor -> number -> text on
screen" faster than continuing to dissect the shared slot infrastructure.


## ★★ Found Digital BC Block (Bordcomputer): Speed/Consumption/Range/Average Consumption (2026-08-04)

At the owner's request, shifted focus from outside temperature (a different
display) to the digital onboard computer block — and found the exact family
of modes needed.

### 0xF9EF7C — Confirmed: Descriptor Lookup by content_id

```
F9EF7C: id = @RW3+0x06
        if id < 0 -> return NULL (0)
        else: address = 0x00F825B2 + id*8   (LSLL,#3 = *8)
```

Static descriptor table, 8 bytes per entry, indexed directly by `content_id`.
Confirms the analysis from the previous step.

### Found Mode Switcher for the Digital BC Display

**`0xFE9AB6` — `next_bc_mode(current)`**: `mode = (current+1) mod 6`,
skipping modes not enabled by coding:

```
if [0x1610]==0 and mode==2: check validity via pointer [0x544C]
if mode==4: if DIGITAL_KVA is NOT enabled (Ausstattung_PL2 byte 8 bit 7,
               RAM 0x0A9C:7) -> skip, take next
if mode==5: if BC_DIGITAL_V is NOT enabled (Steuerung_Anzeige_1 byte 1
               bit 1, RAM 0x13AB:1) -> skip
if [0x1610]==0 and GETRIEBE_ART in {automatik,ssg} (non-manual):
    stop on any mode
else (manual): mode==0 is skipped unless predicate FAD862 allows it
```

**Mode dispatcher — `0xFE979E`**, branching on `RW1` (0-5):

| Mode | Handler | Value source | Formatter | Most likely |
|---|---|---|---|---|
| 0 | `0xFE996C` | — | — | undetermined |
| 1 | `0xFE9819` | `0xFCB739` | `0xFE9BDD` (own) | **likely RANGE** (own format, no shared constants with consumption) |
| 2 | `0xFE9856` | via pointer `[0x5448]` | — | undetermined (pluggable handler) |
| 3 | `0xFE97DE` | `0xFCAFC5` | `0xFE9B60` (same as mode 4!) | **likely AVERAGE CONSUMPTION** (same quantity class as mode 4) |
| **4** | `0xFE9909` | `0xFE9A4E` | `0xFE9B60` | **DIGITAL CONSUMPTION (DIGITAL_KVA)** — confirmed by coding gate |
| **5** | `0xFE98A9` | `0xFCB7F6` | `0xFE9C06` (own) | **DIGITAL SPEED (BC_DIGITAL_V)** — confirmed by coding gate |

**Modes 4 and 5 are proven** — tied to specific named coding parameters
(`DIGITAL_KVA`, `BC_DIGITAL_V` from `KMBI_PL2.C08`). Modes 1 and 3 are a
**hypothesis** based on structural similarity (shared formatter with consumption
for mode 3, dedicated one for mode 1), not confirmed by names.

### Consumption Smoothing — 0xFE9909 (Mode 4)

```
FE990D: raw = CALL [0xFE9A4E]
FE9913: if raw == 0xFFFE (no data) -> use previous filtered value
        else: if F9FF7E([0x2CFE],[0x2D00]) did not pass:
                  [0x2D02] = raw ; [0x2D00] = CALLP F9FF7A(...)
              else: use [0x2D02]
```

Classic instantaneous-consumption filtering — smoothing against jumpy
readings, typical "instantaneous consumption" behavior in all onboard
computers.

### Raw Consumption Value Source — 0xFE9A4E

Does not read a CAN buffer directly (unlike `0x1D2`) — calls `0xFBEC36`
(get raw + unit flag via `0xFC1ACD`), then converts using one of three
constants depending on the unit: `0x2710`(10000), `0x6E58`(28248),
`0x5BE1`(23521) — these are L/100 km ↔ mpg (imperial/US) conversion
factors. The no-data sentinel is `0x03E7` (999).

### Speed Source — 0xFCB7F6

Not a single source, but a fallback chain of candidates with validity checks:
`CALLP [0xFAE649]` → if invalid and flag `[0x0C50]:2` is not set →
`CALLP [0xFAE63C]` → if invalid → `CALLP [0xFAE5A3]`. Looks like selection
between several speed sources (wheel speed sensor / ABS / fallback).

### Analysis Boundary

Did not reach the specific CAN addresses/messages where `0xFBEC36` and the
`FAE649/FAE63C/FAE5A3` chain read their raw data — that is the next level
down, analogous in spirit to how buffer `0x4140` was found for `0x1D2`. Also
not yet analyzed: the handlers for modes 0 and 2, and the number formatters
themselves (`0xFE9B60`,`0xFE9BDD`,`0xFE9C06`,`0xFE9C06`) — that is most likely
where the actual number-to-text conversion lives (division/modulo by 10, etc.,
which was not found at the previous level).

### Practical Value for the Project Goal

This is the closest path found so far to what is needed for the voltmeter and
coolant temperature: a **ready-made, coding-controlled, cyclic BC-display
infrastructure** with a clean pattern:
`raw_fetch -> (optional smoothing) -> formatter -> show_element`.
If adding a new value, the natural approach is not to build a separate element
from scratch, but either to extend this `next_bc_mode` cycle with a seventh
mode, or to reuse one of the existing ones (0, 2 — unidentified, potential
candidates for replacement/extension).


## ⚠️ Correction: 0xFE9B60/0xFE9C06 Are NOT Formatters, but Range Sanitization (2026-08-04)

Analysis showed that what the previous note called a "formatter" is actually
a set of **unit-dependent value range clamping** functions, called BEFORE the
real formatting, not instead of it.

### 0xFE9C06 (Mode 5, Speed) — 12 Instructions, No Calls

```
if value != 0xFFFE (no data):
    if value > 0x270F (9999) -> clamp to 9999
```

### 0xFE9B60 (Modes 3 and 4, Consumption) — Dispatcher by Unit

`0xFC1ACD` returns a unit code (0-3), each with its own range:

| Unit code | Min | Max |
|---|---|---|
| 0 (default) | — | `0x18B` (395) |
| 1 | `0x46` (70) | `0x3E7` (999) |
| 2 | `0x3C` (60) | `0x3E7` (999) |
| 3 | `0x19` (25) | `0x3E7` (999) |

Plausible: unit 0 is L/100 km × 10 (max 39.5), units 1-3 are different
variants of mpg (UK/US) and km/L, with non-overlapping valid ranges of
reasonable consumption values.

### Significance of the Finding

**The actual number-to-text conversion has not been found yet.** It happens
either (a) in code that receives the already-clamped value from these
functions and runs AFTER them (unchecked — we analyzed the caller earlier
than these functions, so we need to go back up a level and see what is done
with the result after the clamp call), or (b) via a table-based method
(precomputed lookup instead of division), which would explain why none of the
previously checked functions (`FD4578`, etc.) contained `DIVUW`.

Status update: the practical pipeline for the BC display now looks like this:

```
raw_fetch -> (smoothing, consumption only) -> unit-dependent range clamp
(FE9B60/FE9C06) -> ??? number-to-text (not found) ->
show_element/queue -> rendering
```


## ★★★ Found Number-to-Text: 0xFDC80D — General-Purpose itoa() (2026-08-04)

Went back to the caller right after the `0xFE9C06` clamp in the mode 5
handler (`0xFE98A9`) and found the real formatting.

### Tail of 0xFE98A9 — Building the "INT.FRAC" String

```
FE9A00: DIVUW value/10                ; quotient = integer part/10... (see below)
FE9A0C: RW1 = CALLP [0xFDC80D](quotient) ; <<< formats the INTEGER part to ASCII
FE9A22: buf[RW1] = 0x2E               ; '.' decimal point
FE9A2B: DIVUW value/10 -> remainder   ; last digit (tenths)
FE9A2E: digit = remainder + 0x30      ; '0'..'9' ASCII
FE9A3C: buf[RW1+1] = digit
FE9A44: buf[end] = 0                  ; null terminator
```

The output format is **`INT.F`** (integer part plus one fractional digit).

### 0xFDC80D — General-Purpose 32-Bit Integer to Decimal String Converter

```
result = FDC80D(value, output_buffer)
```

Classic algorithm (no variable-length stack allocation):
1. **Loop 1** (`FDC81F-FDC839`): divides `value` by 10 via `FCF48C`, while
   accumulating the divisor `10^(N-1)` in `@RW3-0x04` by multiplying it by 10
   via `FCF5A0` on each iteration, until the quotient becomes 0 — i.e., it
   **first counts how many total digits** are in the number.
2. **Loop 2** (`FDC83D-FDC874`): extracts digits from most significant to
   least significant: quotient = `value / divisor` (`FCF48C`), digit =
   `quotient % 10` (`FCF52F`), `digit + 0x30` → ASCII, writes to
   `output_buffer[pos]`, then `divisor /= 10` and repeats.
3. Returns `RW0` = number of digits written.

Helper routines — software implementations of 32-bit arithmetic (the chip has
no hardware 32-bit divider):
- **`0xFCF48C`** — unsigned 32/32 division (with a fast path using hardware
  `DIVUW` when the divisor fits in 16 bits; otherwise a classic shift-subtract
  algorithm with normalization via `NRML`)
- **`0xFCF52F`** — same algorithm, but returns the remainder instead of the quotient
- **`0xFCF5A0`** — 32-bit multiplication via a combination of `MULUW`

### Summary: Complete and Confirmed BC Display Pipeline

```
CAN/sensor -> raw_fetch -> (smoothing, consumption only) ->
  unit-dependent range clamp (0xFE9B60/0xFE9C06) ->
  0xFDC80D(value, buf) -> "INT" (32-bit itoa, FCF48C/FCF52F/FCF5A0) ->
  append '.' and one fractional digit ->
  show_element / ring queue -> slot manager -> rendering
```

**`0xFDC80D` is a ready-made, general-purpose converter proven on 32-bit
values ("number → ASCII string"), not tied specifically to speed or
consumption.** This is the key finding for the practical goal of the project:
to display on-board voltage or coolant temperature as a number on screen, we
do not need to write our own numeral-to-text routine — we can call
`0xFDC80D(value, buffer)` directly and get a finished decimal string, just
like the rest of the firmware does.

### Next Steps if Continuing on the Practical Side

1. Check the analogous tail in the mode 4 handler (consumption, `0xFE9909`,
   after its own clamp `0xFE9B60`) — very likely the same
   "0xFDC80D + dot + fractional digit" pattern, but not yet confirmed by
   reading the code.
2. Understand the buffer output format in `show_element`/descriptor `0xF825B2`
   — how the ASCII string enters a `content_id` record (this is the last
   missing link between "I have a finished string" and "it appeared on
   screen").
3. Find the source of raw voltage/temperature values on the bus (this part
   does not belong directly to the KOMBI firmware — physical DME/PT-CAN, a
   separate ECU not available in the dumps we have).


## ★★★ Three Questions Closed: BC Rendering Path, and Voltage/Coolant Sources (2026-08-04)

### 1. Mode 4 (Consumption) Confirmed — Literally the Same Code

`0xFE9909` (mode4) executes a `JMP` (not `CALL`, i.e., without a new stack
frame) into the shared tail `0xFE99A5`, byte-for-byte identical to the tail
of `0xFE98A9` (mode5, speed). This is not "similar code" — it is the **exact
same code**, shared by modes 3/4/5. The formula `0xFDC80D + '.' + one
fractional digit` is confirmed for consumption just as strictly as for speed.

### 2. How the String Reaches the Screen — A SECOND, SEPARATE RENDERING PATH FOUND

An important correction to the previous picture. Tracing where the output
buffer comes from (`0xFE930E`, which calls the mode dispatcher `0xFE979E`), it
turned out that **the digital BC display does NOT go through the `content_id`
/ ring queue / slot pool system** (`FB65C7`/`FD4DDF`/`FD75B0`/`0xF825B2`) we
analyzed earlier. It has **its own, more direct path**:

```
0xFE930E: buffer = local variable on the stack (LINK 0x1E, ~26 bytes)
  -> CALL 0xFE979E(mode, ..., &buffer)    ; obtain formatted string
  -> CALLP [0xFDB9E0] / [0xFDBB85]        ; measure text width
  -> CALLP [0xFDBC25]                     ; fill background (same fill
                                           ;   primitive as the box/frame!)
  -> CALLP [0xFDB9F0]                     ; measure string for centering
  -> CALLP [0xFDC0D1]                     ; DRAW TEXT
```

**`0xFDB9F0` and `0xFDC0D1` are the EXACT SAME text-measurement and
text-drawing functions** used in the very first function analyzed in this
project — `0xFE616F`, which draws the gear letter and the box around it!
`0xFDBC25` (fill) is from the same family as `0xFDBA65` (dither fill of the
frame outline).

**Conclusion: the firmware has at least two independent screen output
mechanisms.** The `content_id`/queue/slots system is likely for Check-Control
messages and icons. The direct path `format -> measure -> center -> fill ->
draw text` is for digital readouts (speed, consumption) AND for the gear
indicator. **This is good news: the mechanism needed for the project goal is
the very same one that was already fully analyzed at the start of the
investigation.**

### 3. Is a DME Dump Needed? — NO, Confirmed on Two Independent Grounds

The owner's intuition is right. Checked against the community DBC project
(already local, no new source needed):

| Signal | CAN ID | Byte/bits | Formula | Receiver |
|---|---|---|---|---|
| **Coolant temperature** | `0x1D0` `EngineData` | byte 0, `TEMP_ENG` | raw−48 = °C | **Kombi, CIC** |
| **System voltage** | `0x3B4` `PowerBatteryVoltage` | bits 0-11, `BatteryVoltage` | raw×0.015 = V | **Kombi, CIC** |

**Both messages already list `Kombi` as a receiver** — meaning the instrument
cluster already receives them natively (otherwise how could diagnostic items
`09.00 UB` and `07.00 KTMP-MOM` from the early KOMB87.PRG recon be available —
now it is clear where they read them from).

Disassembling the DME firmware is unnecessary for three reasons:
1. We do not care **how** the DME computes the values internally — what
   matters is what is already on the bus, and the community DBC already
   documents it with a verified formula.
2. KOMBI is already officially listed as a receiver of both messages — meaning
   the KOMBI firmware very likely already has an unpacker (a buffer like
   `0x4140` for `0x1D2`), just not currently used to display them on the main
   dial.
3. DME firmware is engine management — a completely different level of risk
   and scope, far outside the KOMBI analysis already underway.

**Next practical step**, if continuing: search the KOMBI firmware for the
`0x1D0` and `0x3B4` unpackers using the same technique that found buffer
`0x4140` for `0x1D2` — via the idiom "buffer read, mask/shift, RAM write
gated by an update flag". If found, that will be a ready-made source of live
data that only needs to be wired into the already understood
`format(0xFDC80D) -> measure -> draw` path.


## Search for 0x1D0 and 0x3B4 Unpackers (2026-08-04): Incomplete, Methodological Reason

### What Was Checked

1. **Generalized the `CLRB flag ... BBS flag,→back` idiom** (which found
   `0x1D2`) across the entire image. Found exactly 7 such pairs. Apart from
   the already known one (`[0x2632]`/`0x1D2`) and a second one, also
   transport-related (`[0x2630]`, buffer `0x4170-0x4171` — looks like the
   **`0x304 GearDisplay` unpacker**, assembling the character via the same
   `0xF83C64/0xF83C74` tables as the gear indicator), the remaining 5 pairs
   turned out to be ordinary state flags for various subsystems, not the CAN
   idiom.
2. **Mapped the `0x4000-0x4400` range** by the "read-only, never written"
   criterion (CAN buffer signature). Found several dense 6-8-byte candidate
   clusters.
3. **Searched for "bursts" of accesses** — several different buffer addresses
   read consecutively within a narrow instruction window (signature of a real
   unpacker). Found 5 such sites:
   - `0xFAA3BB`, buffer `0x41B4-0x41BA`: **rejected** — range checks
     `<=0x3B(59)` and `<=0x17(23)` give it away as hours:minutes:seconds
     (likely `GPS_UHR`), not temperature/voltage.
   - `0xFCCDE0` (and its two twins `0xFCCE53`/`0xFCCED0`), buffer
     `0x425C-0x4262`: a content-change detector (comparison against cache
     `0x2F9C..0x2FA2`, flag `[0x2FD6]:4`) — structurally similar to a real CAN
     message unpacker, used from **three independently compiled sites**, but
     no value-conversion code was found nearby (multiplications/subtractions
     matching the DBC formulas `raw−48` or `raw×0.015`), so its identity
     **could not be confirmed**.
4. **Direct search for `SUB A, 0x30`** (the −48 offset from the temperature
   formula) — **zero matches** across the entire image.

### Why It Failed (Unlike 0x1D2)

For `0x1D2`, the search worked because there was a **known consumer**:
`RAM 0x0CFD`, found via the frame/box chain, from which we could walk
backward to the unpacker. For `0x1D0`/`0x3B4`, no such consumer exists —
KOMBI does not currently **display** either coolant temperature or system
voltage on the main dial, so there is no code that *uses* them from which to
walk backward. Forward search (guessing the buffer by "read-only" and
"access burst" heuristics) yields candidates, but cannot unambiguously confirm
which CAN ID corresponds to which buffer — because the CAN controller filter
table (the "message ID -> buffer address" mapping) has still not been found
(see the earlier note about the same dead end when searching for `0x09FB`
initialization).

### More Promising Path for the Next Attempt

Diagnostic items `09.00 (UB)` and `07.00 (KTMP-MOM)`, mentioned at the very
beginning of the investigation (the EDIABAS job list from `KOMB87.PRG`),
almost certainly query a hardcoded **diagnostic service identifier**
(analogous to UDS "Read Data By Local Identifier"), which the diagnostic
handler in the firmware resolves to a specific RAM address. If we find the
dispatcher for these identifiers (similar in spirit to the previously found
coding descriptor table `0xF8379A` — probably also an "identifier ->
address, length" table), we can reach the needed addresses directly without
guessing by buffer heuristics. This is not the same as finding the CAN
unpacker itself — it may be a shorter path, since the diagnostic handler must
explicitly know where to fetch the data to answer a specific identifier.


## ★★★ KEY PRACTICAL FINDING: The Diagnostic Protocol Already Supports What We Need (2026-08-04)

### Tool: decoderPrg.py from BimmerDaten Decrypts .prg (XOR 0xF7)

`KOMB87.prg` turned out to be encrypted with a simple XOR (`0xF7`), which is
why strings were not showing up. `BimmerDaten/decoderPrg.py` is a ready-made
decoder for the EDIABAS BEST/1/BIP format and yields the full list of 140
jobs with bytecode.

### Map of KWP2000 Service $21 Identifiers (ReadDataByLocalIdentifier)

Extracted from the telegram constructed in each job:
`82 FF F1 21 <ID>`:

| ID | Job | Meaning |
|---|---|---|
| 0x05 | STATUS_TACHO_LESEN | speed |
| 0x06 | STATUS_DREHZAHL_LESEN | RPM |
| 0x09 | STATUS_CHECKCONTROL_LESEN | Check-Control |
| 0x0A | STATUS_TANKINHALT | fuel level |
| 0x0B | STATUS_GLOBAL_KM | odometer |
| 0x0E | STATUS_KLEMMEN | terminal status |
| **0x21** | **STATUS_KLEMMENSPANNUNG** | **system voltage** |
| 0x22 | STATUS_A_TEMP_LESEN | outside temperature |

**KOMBI has NO coolant temperature job at all** — neither in the list of 140
jobs nor under this service. Confirms the conclusion: coolant temperature is
measured by the DME, and KOMBI does not expose it as its own diagnostic
parameter (even if it receives it over CAN for internal use, such as the
"overheat" Check-Control warning).

### Dispatcher for These IDs in Firmware — NOT Found in This Session

Checked all `CMP A, 0x21` sites in the code — they turned out to be **false
positives**: comparisons against the range `0x20-0x25`, likely diagnostic
**session** codes (`StartDiagnosticSession`), not a data-identifier
dispatcher. The real dispatcher for `$21` requests was not located. Open task
if returning to this question.

### ★ More Important Finding: Built-in Mechanism to Override a Needle Reading

```
STEUERN_TACHO: "Tacho auf beliebige Geschwindigkeit (0..300) setzen"
               KWP2000: $30 InputOutputControlByLocalIdentifier

STEUERN_KVA:   "Momentanverbrauch in L/100km vorgeben...
               In gleicher Weise ist die Ansteuerung der
               Oeltemperaturanzeige möglich - gleiches Argument
               für gleiche Zeigerstellung übergeben"
               KWP2000: $30 InputOutputControlByLocalIdentifier
```

BMW itself documents in the factory diagnostic job: **the KVA needle can be
overridden with an arbitrary value via the standard diagnostic service `$30`,
and the same needle controls the oil temperature display** — this is the
exact trick from the drive2 article (part 6), but confirmed by official job
documentation rather than only by the article's reverse engineering.

Such jobs exist for: `STEUERN_TACHO`, `STEUERN_DREHZAHL`,
`STEUERN_KVA`, `STEUERN_TANK`, `STEUERN_ACC_ZEIGER`, `STEUERN_VWF`.
Under the KWP2000 standard, service `$30 InputOutputControlByLocalIdentifier`
normally stays active while the diagnostic session is held open
(`shortTermAdjustment`) — meaning an external device speaking K-CAN/KWP2000
and keeping the session open can **continuously overwrite the reading of an
existing needle in real time**, without a single firmware patch and without
bypassing `AUTHENTISIERUNG`/`FLASH_SIGNATUR_PRUEFEN`.

**Limitation: confirmed only for analog needles**, not for the digital BC
display (our main finding of this session). No `STEUERN_SPANNUNG`/`STEUERN_TEMP`
jobs targeting the digital field were found in the list of 140.

### Side, Deferred Finding: Authentication Jobs Are Now Readable

`AUTHENTISIERUNG_ZUFALLSZAHL_LESEN` (@0x4390A) and `AUTHENTISIERUNG_START`
(@0x446AD) are now available for disassembly via `decoderPrg.py` — meaning
path B (reflashing) has become a step more inspectable should you decide to
pursue it separately. Not examined in this session — it was outside the task
scope, and it represents a separate, larger risk.

## ★★★ FOUND ADC subsystem: board voltage source (2026-08-04)

The previous attempt to search for CAN `0x1D0`/`0x3B4` unpackers failed. This
time I approached it differently and found the **right source**: the cluster
measures voltage with **its own ADC**, rather than reading it from the bus. This
follows directly from the diagnostic job name itself — `STATUS_KLEMMENSPANNUNG`
= "Klemmenspannung" (terminal voltage of the **cluster itself**) — and is
confirmed by the code.

### ADC result handler (0xF9C4B7)

```
F9C4B9: MOV  A, IO[0x35] ; AND 0x40 ; BZ exit    ; conversion-complete flag
F9C4D8: MOVW A, IO[0x36] ; ANDW A, 0x03FF        ; 10-bit result
F9C4FD: A = channel ; LSLW (x2) ; ADDW 0x02A0
F9C504: MOVW @RW4+0x00, A                        ; results[channel] = value
F9C507: MOV  @RW1+0x02B0, 1                      ; ready_flag[channel] = 1
```

| Item | Address |
|---|---|
| **ADC results array** | **`0x02A0`**, 2 bytes per channel, 10 bits (0-1023) |
| ready flags | `0x02B0`, 1 byte per channel |
| ADC registers | `IO[0x34]/[0x35]` control, `IO[0x36]` result |

### Read API

| Function | What it does |
|---|---|
| **`0xF9C607`** | `read_adc(logical_channel)` -> value |
| `0xF9C647` | same, but returns the cell **address** |
| `0xF9C58E` | alternative variant (used more often) |

All three work the same way: logical channel number -> mapping table at
**`0x29DA`** (8 bytes per entry, in RAM, populated during initialization) ->
physical channel -> `0x02A0 + 2*channel`.

### Seven channels (0-6)

Confirmed by the diagnostic handler `0xFB07A4`, which loops `RW1 = 0..6`, reads
all channels, and packs them into the response. Right next to it (`0xFB07ED`) is
a variant that reads a single channel by index from the telegram subparameter,
with a `<= 6` bounds check.

Channels actually used in code: **1, 3, 4, 5, 6**.

| Channel | Readers |
|---|---|
| 1 | `0xFC36BC`, `0xFC36C8`, `0xFC3755` |
| 3 | `0xFAB4B0`, `0xFBD3B0` |
| 4 | `0xFAB2B4` (in the diagnostic layer) |
| 5 | `0xF9D42A`, `0xF9D434`, `0xF9D4E0`, `0xF9D4EF` |
| 6 | `0xFBE03A` |

### ⚠️ Which exact channel is voltage is NOT yet established

I inspected the context of each one — none showed an unmistakable signature
(such as conversion to millivolts, which must exist since
`STATUS_KLEMMENSPANNUNG` returns mV). Candidates based on indirect clues:
channel 4 (read directly in the diagnostic layer `0xFAB2xx`, alongside coding
and checksums) and channel 5 (most references). **Further verification is
needed** — either find the mV conversion, or check empirically: apply different
voltages to the cluster and see which `0x02A0+2n` cell changes.

### Why this matters more than finding a CAN unpacker

For the project goal, this is **better** than bus data:
1. The value already sits in cluster RAM at a known address (`0x02A0+2n`),
   updated in hardware with no dependency on CAN whatsoever.
2. There is a ready-made API (`0xF9C607`) — a firmware patch can call it
   exactly the same way stock code does.
3. No unpacking or synchronization with message-update flags is required.

For coolant temp this **does not work** — the cluster does not measure it with
its own ADC (no job for it, and judging by names, no suitable channel); it
arrives over CAN `0x1D0` from the DME. So for coolant temp the unpacker question
remains open, while for **voltage the source is found**.


## ★★★ ANSWER: ADC channel 1 = board voltage, value in mV at 0x0FA0 (2026-08-04)

### Proof

**1. Linear conversion to millivolts** (`0xFC36E9`):
```
FC36E9: MOV A, 0x13         ; 19
FC36EB: MULUW A,RW0         ; 19 * ADC
FC36EE: MOVW A, 0x026C      ; 620
FC36F1: ADDW RW0,A          ; + 620
```
**`mV = 19 x ADC + 620`**. With a 10-bit ADC (0-1023) this yields a range of
620 mV ... 20,057 mV — exactly what you need for measuring board voltage through
a resistive divider.

**2. Automotive thresholds with hysteresis** (`0xFC38E9-0xFC3924`) —
decisive confirmation:

| Condition | Threshold | Clear | Flag |
|---|---|---|---|
| Undervoltage | < `0x1D4C` = **7500 mV** | > `0x1F40` = 8000 mV | `[0x0FA4]:3` |
| Overvoltage | > `0x4074` = **16500 mV** | < `0x3E80` = 16000 mV | `[0x0FA4]:4` |

Classic 7.5/8.0 and 16.5/16.0 V thresholds with 0.5 V hysteresis for a 12 V
electrical system. No other measured quantity can have those thresholds.

### Final map: where voltage lives

| Item | Address | Format |
|---|---|---|
| raw ADC count | `0x02A0 + 2*phys_channel` | 10 bits (0-1023) |
| **voltage, millivolts** | **`0x0FA0`** | **16 bits, ready-to-use value** |
| same, 32-bit version | `0x0F9C` | 32 bits |
| state-machine state | `0x0FA6` | 1..3 |
| undervoltage flag | `[0x0FA4]:3` | bit |
| overvoltage flag | `[0x0FA4]:4` | bit |
| logical ADC channel | **1** | for `read_adc(1)` = `0xF9C607`/`0xF9C58E` |

Readers of `[0x0FA0]`: `0xFC376D`, `0xFC38E9`, `0xFC38FA`, `0xFC390B`,
`0xFC391C`, `0xFCE6AB`.

### Bonus: channel 5 identified as ambient temperature (NTC)

Channel 5 (`0xF9D4E0`) is passed through linearization tables `0xF8199A` (ADC
counts: 207, 275, 358, 452, 551, 599, 644, 685, 721, 779, 818, 843) and
`0xF819B2` (values: 1440, 1280, 1120, 960, 800, 720, 640, 560, 480, 320, 160,
0). The inverse relationship (value decreases as raw count increases) is the
characteristic curve of an NTC thermistor. This is the ambient temperature
sensor, not coolant temp.

### Practical takeaway

To display voltage on screen, **nothing else needs to be found**: the ready-made
millivolt value already lives at fixed address `0x0FA0` and updates
automatically. In a firmware patch, it is enough to read that word and feed it
into the already-understood pipeline (`0xFDC80D` -> number to text -> draw),
just like stock code does for speed.

Coolant temperature is still unavailable from inside the cluster — it is neither
among the ADC channels (channel 5 is ambient) nor among the diagnostic jobs. It
arrives solely over CAN `0x1D0` from the DME, and its unpacker in firmware has
not been found yet.


## ★★★ FOUND coolant temperature: raw value at address 0x413A (2026-08-04)

Previous attempts searched for the CAN unpacker blindly. This time I searched
for the **DBC formula** (`raw - 48 = degC`) across all encoding variants rather
than only `SUB A,0x30` — and found it via `SUBW A, 0x0030`.

### Where the formula is applied (0xF9D1BE)

```
F9D1B9: BBC [0x28B9]:0, F9D1E1   ; signal validity flag
F9D1BE: MOV  A, [0x413A]         ; <<< RAW VALUE
F9D1C1: SUBW A, 0x0030           ; -48 -> degrees Celsius
F9D1C4: MOVW @RW3-0x04, A
F9D1CD: MOV  A, [0x413A]
F9D1D0: CBNE A, 0xFF, ...        ; 0xFF = signal not available
F9D1D3: RW2 = 1                  ; "no data" flag
F9D1DB: CALLP [0xF9CF7E](temp, flag)
```

**Exact match with the DBC**: `TEMP_ENG : 0|8@1+ (1,-48)` formula
`raw - 48 = degC`, and the note about `0xFF` = "signal not available". That is
byte 0 of the `0x1D0 EngineData` message from the DME.

### Map: where coolant temperature lives

| Item | Address | Format |
|---|---|---|
| **raw value** | **`0x413A`** | 1 byte, `value - 48 = °C`, `0xFF` = no data |
| validity flag | `[0x28B9]:0` | bit |
| diagnostic copy | `0x12B8` | via handler `0xFCDB14` |
| timeout reset | `0xFB6C45` | writes 0 on signal loss |

Readers: `0xF9D1BE`, `0xF9D1CD` (main path), `0xFCDB14` (diagnostic
measured-values block).

### Consumer 0xF9CF7E — scaling for the needle

```
F9CF80: A = temperature
F9CF82: ADDW A, 0x0028    ; +40
F9CF85: LSLW A            ; x2
F9CF86: MOVW [0x02F4], A
```
`(°C + 40) x 2` — a typical needle/scale position conversion (-40°C -> 0,
+100°C -> 280). So the cluster **already uses** coolant temperature internally.

### Bonus: ADC channel 5 confirmed

Handler `0xFCDB14` is a measured-values dispatcher for diagnostics:
`RW1 == 1` -> reads `[0x413A]` (coolant temp),
`RW1 == 2` -> calls `read_adc(5)`.
This independently confirms that **ADC channel 5** is a separate quantity
(ambient temperature), while coolant temp arrives over CAN rather than from the
ADC.

### What remains unfound

The actual code that **writes** `0x413A` from the CAN receive buffer. There are
no direct writes (the only one is zeroing on timeout), which means the write
goes through a pointer, just like the other signals and the coding applier.
**For practical purposes this does not matter**: the value sits at a fixed
address, updates automatically, and its formula is known and matches the DBC.

### SUMMARY: both quantities found

| Quantity | Address | Formula | Source |
|---|---|---|---|
| **Board voltage** | `0x0FA0` | already in millivolts | internal ADC, channel 1 |
| **Coolant temperature** | `0x413A` | `value - 48 = °C` | CAN `0x1D0` from DME |

Both are accessible from firmware at fixed addresses. Together with the
previously analyzed display pipeline (`0xFDC80D` number-to-text -> measure ->
draw), this is the complete set needed for a patch that displays either one in a
digital field.

## Concrete next tasks, in priority order

1. ~~Finish the addressing-mode decode for `0x70-0x7F`~~ — **done**.
   ~~`0x6C`~~ — **done**. `tools/F2MC-16LX/` has the full spec cloned locally.
2. ~~Build a recursive-descent disassembler~~ — **done**, `tools/f2mc_cfg.py`,
   validated at 94.7%/97.6% clean function recovery (see above).
3. ~~Dump and disassemble both firmwares~~ — **done** for `9213308A` (DKOML2)
   vs `9168320A` (HKOML2) over the code region `0xF9C000-0xFF0000`.
4. ~~Compare structurally~~ — **done**, `tools/f2mc_compare.py`. Results:

   ```
   DKOML2:  5269 raw -> 1562 call-confirmed functions
   HKOML2:  4425 raw -> 1547 call-confirmed functions

   exact mnemonic-signature match: 1101/1562 (70.5%) DK, 1078/1547 (69.7%) HK
   unmatched: 461 DK-only, 469 HK-only
     of the DK-only, 96 have a same-shape HK counterpart (same function,
        small edit -- the most interesting candidate class)
     and 365 have no shape counterpart at all
   ```

   Byte diffing gave ~80% difference and zero signal; structural comparison
   aligns 70% of the code and narrows the search from half a megabyte to
   ~460 functions, with the most likely class down to 96.

   Reproduce with:
   ```
   python3 tools/f2mc_cfg.py DKOML2/9213308A.0pa --range 0xF9C000,0xFF0000 --json dk.json
   python3 tools/f2mc_cfg.py HKOML2/9168320A.0pa --range 0xF9C000,0xFF0000 --json hk.json
   python3 tools/f2mc_compare.py dk.json hk.json
   ```

5. ~~Work through the 96 "same shape" functions~~ — **done, negative
   result**, see the section above. Not the answer.
6. ~~Search the data region, not just code~~ — **done, and this is what
   found the prime candidate**, see above.
7. **NEXT: trace `RAM[0x0CF6]` to the actual drawing.** This is the one
   missing link. It has exactly one reader, the getter at `0xFAFEFD`; find
   who calls that getter and what it does with the value, then follow it to
   the code that puts pixels/segments on the display.
8. ~~Work out what the index `RAM[0x0CFD]` means~~ - **done**, see above.
   It is `0x1D2` byte 1 bits 0-1, NOT `ShiftLeverMode`. What remains is to
   learn what the EGS/DKG actually puts there: log a real DKG car and watch
   whether that field changes with D/S/M mode.
8b. **Confirm the buffer at `0x4140` really carries `0x1D2`** by finding the
   CAN controller init code (message-ID registers in the I/O area). The
   field-layout match is strong (5 independent fields + DLC) but is still
   structural inference, not a read of the ID register.
9. **Generalize the table comparison.** The lookup-site scan
   (`ZEXTW; ADDL A,#imm32; MOVL RL2,A`) was written inline; it deserves its
   own script so ALL tables of both families can be paired, not just the
   gear group. The "every table should have a counterpart" trick may expose
   other feature differences, including ones useful for the owner's side
   goal (board voltage / coolant temp readouts).
10. **Cross-reference against what's already known from the diagnostic
    layer**: the hidden service menu items 09.00 (`UB`, board voltage) and
   07.00 (`KTMP-MOM`, coolant temp) are known to exist in both clusters
   (confirmed via the KOMB87.PRG EDIABAS job list from earlier analysis,
   and via the owner's own hidden-menu documentation). Any rendering
   routine that draws a bordered/boxed indicator for those or for the gear
   letter is a good anchor to search for by *shape* (e.g. a function that
   draws a rectangle outline + text, likely called from a small table of
   "which slots get a box" flags) rather than by trying to diff everything.
11. **Do not attempt to flash a patched image back via the official job
    sequence** without first resolving the `AUTHENTISIERUNG`/
   `FLASH_SIGNATUR_PRUEFEN` challenge-response + signature check (see fact
   #the .ipo files above) — that's a separate, harder problem from
   understanding the code, and getting it wrong risks bricking a real
   cluster. Treat this whole effort as read-only reverse engineering until
   that's separately solved.

## Useful external references gathered during the investigation

- Fujitsu F2MC-16LX Programming Manual (CM44-00201-3E):
  https://bitsavers.trailing-edge.com/components/fujitsu/f2mc-16/F2MC-16LX/CM44-00201-3E_F2MC-LX_Programming_Manual.pdf
- Ghidra F2MC-16LX processor module (source of truth for opcode table):
  https://github.com/mehmooda/F2MC-16LX
- MB90F395HA datasheet: alldatasheet.com / alldatasheet.net (search
  "MB90F395HA")
- Community BMW K-CAN reverse engineering, relevant precedent for the
  "redirect a display slot" trick this whole project is ultimately in
  service of:
  - https://github.com/veikkos/e90-can-cluster (documents coolant-temp as
    "debug menu only" and oil-temp as "high trim only" -- matches this
    project's context closely)
  - https://github.com/ilicmiljan/open-can-controller (redirects an
    existing gauge slot to show coolant temp via KWP2000/K-CAN, for a
    stand-alone cluster -- same trick, different implementation)
  - "Arduino-Tacho Gang" Discord community mentioned in veikkos's README --
    worth asking there if stuck, they may already know the box/no-box
    mechanism.

---

## 2026-10-08: graphics engine — 4 bits/pixel confirmed, row width is only an upper bound

Investigated whether the screen resolution can be computed from firmware (rather
than just eyeballing LOW/HIGH). Found and traced the call chain from the frame
transfer (`0xFDBE94`) down into the low-level blitter `0xFED9D3`.

**Confirmed by disassembly:**
* The display is **4 bits per pixel** (16 brightness levels) — function
  `0xFEE3F9` unconditionally returns the constant `4`, which is used as bpp in
  the blitter. This explains why the digits look "smooth" in real cluster
  photos — it is genuine hardware grayscale anti-aliasing, not a camera
  artifact.
* Row width is clipped by the constant **80 bytes/row = 160 addressable 4-bit
  pixels** (`0x50 * (8/4bpp)`) before calling the blitter.

**NOT confirmed:** 160 is the addressing ceiling, not necessarily the visible
screen width; height was not found by the same method; the outermost
"whole-screen" clip-rect is initialized as unbounded (`0..0xFFFF`) in the init
code found so far — the real screen dimensions are set later in the LCD
controller init code, which has not yet been located.

Full breakdown with addresses: `docs/research/ANALYSIS_NOTES.md`, section
"2026-10-08: graphics engine reconnaissance".

## 2026-10-08 (continued): chasing the reset vector — dead end, but found the real interrupt table and a lead to the widget table

Tried to trace all the way back to the very start (the reset vector) to find the
literal LCD initialization. Found the MCU's real interrupt vector table at
`0xFFBF00-0xFFBFFF` (64 entries, F2MC-16LX, with the standard
`LINK/INC[0x242C]/CALLP/DEC[0x242C]/UNLINK/RETI` wrapper on real handlers) —
this had NOT been documented previously. However, the real reset vector in this
`.0pa` lies in an erased (`0xFF`) region — either it lives in another file/bank,
or the MCU switches the vector table base at runtime. It is not possible to
trace forward from the "very beginning" using this file.

Side findings (both new, neither confirms screen resolution):
* A third field `[0x293C]=0x9C54` next to the already-known unbounded clip-rect
  `[0x2934]/[0x2938]` — purpose unknown; the numbers (156/84) do not match
  anything already known convincingly.
* Code that looked like indexing into a widget descriptor table based at
  `0x48B2` (multiplying an index by an entry size) — but that is a RAM
  address, not flash, meaning the table itself is populated at runtime from
  somewhere in ROM, and the copy code was not found.

Screen resolution (both width AND height) is still **not found**. The most
promising unexhausted lead is the code that populates the table at `0x48B2`: its
ROM source most likely holds literal widget dimensions, including screen bounds.
Full details: `docs/research/ANALYSIS_NOTES.md`, section "2026-10-08
(continued)".

## 2026-10-08 (further continuation): chasing table `0x48B2` — dead end, moved to `0x2A3A`, also a RAM wall

Dug in and found that `0x48B2` from the previous entry was a **mistake**: it is
a one-off unrelated variable (single reference in the entire firmware), not a
table — the nearby `MULUW` actually operates on a different pointer. Explicitly
corrected in `ANALYSIS_NOTES.md` so the error does not carry forward.

Found a real candidate instead: function `0xFDDFAE` (window rectangle combinator)
— **the most frequently called graphics primitive in the firmware, 192 call
sites**. Its third argument (pointer to a widget descriptor) is fetched from a
RAM pointer table based at `0x2A3A` (adjacent slots `0x2A3C`, `0x2A74`, etc. —
apparently one slot per screen type / BC mode), either via index variable
`[0x15B2]` or via a hardcoded slot (for the D/M/S gear drawer — slot #7).

Hit the same wall as with the reset vector: `0x2A3A` is definitely RAM, yet
**nowhere in ROM is there a direct write to it** (not by word, not by byte, and
not via loading into a register followed by a store) — meaning the table is
populated by a single bulk `.data` copy from flash to RAM at startup (typical
C runtime), not entry-by-entry, so its ROM source cannot be located by a raw
search for individual addresses. Also verified that it is NOT part of the
vehicle's EEPROM coding (descriptor table `0xF83912`, 36 blocks — format
decoded for the first time in this session; range `0x2A3A` does not fall into
any block) — screen resolution does not depend on per-car coding, which makes
sense, though it did not help locate the constant.

Checked a second, separate, smaller file `H01028K_0102FH.0ba` (~72 KB) — it
could have been a bootloader with the real reset vector. It was not: it contains
the same stripped-down program and the **exact same** (byte-for-byte) interrupt
vector table `0xFFBF50-0xFFBFF0` — the true `0xFFFFxx` reset vector region is
empty here too. A second independent source confirms the same dead end.

**Conclusion**: static disassembly of the available `.0pa`/`.0ba` files does
not seem able to reach the actual resolution numbers — it requires the startup
initialization code (`crt0`), which is simply absent from these files. Two
realistic paths forward: (1) **live RAM read via Boot ROM over UART** once the
soldering (`tools/fujitsu_uart_flasher/`) works — if the monitor supports
reading RAM as well as flash, the values at `0x2A3A` can be read straight off a
running cluster, giving a measurement instead of a guess; (2) obtain a full
flash image dumped directly with a programmer (not a calibration export from
WinKFP/SP-Daten) — both available files have the `0xFFFFxx` region equally
empty. Full details: `docs/research/ANALYSIS_NOTES.md`, section "2026-10-08
(further continuation)".

Also updated the LOW profile in the emulator (`tools/ui_simulator/index.html`):
ACC lamps are physically absent on LOW clusters (KOMBL2/BKOML2, confirmed by the
user on their own cluster) — the ACC canvas is now hidden in LOW mode; and
eliminated overlapping lines on the lower display in LOW (the bitmap font does
not shrink below 7px, so scaling coordinates proportionally left content
physically unable to fit) — lines now stack sequentially one below another
without overlap, at the cost of slightly clipping the odometer at the bottom in
LOW (there really is not enough room, not a layout bug). HIGH mode is
unaffected.

## 2026-10-11: UART flashing — found the cause of complete bootloader silence: wrong pins

The user soldered UART per `docs/hardware/FUJITSU_MB90F395_UART_PINOUT.md`
(then-current revision: `SIN0`/`SOT0` = Pin 7/5) and spent many hours live
debugging on a real board: verified and confirmed with a multimeter/probe — 5 V
level, TXD/RXD polarity (tried both), baud rate (4800-38400), sync byte (`0x00`
and `0x55`), GND, and all three mode pins (`MD0=5V`, `MD1=5V`, `MD2=0V right at
the chip leg`, not just a continuity check). The CPU never responded — only
the exact same stray `0x00` glitch on every power-up, independent of any of the
above (a clear sign of electrical noise rather than data).

The cause was not on the board, but in the documentation: `SIN0`/`SOT0` (Pin
7/5) are the **general-purpose UART0** pins from the generic MB90390 hardware
datasheet, whereas the **Boot ROM specifically on the MB90F395H listens on a
different, dedicated channel** — `SIN4`/`SOT4` (**Pin 52/54**), and additionally
requires **`P00` (Pin 93) pulled to +5V** and **`P01` (Pin 94) pulled to GND** —
which was completely missing from the previous revision of the document. Source:
the separate **Fujitsu "FLASH MCU Programmer for F2MC-16LX"** specification
("Serial data I/O pins and start pins" table, `MB90F395H` row,
bitsavers.mirrorservice.org), independently corroborated by a second source — a
screenshot from the **iProg** tool's pinout database (same `SIN4=52`,
`SOT4=54`).

`MD0`/`MD1`/`MD2`/`RST`/`GND` were ALL correct in the document from the very
start (pin numbers confirmed by two independent sources, actual soldering
confirmed with a probe) — the only mistake was the signal pin pair and the
missing `P00`/`P01`. The documentation (`FUJITSU_MB90F395_UART_PINOUT.md`,
`tools/fujitsu_uart_flasher/README.md`, `site/uart/index.html`) has been updated
to `SIN4`/`SOT4`/`P00`/`P01`. The SVG diagram
(`site/assets/img/uart-wiring.svg`) has not been redrawn yet — it is marked as
outdated directly in the docs and on the site. No live test result with the
corrected wiring has been received as of this writing — the user is resoldering.
## 2026-10-22: strategic pivot — live dump is not a blocker, working from `.0pa`; BC display mode dispatcher found

After a week of unsuccessful live UART debugging (see above), an independent
source (a drive2.ru article + a comment by `shdwlkr`) revealed that other custom
firmware implementers **also** dumped the chip via UART and it **matched** the
calibration `.0pa` from SP-Daten — meaning the `.0pa` files we already have in
`local-firmware/` without any UART are not a stripped-down calibration, but a
full copy of the flashed code. So a live dump is not mandatory to prepare a
patch — it is only needed to **write** back to the chip (a separate, later
task). Analysis continued statically using the already available `9213308A.0pa`
(DKOML2).

### BC display mode dispatcher — `0xFE979E`, confirmed by disassembly

Earlier in this file (section "Three questions closed", 2026-08-04), it was
established that the numeric BC display (speed/consumption/range) is drawn via a
separate path through `0xFE930E` -> `0xFE979E(mode, ..., &buffer)`, and that
modes 4 and 5 share a common code tail. We have now reached the dispatcher
itself:

```
0xFE979E: LINK 0x0A
  RW1 = mode (parameter, @RW3+0x04)
  CMP RW1, #3  -> BZ 0xFE97DE   ; mode 3 = range (table 0xF95572)
  CMP RW1, #1  -> BZ 0xFE9819
  CMP RW1, #2  -> JMP 0xFE9856
  CMP RW1, #5  -> JMP 0xFE98A9  ; mode 5 = speed
  CMP RW1, #4  -> JMP 0xFE9909  ; mode 4 = consumption (tail = 0xFE99A5,
                                 ;   byte-for-byte the same as mode 5)
  (otherwise, including 0)      -> JMP 0xFE996C  ; default/stub
```

**Occupied mode values: 1, 2, 3, 4, 5.** There are no free "gaps" inside 0–5 —
everything is taken. The dispatcher does not explicitly check `6` and above, so
**any value `RW1 >= 6` currently falls into the same default tail `0xFE996C` as
0** — meaning adding an `RW1 == 6` case would require only one new `CMP/JMP`
pair at the start of the dispatcher, with no risk of affecting already occupied
branches.

### Mode 5 (speed) tail template — blueprint for a new mode

```
0xFE98A9: MOVEA A, @RW3-0x09 -> PUSHW A -> CALLP [0xFCB7F6]  ; get raw value
          -> CALL 0xFE9C06                                   ; range sanitization
          -> ... (clamping 1..N, unit switching via [0x09FB]:6-7) ...
          -> ADDW/LSLW/ADDL 0xF95572 -> MOVL RL2,A -> table lookup
          -> result is passed on to common tail 0xFE99A5:
             CALLP [0xBADA] (via [0xF9]/ADB: trick) -- looks like the same
             itoa pipeline (0xFDC80D) documented earlier
```

This session did not re-trace the full chain "raw -> `-48` -> `0xFDC80D`
(itoa) -> `0xFDB9E0`/`0xFDBB85` (measure) -> `0xFDBC25` (fill background) ->
`0xFDB9F0` (center) -> `0xFDC0D1` (draw)" from end to end — it is already
documented in the "Three questions closed" section above; this dispatcher only
complements it at the level of "where the mode comes from and where it leads."

### Coolant temperature data source — already found (see above), just a reminder

`[0x413A]` (1 byte, `-48 = °C`, `0xFF` = no data), validity flag `[0x28B9]:0`.
No need to search further; everything on this side is ready.

### What has not been found yet — the only real blind spot

**Where the mode variable `RAM[0x0F4A]` is read/written** (this is what getter
`0xFC1ADD` returns, which is passed as an argument to `0xFE930E`/`0xFE979E`) —
i.e., the BC button code that cycles modes 1->2->3->4->5->1. Not found in this
session. That is the last piece needed for a practical patch: so the new mode 6
enters the button cycle rather than being reachable only programmatically.

Along the way, **neighboring getters** of the same kind (`0xFC1AE1`, `0xFC1AE5`,
`0xFC1AE9`, `0xFC1AED`) were found reading `[0x0F4C]`, `[0x0F48]`, `[0x0F42]`,
`[0x0F40]` — these look like separate mode variables for **other** display slots
(the upper/lower screen sectors mentioned in §12.1 of `BMW_KOMBI_PL2_RESEARCH.md`
as "Dual Sector Paging"). Not investigated in detail in this session.

### Practical patch plan (not implemented, plan only)

1. Find the BC button code that increments `[0x0F4A]` (or equivalent) —
   understand its range/wraparound and add `6` to the cycle.
2. In dispatcher `0xFE979E`, add `CMP RW1,#6 -> BZ new_handler` before the
   unconditional jump to default.
3. New handler (in the free "pocket" `0xFB9FF0-0xFBBFFF`, 8208 bytes) modeled
   on the mode 5 tail: read `[0x413A]`, check `[0x28B9]:0` and `0xFF` (no data),
   `SUBW A,0x0030`, then follow the same `0xFDC80D` -> measure -> fill -> draw
   path as the other modes.
4. Radiator/coolant icon next to the number — by analogy with what is already
   documented in §12.1 of the custom firmware architecture
   (`BMW_KOMBI_PL2_RESEARCH.md`), though the specific icon rendering code was not
   searched for in this session.

### BC button code found — and an important correction to the plan

Found the mode setters (a family of functions at `0xFC1BA8` and neighbors spaced
~33 bytes apart, one per slot: `0xFC1BA8`→`[0x0F4A]`, `0xFC1BC9`→`[0x0F4C]`,
`0xFC1BEA`→`[0x0F48]`, `0xFC1C0F`→`[0x0F42]`, `0xFC1C34`→`[0x0F54]`) — each
takes an explicit mode value as a parameter, checks busy state (`[0x0F38]:0`,
otherwise returns error code `0x80`), and writes either to the shadow buffer
(`[0x0F72]!=0`) or to the live mode variable.

Found who calls them with a computed value — `0xFE91E2` (next to the already
known dispatcher `0xFE979E`):

```
0xFE91E4: CALLP [0xFC1ADD]        ; read current mode [0x0F4A]
0xFE91E9: CMP A,#4 -> BNZ next    ; triggers only if current mode == 4
0xFE91ED: CALLP [0xFAD7B3]; NEGW A; BNZ next  ; extra condition (not analyzed)
0xFE91F4: A = current + 1
0xFE91F8: RW5 = 6
0xFE91FE: DIVW A,RW4              ; (current+1) DIV 6, remainder in RW4
0xFE9200: new_value = (current+1) MOD 6
0xFE9203: CALLP [0xFC1BA8](new_value)
```

Further down (`0xFE9208`) is the **exact same block**, except with condition
`CMP A,#5` and a different extra check (`0xFAD7D9`) — meaning each "problematic"
mode value (4, 5, possibly others) has its own block using the same formula
`(X+1) MOD 6`.

### ⚠️ Correction: cycle modulus is `6`, not `5`. Mode range is `0..5`, not `1..5`

Earlier (based on dispatcher `0xFE979E` explicitly handling only `1,2,3,4,5`), I
assumed a `1..5` range and a free "sixth" slot. That is **not quite right**: the
cycling loop is hardcoded modulo **6** (values `0,1,2,3,4,5`), not `5`. `0` is
not an "invalid" value, it is a full-fledged sixth cycle entry (just the default
"blank/stub" screen in `0xFE979E`). The dispatcher physically **can** accept `6`
without crashing (it falls into the same default as `0`), but **the button will
never cycle there** because the increment arithmetic is hardcoded modulo 6.

**Because of this, adding a seventh full-fledged entry (`MOD 7`) is a more
invasive edit** than it seemed: you have to find and patch the constant `6` in
ALL similar blocks (at least two in this function alone, and there are probably
mirror functions with the same formula for slots
`0x0F4C`/`0x0F48`/`0x0F42`/`0x0F54` elsewhere), and missing even one spot will
cause desynchronization (the button will sometimes "skip over" the new entry).

### Safer alternative — reuse existing slot `0`

Slot `0` already exists in the cycle, and its handler is that very default/stub
`0xFE996C` in `0xFE979E`. If it truly is a "blank screen" (and not something
meaningful), **replacing the handler for value `0` with coolant temperature
output** requires no changes to the cycle modulus at all: just add
`CMP RW1,#0 -> BZ new_handler` BEFORE the unconditional `JMP 0xFE996C` in the
dispatcher (or simply redirect the jump target itself if `0` leads nowhere else
besides default) — a one-line, low-risk edit.

**Not verified in this session what mode `0` actually displays** on a real
cluster — we need either to check on a live car (cycle the BC button and note
what appears in each of the 6 positions) or disassemble `0xFE996C` in detail.
Also briefly glanced at modes 1 and 2 (`0xFE9819`, `0xFE9856`) — both are
structurally similar to the already analyzed 3/4/5 (their own `CALLP` getter +
formatting tail), but I did not identify what exactly they display.

### Practical patch plan — updated

1. **First find out what mode 0 shows** (and, if possible, 1 and 2) on a real
   cluster — whether it is safe to replace depends on this.
2. If `0` is an empty stub: replace its handler in `0xFE979E` with the new
   coolant temperature code. This requires no changes to the `MOD 6` arithmetic
   at all.
3. If all 6 entries are meaningful: then follow the old plan (add a real 7th
   mode), but make sure to find and patch **every** occurrence of the constant
   `6` in similar increment blocks, not just the two found at
   `0xFE91E2`/`0xFE9208`.
4. The handler itself (new or replacing `0`) follows the mode 5 template: read
   `[0x413A]`, check `[0x28B9]:0` and `0xFF`, `SUBW A,0x0030`, then `0xFDC80D`
   → measure → fill → draw.

### Confirmed by owner (from memory, without a live cluster): slot `0` is empty

"At the bottom of the screen it starts out kind of blank, and then you can cycle
through remaining range, average consumption, etc." — that is exactly the
sequence `0 (blank) → 3 (range) → 4 (consumption) → 5 (speed)` already
established by disassembly. Confirms: slot `0` is safe to replace.

### Exact comparison semantics in the dispatcher — verified against local ISA copy (Ghidra sleigh, `F2MC.slaspec`)

To avoid guessing by analogy, I checked what `MOVN A,#N` + `CMPW A` actually do
as a pair (it is not "overwrite A and compare it with itself," as it might have
looked):

```
:MOVN A, imm   { AH = AL; AL = imm; }         ; SHIFT: old AL moves into AH
:CMPW A        { flags = compare(AH - AL); }   ; compares AH (old) with AL (imm)
```

So `MOVW A,RW1` / `MOVN A,#3` / `CMPW A` / `BZ ...` is literally
`if (RW1 == 3) goto ...`, just as assumed. The semantics of dispatcher
`0xFE979E` are confirmed exactly, not by analogy.

### Minimal patch — redirect the jump, not a new branch

The last instruction of the dispatcher before the default handler body:

```
0xFE97DB: 62 6C 99    JMP 0xFE996C   ; 3 bytes, unconditional jump
```

This instruction is the only place `RW1==0` lands (and in general any value not
matching 1/2/3/4/5, though with the `MOD 6` cycle that is practically only
`0`). **The patch is replacing 2 address bytes** in this very instruction:
`6C 99` (address `0xFE996C`) → address of the new handler in the free "pocket"
(`0xFB9FF0-0xFBBFFF`). No new instructions need to be added to the dispatcher at
all — the existing `JMP` simply starts going somewhere else. Lowest possible
risk at the patch site (one 16-bit address inside an already existing
instruction); all the complexity is in writing the new handler itself (following
the mode 5 template, see above), which has not been encoded yet.

### What remains for a ready patch

1. **Write the bytecode for the new handler** following the mode 5 template —
   this has not been done yet; only the structure is described at the "what it
   must call" level. Need to select the exact opcodes (using the same
   `F2MC.slaspec` to verify) and place it in the free pocket.
2. **Build a radiator/coolant icon** (if needed) — the project already has
   `ICON_COOLANT` in the emulator (`tools/ui_simulator/index.html`), but that is
   a reconstruction from a photo, not from ROM — for the firmware we need our
   own icon bytecode or a decision to skip it in the first iteration.
3. **Method for writing the patch to the chip** — a separate, still unsolved
   question (see the UART section above; reading hasn't worked yet, let alone
   writing).

### Analysis of mode 3 (range) as a template — better than mode 5 for temperature

Mode 3 renders an **integer** ("315 km", no fractional part) — closer to what
is needed for temperature ("92°C") than modes 5/4, which have a `.0` fractional
part. Disassembled completely:

```
0xFE97DE: MOVEA A, @RW3-0x09 -> PUSHW -> CALLP [0xFCAFC5] -> POPW AH
          -> MOVW @RW3+0xFE, A          ; get raw range value
0xFE97E9: MOVEA A, @RW3-0x02 -> PUSHW -> CALL 0xFE9B60 -> POPW AH
                                          ; sanitization/clamping (0xFE9B60 itself
                                          ;   not completely analyzed)
0xFE97F1: clamp(@RW3-0x09, max=3)        ; clamp local variable
0xFE97FC: index = @RW3-0x09 (0..3)
          table_lookup(0xF95572 + index*2) -> value
0xFE980E: write value to the address from @RW3+0x08
0xFE9812: MOVN A,#4 -> MOVW @ADB:RW2, A  ; format code = 4 (integer)
0xFE9816: JMP 0xFE99A5                   ; common drawing tail
```

### ★ Clarification: `@RW3+0x08` and `@RW3+0x0A` (aka RW2) are OUTPUT pointers, not input values

Checked caller `0xFE930E`: it pushes not values onto the stack, but **addresses
of its own local variables** using `MOVEA` (move effective address, not a read!):

```
0xFE931B: MOVEA A, @RW3-0x02 -> PUSHW A   ; address of local -0x02 (this becomes
                                           ;   @RW3+0x0A / RW2 in the dispatcher)
0xFE931F: MOVEA A, @RW3-0x04 -> PUSHW A   ; address of local -0x04 (this becomes
                                           ;   @RW3+0x08 in the dispatcher)
```

So the dispatcher (`0xFE979E`) and mode handlers **write the result back through
these pointers into caller `0xFE930E`'s frame** — a classic pointer "out-parameter"
pattern, not reading input data. This clears up the earlier ambiguity about the
origin of `@RW3-0x09`/`@RW3-0x02`/`@RW3+0x08`.

### ⚠️ DRAFT coolant temperature handler — NOT assembled, NOT tested, mnemonics only

**This is a mnemonic-level sketch for further verification, not flash-ready
bytecode.** Clones the structure of mode 3, with the data source swapped to the
already found `[0x413A]`/`[0x28B9]:0`:

```asm
; New handler, replaces the current target of JMP 0xFE97DB (was 0xFE996C)
; Inherited frame from dispatcher 0xFE979E: RW0=buffer, RW2=pointer to
; format code (@RW3+0x0A), @RW3+0x08 = second output pointer
;
coolant_temp_handler:
    BBC   [0x28B9]:0, .no_data      ; signal validity flag
    MOV   A, [0x413A]               ; raw value
    CBNE  A, 0xFF, .have_data       ; 0xFF = "no data"
.no_data:
    ; TODO: what to draw when there is no data -- by analogy with
    ;   existing code 0xF9D1D3 (RW2=1, "no data" flag),
    ;   it has not been determined how this looks on screen for THIS pipeline
    ;   (BC display), only for the needle. Needs a separate check.
    BRA   .common
.have_data:
    MOV   A, [0x413A]
    SUBW  A, 0x0030                 ; -48 -> degrees Celsius
    MOVW  @RW3+0xFE, A              ; by analogy with mode 3 (stores
                                     ;   the "raw"/intermediate value)
.common:
    ; TODO: unclear whether calling 0xFE9B60 (sanitization/clamping) is needed
    ;   for temperature -- mode 3 explicitly has it, but it is unknown whether
    ;   it is required for the formatting pipeline or specific to range
    ;   (e.g., clamping to tank/unit-table range)
    MOVN  A, #4
    DTB:
    MOVW  @ADB:RW2, A                ; format code = 4 (integer, modeled
                                      ;   on mode 3)
    JMP   0xFE99A5                   ; common drawing tail
```

**Open questions not closed in this session** (needed before this can be
encoded into bytes, let alone flashed):
1. **Is calling `0xFE9B60`** (sanitization) needed for temperature, and what
   does it actually do — not analyzed.
2. **What does `MOVW @RW3+0x08,A` mean** in mode 3 (step `0xFE980E`, omitted in
   the draft) — second output slot, not identified.
3. **No-data behavior** (`0xFF`) for THIS pipeline (BC display) has not been
   traced — only for the needle (`0xF9CF7E`).
4. **Table `0xF95572`** is used by both mode 3 and mode 5 (saw both with the
   same `ADDL A, 0x00F95572`) — unclear whether it is required for the "integer"
   format or specific to range/speed (km/miles units) and possibly unnecessary
   for temperature at all.
5. Radiator icon — not examined in this session.

Given the number of open questions, the next practical step is not encoding into
bytes, but **pinning down items 1–4** with the same method (disassembling
`0xFE9B60`, `0xF95572` as a data table, and finding out what happens on
`RW0=0`/error in tail `0xFE99A5`).

### Draft questions #1 and #3 closed — with evidence, not assumptions

**#1: is calling `0xFE9B60` needed? — NO, confirmed.** Disassembled the function
itself (this session): it fetches the unit code via `CALLP [0xFC1ACD]` (0–3) and
clamps the value to a DIFFERENT range for each code (0: max `0x18B`=395; 1:
`0x46-0x3E7`=70–999; 2: `0x3C-0x3E7`=60–999; 3: appears to be
`0x19-0x3E7`=25–999). This matches exactly an existing entry in this same file
(section "⚠️ Correction: 0xFE9B60/0xFE9C06 are NOT formatters, but range
sanitization", 2026-08-04), which independently reached the same conclusion: the
function is a bounds dispatcher **by fuel consumption unit** (L/100km vs various
mpg variants), not a general-purpose utility. **No need to call it for
temperature** — the physical meaning of the clamping (consumption units) does
not apply.

**#3: "no data" behavior — found.** In `0xFE930E` (the caller), there is an
explicit check: if the local result slot (`@RW3+0xFE`) equals the sentinel value
`0xFFFF`, the code jumps to `0xFE93EA`, which **immediately calls background
fill (`0xFDBC25`) and jumps to rendering, skipping text formatting**. So "no
data" in this pipeline = a blank filled block, with no error text or dashes.
**Practical takeaway**: if `[0x413A]==0xFF` or flag `[0x28B9]:0` is cleared, it
is enough for the handler to write `0xFFFF` into the same result slot
(`@RW3+0xFE`), and nothing else special needs to be done — the existing
mechanism will draw the blank block on its own.
### Question #4 (table `0xF95572`) — partially clarified, but not fully closed

Dump of the first 8 words of the table: `2, 3, 4, 5, 0, 1, 9, 10`. These are **small
integers**, not addresses/pointers (too small for a 16/24-bit
address in this firmware). Mode 3 takes elements `0..3` (`2,3,4,5`) by
a clamped index, mode 5 takes another index range with a `+6` offset
(`9, 10` and, apparently, further). The value from the table is written via
output pointer `@RW3+0x08` — separately from format code `4`,
written via `RW2`.

**What is NOT clarified and must not be treated as established**: what exactly
the receiver of this value does further along the `0xFE99A5` tail — whether it
affects format (number of digits/precision) only for fractional modes
(4/5), or is required for any mode, including integer (like
mode 3). Did not trace deeper in this session.

**Practical recommendation, explicitly marked as CAUTIOUS, not
proven**: since mode 3 (integer, our main template) still
writes some value via `@RW3+0x08` (in its case —
one of `2,3,4,5` by index), the draft coolant handler should do
the same — write something there instead of leaving
that cell's state unclear. Exactly which number is not established;
the safest option is to copy mode 3's exact behavior in full
(including the clamp on `[0xFC1ACD]`→table), rather than trying to guess
the "right" number for temperature, since the physical meaning of the table for
temperature is not defined. This is a conservative choice: copy
behavior 1-to-1 rather than invent it.

### Updated draft (replaces the previous one)

```asm
coolant_temp_handler:
    BBC   [0x28B9]:0, .no_data      ; validity flag -- CONFIRMED
    MOV   A, [0x413A]
    CBNE  A, 0xFF, .have_data       ; 0xFF = "no data" -- CONFIRMED
.no_data:
    MOVW  @RW3+0xFE, 0xFFFF         ; "no data" sentinel -- CONFIRMED
    BRA   .common
.have_data:
    MOV   A, [0x413A]
    SUBW  A, 0x0030                 ; -48 -> °C -- CONFIRMED (formula from DBC)
    MOVW  @RW3+0xFE, A
.common:
    ; Do NOT call 0xFE9B60 -- CONFIRMED as consumption-specific
    ; @RW3+0x08: what exactly to write -- NOT CLARIFIED, see above.
    ;   Temporarily: copy mode 3 behavior in full (clamp on
    ;   [0xFC1ACD] + table 0xF95572[0..3]) instead of a separate value.
    MOVN  A, #4
    DTB:
    MOVW  @ADB:RW2, A                ; format code = 4 -- modeled on mode 3,
                                      ;   not independently verified what EXACTLY
                                      ;   "4" means
    JMP   0xFE99A5                   ; shared tail -- CONFIRMED (shared across
                                      ;   modes 0/3/4/5)
```

### What actually remains (narrowed from 5 items to 2)

1. **Walk the `0xFE99A5` tail to the end**, to see how exactly
   the value from `@RW3+0x08` is used — that is the only thing separating
   "a draft copied almost verbatim from mode 3" from "a draft with a
   clear rationale for every line".
2. Radiator icon — still not examined.

Format code "4" and the shared tail `0xFE99A5` — after closing #1 and #3,
this is, in fact, the only genuinely unclear spot in the entire draft.

### ⚠️ CORRECTION to previous draft — reached the end of the `0xFE99A5` tail, found two real bugs

Fully disassembled `0xFE99A5` through `RET` (0xFE9A4D). This **changes
the plan**, rather than just supplementing it — below it is explicitly noted what was
incorrectly assumed earlier.

**What the tail actually does:**

```
0xFE99A5: if (@RW3-0x0A != 0) -> write 0xFFFF via both @RW3+0x08
          and RW2, return.            ; rare early error exit,
                                       ;   used by neither mode 3
                                       ;   nor mode 5 normally -- leave
                                       ;   untouched at 0 (default)
0xFE99BD: A = @RW3+0xFE
          if A != 0xFFFE -> 0xFE9A00  ; <<< REAL "no data" sentinel
                                       ;   for THIS tail -- it is 0xFFFE,
                                       ;   NOT 0xFFFF!
          ; (A == 0xFFFE): by RW1 (mode) select a word from
          ;   [0x95BE]/[0x95C0]/[0x95C2] and call CALLP[0xFCF66E]
          ;   (buffer, word) -- looks like "draw only the unit
          ;   without a number", not "leave blank"
0xFE9A00: (normal path, data present)
          A = @RW3+0xFE / 10 (DIVUW)          ; <<< INTEGER PART = value/10
          CALLP [0xFDC80D](A)                  ; itoa() of integer part
          RW1 = result (length/position)
          if (@RW3+0xFC != 1) -> exit         ; <<< REAL "decimal point
                                                 ;   needed" flag -- it is
                                                 ;   @RW3+0xFC, NOT the value
                                                 ;   I previously wrote
                                                 ;   via RW2!
          ; (== 1): append '.' and one character (value % 10) + '\0'
```

**Two facts I previously stated incorrectly in the draft (unintentionally,
but in reality they were unverified assumptions passed off
as conclusions) — correcting explicitly, not silently:**

1. **The "no data" sentinel for THIS tail is `0xFFFE`, not `0xFFFF`.**
   `0xFFFF` is a DIFFERENT, earlier sentinel in the caller
   `0xFE930E` (check of the text-measurement result before entering this
   tail) — I confused two different places in the same pipeline. The draft
   must write `0xFFFE`.

2. **"Format code 4", which I wrote via RW2 — does NOT control the decimal point.**
   The real decimal-point flag is **`@RW3+0xFC`** (a local variable of
   `0xFE979E` itself, initialized to `1` on entry to the dispatcher — i.e.,
   **the decimal point is added by default**, if nothing is changed).
   **Mode 1 is the only one found that explicitly sets `@RW3+0xFC=2`**
   (I saw this back during the first analysis of mode 1, didn't attach significance to it) —
   meaning **mode 1, not mode 3, is the true "integer without
   decimal point" template**. I mistakenly treated mode 3 as that template without checking
   whether it touches `@RW3+0xFC` — it doesn't, so mode 3
   **HAS a decimal point BY DEFAULT** (contrary to my previous assumption
   "315 km without fractional part" — that assumption was FROM THE SUMMARY
   of a previous session, not re-verified with the disassembler in this one, and apparently
   was inaccurate or referred not to text format, but to something
   else).

3. **Important consequence not accounted for at all before**: the integer
   part is always computed as `@RW3+0xFE / 10` — i.e., **the stored
   value must be pre-multiplied by 10**, even if no decimal point
   is appended later (mode 1). If you put a bare "92" there (without ×10),
   the screen will show "9" — a 10× error. Previously the draft had no
   such multiplication at all.

### Revised draft (replaces both previous ones)

```asm
coolant_temp_handler:
    BBC   [0x28B9]:0, .no_data      ; validity flag -- CONFIRMED
    MOV   A, [0x413A]
    CBNE  A, 0xFF, .have_data       ; 0xFF = "no data" -- CONFIRMED
.no_data:
    MOVW  @RW3+0xFE, 0xFFFE         ; "no data" sentinel -- FIXED
                                     ;   (was 0xFFFF, incorrect)
    BRA   .common
.have_data:
    MOV   A, [0x413A]
    SUBW  A, 0x0030                 ; -48 -> °C -- CONFIRMED (DBC formula)
    MOVN  A, #10                    ; ×10 -- ADDED, previously missing:
    MULUW A                         ;   tail divides by 10 for integer part
    MOVW  @RW3+0xFE, A
.common:
    MOVN  A, #2                     ; @RW3+0xFC = 2 -- ADDED: suppress
    MOVW  @RW3+0xFC, A              ;   decimal point (modeled on mode 1,
                                     ;   not mode 3 -- see correction above)
    ; Do NOT call 0xFE9B60 -- confirmed earlier, consumption-specific
    ; @RW3+0x08 / RW2 (mode 3's "format code 4") -- per new data do NOT
    ;   participate in tail 0xFE99A5 on the normal path; possibly needed
    ;   by something OUTSIDE this tail (not traced) -- leaving unwritten,
    ;   lower risk than writing there blindly
    JMP   0xFE99A5                  ; shared tail -- CONFIRMED, walked
                                     ;   all the way to RET
```

### Question status — updated

1. ~~Is `0xFE9B60` needed~~ — closed, not needed.
2. ~~`@RW3+0x08`~~ — turned out not to be a "precision format", but something
   outside the main path of tail `0xFE99A5`; leaving untouched in the draft,
   non-blocking (see above).
3. ~~"No data" behavior~~ — closed, but **corrected** (sentinel
   `0xFFFE`, not an empty block, rather the unit text via
   `CALLP[0xFCF66E]`).
4. **Which exact mode (RW1) is inherited** for selecting the
   `[0x95BE]/[0x95C0]/[0x95C2]` table in the "no data" branch — our handler
   enters the tail with whatever RW1 was set on entry to the dispatcher (i.e., `0`,
   since we are replacing the default branch) — that is not in the explicit
   `case` list, so it falls into `default` (`[0x95C2]`). Not determined what
   string is there or whether it is appropriate for temperature. Not critical for the first
   version (the "no data" branch triggers rarely), but worth checking
   later.
5. Radiator icon — still not examined.

Lesson learned for this same session: the question "what does `@RW3+0x08` do"
from the previous entry was closed prematurely (assumed "format code,
looks like precision") without walking the tail to the end — that is precisely why
this time I walked `0xFE99A5` completely instead of stopping at the first plausible
place.

### Closed the last two items

**`@RW3+0x08`/`RW2` — confirmed unimportant for our chain.**
Checked the body of `0xFE930E` for ~260 instructions after `CALL 0xFE979E` —
not a single read of `@RW3-0x02`/`@RW3-0x04` (those same locals whose
addresses were passed as output pointers). `0xFE930E` gets its
result only through the text buffer (`@RW3-0x1A`) and its own separate
return-code check (`NEGW A; BZ`). So for THIS specific
call chain (our case), those pointers are dead weight and can
legitimately be left unwritten. (Caution: this is confirmed for
the call SPECIFICALLY from `0xFE930E` — `0xFE979E` may have other
callers that read these fields, but we only care about the
BC display path, and that is `0xFE930E`.)

**Icon — reconsidered, most likely not needed at all.** All already-
analyzed modes of this same slot (1,2,3,4,5 — whatever they physically
display) draw **text only**, with no icon — none of the
disassembled handlers have calls resembling
icon rendering (unlike the UPPER sector pipeline, which has `ICON_OIL`-
like rendering, see §12.1 `BMW_KOMBI_PL2_RESEARCH.md`). Since the new
item is being added to THAT SAME lower slot — by analogy with the existing
behavior of this slot, an icon is most likely not needed and not
expected by the format of this particular display. Not absolute
proof (did not find an explicit "no icons are drawn here" statement
in code), but consistent with everything already analyzed in this slot.

### Summary: handler draft — all items closed or reasonably dropped

| # | Question | Status |
|---|---|---|
| 1 | Is `0xFE9B60` needed | ✅ No, confirmed (consumption-specific) |
| 2 | `@RW3+0x08`/`RW2` | ✅ Unused in our chain, confirmed |
| 3 | "No data" behavior | ✅ Sentinel `0xFFFE`, confirmed (with correction) |
| 4 | Table `0xF95572` | — Dropped: not needed, since we use mode 1's template, not mode 3's |
| 5 | Icon | ✅ Most likely not needed (consistent with the other modes of the slot) |

The draft in the "⚠️ CORRECTION to previous draft" section above is
the current version; no open questions remain about the logic of the
handler itself. What actually remains before a finished patch:
1. Translate the mnemonics into exact opcode bytes (manual encoding against
   `F2MC.slaspec`/opcode table in `f2mc_disasm.py` — not done).
2. Find a spot in the free "pocket" and a way to actually write the bytes
   into firmware (which itself runs into the unresolved
   UART problem, see section above).
3. **None of this has been verified by execution** — there is neither an F2MC-16LX
   instruction-set emulator nor a simulator in the project. The entire plan is a
   logical deduction from reading disassembled code, not
   confirmed by running it. Before actually flashing a physical cluster,
   it is critical to understand this.

### ⚠️ CRITICAL CORRECTION to the patch plan: `JMP` cannot jump across banks

While translating the draft to bytes, a problem surfaced that makes
the "change 2 address bytes" plan from an earlier entry **incorrect**.

Checked against `F2MC.slaspec`:
```
pcaddr16: addr is aaddr16 [addr = inst_start & 0xff0000 | aaddr16;]
:JMP pcaddr16 is opcode=0x62; pcaddr16 { goto pcaddr16; }
```
The high byte of the address (the bank) is taken **not from the encoded bytes
of the instruction, but equals the bank of the `JMP` instruction itself**. That is, `JMP`
(3 bytes: `62 + 2-byte address`) can physically jump only
**within its own bank** (here — `0xFE`). The documented free
"pocket" (`0xFB9FF0-0xFBBFFF`) is in a **different bank** (`0xFB`). A direct
`JMP` from the dispatcher (bank `0xFE`) cannot reach there — with any
2-byte address.

Checked whether there is free space in bank `0xFE` itself (which `JMP` could
reach without issue): **not a single run of 4+ bytes of
`0xFF` was found** in the entire bank (0xFE0000-0xFEFFFF) — the bank is completely full, not a
single byte for a trampoline.

### Revised plan: leave `JMP` untouched, overwrite the start of `0xFE996C`

Checked (by raw bytes, accounting for the fact that `JMP`/`CALL` encode
only the lower 16 bits, with the bank taken from the instruction's own address): **there is
exactly one reference to address `0xFE996C`** in the entire firmware — that very `JMP` from the
dispatcher (`0xFE97DB`). So it is safe to **leave `JMP` untouched**
(`0xFE97DB` stays as is, still pointing to `0xFE996C`), and
instead **overwrite the first 4 bytes of function `0xFE996C` ITSELF** with a
far jump:

```
0xFE996C: 63 <address of new handler in bank 0xFB, 3 bytes LE>   ; JMPP
```

`JMPP` (opcode `0x63`, 4 bytes: opcode + full 24-bit address) can
jump across banks, unlike `JMP`. This is NOT `CALL`/`CALLP` —
important: the entire dispatch chain is built with `JMP`s without return
(the return address is pushed onto the stack only once, at the very beginning, in
`0xFE930E` on `CALL 0xFE979E`), so inserting `CALLP` in the middle
is not allowed — it would corrupt the stack and the final `RET` in tail `0xFE99A5` would return
to the wrong place. `JMPP`, like `JMP`, does not touch the stack — safe.

For the same reason, our handler **at its end must also
use `JMPP`, not `JMP`**, to return from bank `0xFB`
back to bank `0xFE` at `0xFE99A5` (`JMP` would not reach there).

### Final handler bytes (handler address: `0xFB9FF0`, start of free pocket)

Every line has been double-checked against real bytes in the firmware, not only
against the spec (except `JMPP`, confirmed only by spec +
analogy with `CALLP`, which has an identical address format — I did not find a direct
example of `JMPP` with clear context):

| Address | Bytes | Mnemonic | Verification source |
|---|---|---|---|
| `FB9FF0` | `6C 98 B9 28 06` | `BBC [0x28B9]:0, FB9FFB` | cross-checked with `F9D1B9` (`6c 98 b9 28 23`) |
| `FB9FF5` | `52 3A 41` | `MOV A,[0x413A]` | cross-checked with `F9D1BE` (`52 3a 41`) |
| `FB9FF8` | `2A FF 07` | `CBNE A,0xFF, FBA002` | cross-checked with `F9D1D0` (`2a ff 02`) |
| `FB9FFB` | `4A FE FF` | `MOVW A,0xFFFE` | cross-checked with `FE9367` (`4a 2e 9d`, same format) |
| `FB9FFE` | `CB FE` | `MOVW @RW3+0xFE,A` | cross-checked directly (`cbfe` appears in dispatcher) |
| `FBA000` | `60 0A` | `BRA FBA00C` | format `60+rel`, appears everywhere |
| `FBA002` | `52 3A 41` | `MOV A,[0x413A]` | same as above |
| `FBA005` | `39 30 00` | `SUBW A,0x0030` | cross-checked with `F9D1C1` (`39 30 00`, byte-for-byte) |
| `FBA008` | `DA` | `MOVN A,#10` | cross-checked with `FE9A02` (`da`) |
| `FBA009` | `2F` | `MULUW A` | confirmed by semantics in `F2MC.slaspec` |
| `FBA00A` | `CB FE` | `MOVW @RW3+0xFE,A` | same as above |
| `FBA00C` | `D2` | `MOVN A,#2` | cross-checked with `FE9837` (`d2`) |
| `FBA00D` | `CB FC` | `MOVW @RW3+0xFC,A` | format `CB+d8`, same pattern |
| `FBA00F` | `63 A5 99 FE` | `JMPP 0xFE99A5` | per spec + `CALLP` format |

Dispatcher patch (separately, in bank `0xFE`, affects only
`0xFE996C`, leaves `0xFE97DB` untouched):

| Address | Was | Becomes |
|---|---|---|
| `FE996C` | (start of old "empty" handler) | `63 F0 9F FB` (`JMPP 0xFB9FF0`) |

Total: **4 bytes of patch in bank `0xFE`** (overwrite the old start of
`0xFE996C`; the rest of that old function's body becomes dead
code, which is fine — nothing references it anymore) + **35 bytes
of new code in the free pocket** of bank `0xFB` (out of 8208 available).

### Status: for the first time, the entire path from idea to concrete bytes is closed

This is the first point in this session where the patch plan is not pseudocode and not
mnemonics "for later verification", but concrete bytes at concrete
addresses, every instruction of which is either cross-checked directly against real
firmware bytecode or justified by the spec. What remains
unconfirmed by execution (see previous item about the lack of an
emulator) and the unresolved issue of writing to the chip (UART).

### ★ Patch verified by execution for the first time (not just reading)

Wrote `tools/re/f2mc_mini_emu.py` — not a full CPU emulator, just an
interpreter for only the ~10 opcodes that appear in this specific
handler, with semantics from `F2MC.slaspec`. Ran it on the exact bytes
of the handler (see table above) with six scenarios: normal value
(raw=0x74 → 680 = 68°C×10), both "no data" paths (validity flag
cleared; valid flag, but raw=0xFF), and range boundaries (0°C, −48°C
minimum, 152°C). **All six produce the expected result** in
`mem[@RW3+0xFE]`, the correct decimal-point suppression flag `mem[@RW3+0xFC]=2`, and
PC lands cleanly on `0xFE99A5` (the `JMPP` target).

Along the way, the interpreter caught a real bug — not in the patch itself, but in the
verification code: the `d8` offset in `@RW3+d8` addressing is **signed**
(`F2MC.slaspec`: `d8 = (0,7) signed;`), meaning `@RW3+0xFE` actually
means `RW3−2`, not `RW3+254`. The first version of the test computed the
address as unsigned and compared the wrong memory cell. That is exactly
why it was worth writing the interpreter — such a bug is easy to miss
when reading a disassembly listing by eye, whereas on execution it
shows up immediately.

**What this proves and what it does not:** confirms that the bytes do exactly
what the mnemonics describe, and that arithmetic and branches are correct. **Does not
confirm** operation against the real memory/registers of the actual chip
(no IO-region model, no real call stack, `RW3` is an arbitrarily
chosen number) and does not verify integration with the rest of the firmware (how
`0xFE930E` and `0xFE99A5` behave after `JMPP` — beyond the
loaded fragment the interpreter does not execute; only confirmed that
PC lands there correctly).
## 2026-10-22: third-party UART advice — MD0/MD2 likely swapped in our docs; standing our ground on SIN0/P00-P01

The user received an alternative pinout from another person:
`SIN0/SOT0` (Pin 7/5), `MD2=+5V, MD1=+5V, MD0=GND`, `P00 and P01 to GND
via 10 kΩ`. Checked point by point against the sources already gathered
in this session.

**MD0/MD2 — this person is very likely right, and our project had it wrong.**
Re-checked the text of the official `FUJITSU FLASH MCU Programmer for
F2MC-16LX` (the same file that gave `SIN4/SOT4/P00/P01` in previous
entries) — section "4. PINS USED FOR ON-BOARD REPROGRAMMING":

> *"When MD2 and MD1 are set to "H" and MD0 is set to "L", they enter
> the reprogramming mode."*

This is the general rule for the ENTIRE chip table (it precedes the per-row
differences by `Starting pin`), not a special exception. Our project document
(`FUJITSU_MB90F395_UART_PINOUT.md`) had been claiming the opposite the whole
time (`MD2=GND`, `MD0=+5V`), citing an unspecified source. Added an explicit
warning callout to the document with the quote and a recommendation to test
swapping them — **did not silently rewrite the pinout table**, since it has
not been tested on real hardware yet, and this document has already had two
serious errors in this exact spot (pin numbers, then `SIN0/SOT0`), so by
default it does not merit high trust without verification.

**SIN0/SOT0 — sticking with `SIN4/SOT4`, the evidence is stronger.** Our
finding relies on TWO independent sources specifically for `MB90F395H`
(the same official specification + an iProg database screenshot), rather
than the generic UART0 datasheet that this person appears to be following —
the exact same mistake we made ourselves at the start of this topic. It is
worth confirming with him whether he is definitely talking about the
`MB90F395HA` chip (and not another MB90F3xx variant with a different pinout) —
that is the most likely explanation for the discrepancy.

**P00/P01 to GND via 10 kΩ — likely a different crystal frequency, not
necessarily a contradiction.** The same table gives `P00=L,P01=L` for 4/8 MHz
and `P00=H,P01=L` only for 5 MHz. We chose `H` on the assumption "395HA
marking -> 5 MHz", but the exact crystal frequency on the board was never
measured. If this person's crystal is 4 or 8 MHz, his `P00=L` would be right
and our `P00=H` wrong. The 10 kΩ resistors instead of direct wires are
probably just a precaution on his part, not a fundamental difference.

**Recommendation given to the user:** first try swapping `MD0↔MD2` (cheap,
two wires, leave `MD1` untouched) — this is the only point out of the three
where we actually found a direct documentary contradiction on our side,
rather than just an alternative opinion without a cited source.

**Additional detail from the same person**: he said he also tried `SIN4`
first and got silence, after which he switched to `SIN0`. This is NOT proof
that `SIN0` works — he did not explicitly confirm that `SIN0` worked, only
that he moved away from `SIN4` because of silence. And silence on `SIN4` now
has a plausible alternative explanation — swapped `MD0/MD2` (see above),
which would prevent entry into Boot ROM regardless of the UART channel. It
cannot be ruled out that he changed the channel AND (deliberately or
accidentally) corrected `MD0/MD2` at the same time, and attributed the
success to the wrong cause. **Recommendation to the user**: test one change
at a time — first `MD0↔MD2` while keeping `SIN4/SOT4`, and only if that
does not help, try `SIN0/SOT0`.

### ★★ Reassessment: the third party has technical details of an actual dump, not just an opinion

The user forwarded a more detailed version of the advice from this same
person, plus an excerpt of his own chat with Claude discussing the
**contents of the `0xFFBFF0-0xFFFFFF` region** of the firmware — reset
vector `0xFFFFDC → 0xFFD253 → 0xFFC576 → 0xFFD5EB`, check of the `AA 55`
flag in EEPROM at `0x3DE/0x3DF`, RAM flag `0x55AA` for entering programming
mode at vector address `FFBF54`.

**This could not have been guessed or taken from `.0pa`** — that exact
region was confirmed **empty/erased** on our side (see the reset-vector
chase section, 2026-10-08) in both calibration files we checked. This
person obtained its contents, in his words, **via a BIROM dump** (Fujitsu's
own term for Boot ROM — the exact same word from the `/iBiromBaud` parameter
in `isp-mb9x` that we downloaded earlier). That means **sync and reading
actually worked for him** — not theory or secondhand retelling, but a
demonstrated result with concrete, verifiable contents.

**Full claimed working setup:**
```
Adapter TX -> SIN0 = Pin 7
Adapter RX <- SOT0 = Pin 5
MD2 -> +5V
MD1 -> +5V
MD0 -> GND
P00 and P01 -> GND (via a 10 kΩ resistor, not directly)
adapter in 5V mode
```

**Priority reassessment**: a real, result-confirmed setup takes precedence
over our theoretically justified (even if confirmed by two docs) `SIN4/SOT4`
finding that has never once worked. The recommendation to the user is
changed: **first reproduce this entire setup as a whole** (including
`SIN0/SOT0`, not just `MD0/MD2`), rather than testing one variable at a
time, since there is a complete known-good reference.

**Hypothesis for why this diverges from the official Fujitsu spec**:
what this person calls the "BMW bootloader in flash" (region `FFBFF0-FFFFFF`)
looks like it is **not Fujitsu's silicon Boot ROM (BIROM) itself**, but a
separate BMW-written bootloader residing IN the firmware itself (not in the
chip manufacturer's mask ROM). It is likely that BIROM is what entered that
code over `SIN0/SOT0` — meaning the behavior of this specific chip batch/
revision on BMW boards may not match Fujitsu's generic documentation table
(this happens with OEM silicon/mask customization). **Unverified, hypothesis
only** — but it explains why the working result and the documentation
disagree without declaring the documentation completely useless.

**Also new, valuable facts about the firmware itself** (according to the
third party, **not independently verified by us**, flagged per project rules):
- Reset vector: `0xFFFFDC` → `0xFFD253` → `0xFFC576` → `0xFFD5EB`.
- The `0xFFC000+` region is described as the "base": C-runtime and OS.
- The application starts only if EEPROM `0x3DE/0x3DF` = `AA 55`, otherwise
  it enters programming mode (RAM flag `0x55AA`, vectors `FFBF54`).
- Flash checksum is not verified at boot — an image written via BIROM without
  recalculating the checksum still boots.
- If an OBD flash (WinKFP) is interrupted, this region is not erased, so
  flashing can be retried.
- Not analyzed yet (in his words): the application entry point after the
  bootloader (`0xFFD244` → `0xFFD494`, indexed table), OBD programming
  handlers (`$31 07/08/09`, `10 85`).
- The drive2 post author (pRoxxxD), per his retelling: `writeMemoryByAddress`
  works fully only in the application handler, the bootloader writes only UIF;
  flashing via OBD is impossible due to the RSA signature — **these are
  third-party statements passed along secondhand, a doubly unverified
  chain**, not a project fact.

## 2026-10-23 — Searching for LCD initialization in a live E71 dump

**Source**: live full dump of a BMW E71 instrument cluster (different
chassis, same cluster family), provided by the user —
`car_backup_A_20260929.mhx` (Motorola S-record, S2), converted to
`local-firmware/E71_car_backup_A_flat.bin` (coverage `0xF80000-0xFFFFFF`,
gaps filled with `0xFF`). This is **gitignored** (`local-firmware/`).

**Confirmed by analysis**: the dump is genuine, not a calibration export —
region `0xFFBF00-0xFFFFFF` is filled with non-`0xFF` bytes (~90%), and the
reset vector `0xFFFFDC → 0xFFD253` **matches exactly** what the third party
reported earlier (see section above) — independent confirmation.

**Boot chain, analyzed directly (not hearsay)**:
`0xFFD253` — sets clock/watchdog via IO bits, checks `IO[0x00A8]:7` and
`RAM[0x0174]==0x55AA` (both jump to `JMPP [0xFFE1CF]` on mismatch) → a series
of calls `MOVL A,<id>; JMPP [0xFFD494]` for id=8,9,A,B,C. Dispatcher
`0xFFD494` itself checks a second flag `RAM[0x0172]==0x55AA` and selects one
of two pointer tables (4 bytes/entry, format `(bank_byte<<16)|offset_word`):
- `0xFFBF54` (RAM flag set) — 24 entries, most = stub `0xFAFFEE`;
  exceptions are id=8(`0xFAFFE8`), 12-15(`0xFEED96/B0/CA/E4`),
  23(`0xFEEDFE`).
- `0xFFC3B2` (otherwise) — 24 entries, stub `0xFFE1D5`; exceptions are
  id=8(`0xFFE1CF`), 13(`0xFFDCCB`), 14(`0xFFDCB9`), 23(`0xFFDCDD`).

**Checked and REJECTED — id=8 (`0xFFE1CF → JMPP 0xFFC576`) is NOT LCD**:
routine `0xFFC576` performs two table operations (`MOVSI` — block copy from
a table of 5 ten-byte entries at `0xC380`, `FILSI` — zero-fill from a table
of 3 entries at `0xC36E`), then explicitly sets the bank addressing registers
via the decoded `0x6F` opcode: bytes `6F 10/11/12/13` are `MOV DTB,A` /
`MOV ADB,A` / `MOV SSB,A` / `MOV USB,A` (decoded from `F2MC.slaspec`,
line ~987: `opcode2>=0x10 & opcode2<0x15` → `MOV reg6fbrg0,A`,
`reg6fbrg0 ∈ [DTB ADB SSB USB DPR]`). This is **generic startup memory-bank
setup**, nothing display-specific. Closes a longstanding disassembler gap for
`0x6F` (see above, "not done yet") — the `0x10-0x14` range is now decoded
and can be added to `_6F_FIXED`/`disasm_6f`.

**Checked and REJECTED — id=13/14/23 (both tables) are NOT LCD**: their code
(`0xFFDCB9..0xFFDD04` and its counterpart in the apps table) is a generic
debounce/counter on `[0x04D0]`/`[0x04D1]` comparing against `0x64` (100).
Looks like some timer/debounce handler, not display-peripheral init.

**Checked and REJECTED — number match 480/320/160 at `0xF818D2`**:
first attempt — a rough search for pairs of 16-bit numbers resembling screen
resolutions (128/160/240/320/480, etc.) across the entire dump yielded 2
"hits", but the context (`0xF818C0` onward) shows it is part of an explicit
table of descending thresholds (`1440,1280,1120,960,800,704,640,576,480,320,160,0,0`
— looks like a piecewise-linear scale for a needle/analog gauge, not a
screen resolution). False lead, recorded so we don't repeat it.

**Not done yet / open directions**:
- ids 9, A(10), B(11), C(12) from the initial call sequence have no separate
  entry in either table (they hit the stub) — so their initialization is
  either inlined directly into the common path (not via the table) or
  happens later through another mechanism. Not traced.
- id=12-15 from the RAM table (`0xFFBF54`) have not been disassembled yet
  (`0xFEED96/B0/CA/E4`) — that is the next candidate, since they do not
  match the semantics of the debounce block in the apps table (different
  addresses, different bank `0xFE`).
- The code sets two distinct stack pointers (`SSP=0x44E`, then later
  `USP=0x4C4` via `MOV USB,A`/`MOVW SSP,A` around `0xFFC5E4-0xFFC5F4`) —
  hinting at multitasking (an RTOS-like structure with separate stacks), so
  the actual LCD controller initialization may live in a separate "task" not
  reachable through this particular id→handler table at all.
- Have not searched the whole dump for explicit command bytes of typical
  LCD/SPI controllers (SSD1963/ILI94xx/RA88xx init sequences) — the next
  practical step if targeted table analysis yields nothing.

**Checked and REJECTED — the id→handler tables (`0xFFBF54`/`0xFFC3B2`) are
a periodic RTOS task dispatcher, not one-shot initialization**:
traced 3 levels deep (id-trampoline → task-launch wrapper → task-cleanup
wrapper → actual task body, e.g. `0xFF0B15`, `0xFD1FAA`). Every level uses
the same pattern (nesting counter `[0x26EC]`, saving `SSP`, scheduler flags
`[0x2B85]/[0x2B89]`). The task bodies (`0xFF0B15`, etc.) compute over tables
in `0xF8FFxx` (looks like BCD/segment mapping of a value into digits —
possibly the actual **rendering routine**, not controller init), but this is
not one-time display setup at boot — a clear sign that the init code we want
does not live in this dispatch mechanism.

**Confirmed by analysis — next node in the chain `0xFFD5EB`** (previously
pointed out by the third party as the step after `0xFFC576`): the code
**matches his description exactly** — reads EEPROM `0x3DE`/`0x3DF` via
`CALLP [0xFFD7D0]` (read-EEPROM-by-address function), compares with
`0xAA`/`0x55`; on mismatch — `JMP 0xFFD6E9` (presumably flash/recovery mode,
not traced). On match, reads EEPROM `0x2FC`: if `==0xFF` (unprogrammed),
hardcodes `RAM[0x0104]=0x12`; otherwise computes a value from an EEPROM table
(base `0x2F1 + offset`, up to 11 variants) and stores it there. Looks like
**hardware variant/configuration selection** (possibly including display
type) by an EEPROM byte — `RAM[0x0104]` is a plausible "variant ID"
candidate, though where it is read later **has not been traced**.

**Summary for now**: the dump's authenticity and a large portion of the boot
chain are independently confirmed (including an exact match with the third
party's description of the `AA55` EEPROM flag); the specific initialization
point for the LCD controller / screen resolution **has not been found yet**.
Four candidates were checked and rejected (bank setup, debounce tasks, the
480/320/160 numeric match, the entire id table as an init mechanism). The
most promising unexplored lead right now is where the code goes after
`JMP 0xFFD6E9` and where across the firmware `RAM[0x0104]` is read (possible
"hardware variant ID" that may branch to different display drivers).

## 2026-10-24: kombi_patcher.py audit — draft modules removed, patcher keeps only verified coolant patch

`tools/patcher/kombi_patcher.py` (an early draft) contained four modules
with hand-written "machine code". Each module was run through
`tools/re/f2mc_disasm.py` (`disassemble`), and each address was checked
against real images (`dump_flat.py`, flat `0xF80000-0xFFFFFF`):
`9213308A`, `9242396A`, `9242397A`, `9283870A`. Opcodes checked against
`F2MC.slaspec` from the Ghidra F2MC-16LX module.

### Confirmed by analysis (facts)

**Opcode labels in the draft are wrong** (per `F2MC.slaspec`):

| Byte | In draft | Actual | Correct opcode |
|---|---|---|---|
| `0x17` | `LINK` | `ADD SSP, imm8` | `LINK` = `0x08` |
| `0x12` | `CALLP` | `SUBDC A` | `CALLP addr24` = `0x65` |
| `0x18` | `UNLINK` | `ADDL A, imm32` | `UNLINK` = `0x09` |
| `0x0B` | `RETP` | `NEGW A` | `RETP` = `0x66` |

**Shift-light (`0xFB9FF0`, 106 bytes)** — invalid code. The disassembler
produces a stream unrelated to what was intended: `ADD SSP,0x00`,
`MOV A,[0x76C7]`, `CBNE A,0x0B,...`, `JMP 0xFB2800`, ... The trailing `18 0B`
decodes as `ADDL A,imm32` and eats bytes past the end of the patch; there is
not a single return (`RETP`) in the code. Furthermore, the module overwrote
`0xFB9FF0` — the exact spot where the verified coolant patch lands (see
"Final handler bytes" above).

**Telemetry (`0xFBA060`, 26 bytes + hook `0xFDC1CD`)** — invalid code of
the same kind. Hook `12 60 A0 FB` = `SUBDC A` / `BRA 0xFDC170` / stray `FB`.
In `9283870A`, address `0xFDC1CD` is an instruction boundary in the middle of function
`0xFDC1C6` (`LINK 0x00; PUSHW RLST; MOVW RW0,@RW3+0x0A;` **`MOV A,@RW3+0x0E`**;
`MOVW RW1,A; ...`), so the hook would clobber two of its instructions. In
the other three images, this address holds different bytes.

**Needle sweep (`0xFC2FCA`, `10 65 AC`)**: in `9283870A` those three bytes
are **already there** — they are the tail of `C8 10` (`MOVW @RW0+0x10,A`)
and the start of `65 AC EA FA` = `CALLP 0xFAEAAC`. The patch changes nothing
on this image. The label "`CALL 0xAC65`" is a misreading of the same bytes.
Address `0xFCAC65` from the docstring is the middle of a function
(`CMPW A,RW0` after `MOVW A,[0x0FE8]`), with not a single `CALLP` to it in
the image. In `9213308A`, these bytes fall inside `JMP 0xFC3054` (`62 54 30`
at `0xFC2FC9`) — the patch would break the jump.

**`0xFF2843`** (labeled "bars(n,4)" in shift-light) — in `9283870A` this is
a real function entry (`LINK 0x00; MOV A,@RW3+0x08; MOVN A,#6; CMPW A; BGE ...`,
33 `CALLP 0xFF2843` call sites). What it does is **unverified**.

**8 gears** — the only module with valid bytes, and only on `9283870A`. The
expected original bytes match only there (`0xF83DEE = 0x20`,
`0xFB9958 = 0xD7`; in the other images they are `6D/7C`, `00/91`, `20/D3`, so
the patch would hit unrelated code/data). Disassembled on `9283870A`:

```
FB9950: 72 89        MOV A,@DTB:RW1
FB9952: D1 2B        MOVN A,#1; CMPW A
FB9954: FA 28        BLT 0xFB997E        ; < 1 -> spaces
FB9956: 72 89        MOV A,@DTB:RW1
FB9958: D7 2B        MOVN A,#7; CMPW A   ; <- patch D7 -> D8
FB995A: FD 22        BGT 0xFB997E        ; > 7 -> spaces
...
FB996C: 72 89 1D     MOV A,@DTB:RW1; ZEXTW
FB996F: 18 E6 3D F8 00  ADDL A,0x00F83DE6
FB9976: 6F 44 00     MOV A,@RL2+0x00
FB9979: 53 2B 0B     MOV [0x0B2B],A      ; char = table[0xF83DE6 + value]
```

Table at `0xF83DE6`: `" 1234567"` followed by spaces, so `0xF83DEE` is
index 8. The patch mechanics are confirmed: with value 8, `[0x0B2B]` gets
`'8'` instead of a space. The neighboring byte `[0x0B2A]` is populated in
the same spot from table `0xF83DF6` indexed by `@DTB:RW0 ∈ {1,2}` — that is
`'<'` / `'>'` (or space).

### Unconfirmed (remain assumptions)

- That the value at `@DTB:RW1` is the gear number, and that the source (over
  CAN) can even send 8. Where `RW1` comes from in this function was not
  traced. Therefore the 8-gear module was also **removed from the patcher**,
  even though its bytes are valid; it can be brought back once the source is
  traced, and only for `9283870A`.
- The shift-light claim "`[0x0B2A] == 'M'`": in the analyzed spot
  (`0xFB995C-0xFB9994`) only `'<'`, `'>'`, or space is written there. Other
  sites with bytes `2A 0B` (16 occurrences total in `9283870A`) were not
  analyzed — I do not count this as a disproof, but there is no confirmation
  either.
- "RPM in `RW0`", "`0xFDC1CD` — BC button handler", "`[0x0EB5]` — page
  number", "`0xFF2843` draws ACC bars", "`0xFAEAAC` — needle self-test" —
  none of these are supported by any evidence.

### What was done to the patcher

- All four draft modules were removed. Without invalid code and without
  unverified semantics, the patcher will not build an image.
- Added the single module — coolant temperature, bytes verbatim from the
  tables above: `63 F0 9F FB` (`JMPP 0xFB9FF0`) at `0xFE996C` and the 35-byte
  handler at `0xFB9FF0`, 39 bytes total.
- Before writing, original bytes are verified: `0xFE996C = 57 10 16 F1`,
  `0xFB9FF0..0xFBA012` — all `0xFF`, plus the anchors the handler depends
  on: `0xFE97DB = 62 6C 99` (`JMP 0xFE996C`), `0xFE99A5 = 72 93 F6`. If even
  one byte does not match, nothing is written and no output file is created.
  Verified: the patch applies **only to `9213308A`**;
  `9242396A`/`9242397A`/`9283870A` are rejected (dispatcher `0xFE979E` is
  not at those addresses on them — addresses for them must be found fresh).
- `tests/patcher/test_kombi_patcher.py`: bytes are checked against the
  HANDOFF table and `f2mc_mini_emu.COOLANT_HANDLER`, instruction boundaries
  against the disassembler, the handler from the patched image is run through
  the interpreter, and rejection of a wrong/already-patched image plus (if
  `local-firmware/` is present) real images are verified. On the real
  `9213308A`, the output differs from the original by 37 bytes: 2 bytes of
  the handler (`FF` in `2A FF 07` and `4A FE FF`) match erased flash.

## 2026-10-24 — 8 gears across all images, BC menu, S mode, Low dump readiness

### 8 gears: what all 13 local images do (disassembler, not guesswork)

In all images, the gear digit is fetched from the `" 1234567"` table by code
of the form `MOV A,<num>; MOVN A,#1; CMPW A; BLT blank; …; MOVN A,#7; CMPW A;
BGT blank; … ADDL A,<table>; MOV A,@RLn; MOV [<char>],A`. A value outside
1..7 takes the "blank" branch — **stock does not crash on 8th gear, it
displays a blank space instead of a digit**.

| Image | Family | Table | Limit check | 8 gears |
|---|---|---|---|---|
| 9119936B, 9130234A | HKOML2 | `0xF82000` | `0xFBF747 MOVN A,#7` | no |
| 9147949A, 9168320A | HKOML2 | `0xF821A0` | `0xFC554B MOVN A,#7` | no |
| 9242396A | HKOML2 | `0xF83E32` | `0xFAFCCB MOVN A,#7` | no |
| 9260849A | HKOML2 | `0xF83F06` | `0xFBEDD8 MOVN A,#7` | no |
| 9280355A, 9283869A | HKOML2 | `0xF83F3A` | `0xFBEDE7 MOVN A,#7` | no |
| **9316169A** | HKOML2 | `0xF83F3A` | `0xFBED94 MOVN A,#8`, `CBNE A,8 → MOV [0x10B2],'8'` | **yes (factory)** |
| 9213308A | DKOML2 | `0xF83C64` | `0xFAFCB6 MOVN A,#7` | no |
| 9242397A | DKOML2 | `0xF83DDE` | `0xFAFCCA MOVN A,#7` | no |
| 9283870A | DKOML2 | `0xF83DE6` | `0xFB9958 MOVN A,#7` | no |
| **9347674A** | DKOML2 | `0xF83DE6` | `0xFB9822 MOVN A,#8`, `CBNE A,8 → MOV [0x0B2B],'8'` | **yes (factory)** |

Conclusion: **BMW itself added 8th gear in the latest versions** of HKOML2
and DKOML2 — in the exact same spot in the code (limit 7 → 8 plus a separate
write of the `'8'` character). This indirectly confirms that the variable is
the gear number and that 8 actually arrives there. In `.HWH`, 9347674A is in
the lineage `9242397A → 9280356A → 9283870A → 9316170A → 9347674A`; 9213308A
is in a different lineage. The meaning of the letters `G/E/F` in `.HWH` is
not established, so I draw no conclusions about installability on specific
hardware.

**Low (BKOML2/KOMBL2):** there is not a single image in `local-firmware/` or
on disk; no `.DAT`/`.HWH` either. Whether late BKOML2 versions support 8
gears and how their code is structured is unknown until a dump is taken or
SP-Daten files are obtained.

### BC menu (owner observation on DKOML2) vs dispatcher `0xFE979E`

BC button order: blank → range → average speed → average consumption →
instantaneous consumption → digital speed → blank. Matches
`mode = (current+1) mod 6`: **0 blank, 1 range, 2 average speed, 3 average
consumption, 4 instantaneous consumption (`DIGITAL_KVA`), 5 digital speed
(`BC_DIGITAL_V`)**. Closes the hypotheses for modes 1 and 3 and the unknown
mode 2; the note "mode 3 = range" in the dispatcher section is erroneous.

Stalk button menu (owner observation, not analyzed in firmware):
up — Check Control → OIL → RESET (tires) → SET (clock) → SET (date) →
SERVICE INFO → SET (units) → SET (key) → Check Control; down — also opens
Check Control first.

### S mode

Owner observation on a stock cluster: in S it displays `DS`; the gear number
appears only in M (`M1`…). The emulator has been updated to match ("Stock"
style).

### `fujitsu_flasher.py` — protocol unverified

The script's command codes (`0x05` connect, `0x10` read ID, `0x40` read
block, etc.) were not taken from any document and have never received a
response; the local Fujitsu docs describe operating their software, not the
protocol bytes. The script now runs only with `--unverified-protocol`; for
dumping, use `isp-mb9x … /R` (see `tools/fujitsu_uart_flasher/README.md`).

### Readiness for flashing Low

A firmware image for Low cannot be built right now without guessing: there is
neither an image nor a version list. Moreover, an image from `.0pa` cannot be
flashed whole — the `0xFFC000-0xFFFFFF` region (bootloader and vectors) is
empty in it. Procedure: dump your own cluster over UART (read-only, twice,
compare) → locate the same spots in it (gear-digit table, BC dispatcher,
coolant RAM) → patch only specific bytes after verifying the original values.

## 2026-10-24 — E71 dump vs. SP-Daten KOMB70; region 0xFB9FF0 is not free

**Comparison (byte-for-byte, only addresses described in `.0pa`):**
`9231324C.0pa` (SP-Daten 69, KOMB70) vs. live E71 UART dump
`car_backup_A_20260929.mhx` — **449,696 of 449,696 bytes match**, not a
single mismatch. The E71 cluster runs 9231324C, and `.0pa` is an exact
copy of flash at the described addresses. This validates the method: firmware
images from SP-Daten can be analyzed as actual cluster contents.

**Present on the cluster but missing from `.0pa` (74,592 bytes across 142 regions):**
- `0xFFBFF0-0xFFFFFF` — bootloader (expected);
- **`0xFB9FF0-0xFBBFFF` (0x2010 bytes)** — the live dump contains ~1.9 KB of code
  at `FB9FF0-FBA79E`. It is called by the bootloader (`FFC18E -> FBA000`,
  `CALLP FBA6AF` from `FFFA92`/`FFFB3D`); `FBA000` sets `RP=0, ILM=7` and
  jumps to `0xFFD253` (the reset entry point). So this is part of the BMW boot
  system, not free space;
- the rest — isolated bytes near bank ends (`xxFFF0`) and in small gaps
  within `F80600-FA125F`; purpose not determined.

**Implication for the coolant patch.** The handler was placed at `0xFB9FF0` only
because nothing exists there in `.0pa` 9213308A. There is no dump for E90, and
in `.0pa` no firmware references this region via direct `CALLP/JMPP/MOVL` —
but on E70 as well, it is not the application that references it, it is the
bootloader, which is absent from `.0pa`. **Whether `0xFB9FF0` is free on a live
E90 is unknown; by analogy with E70, it is likely occupied.** The patcher
requires `0xFF` there and will refuse if the region is occupied; the location
for the handler will have to be chosen based on a real dump.

**Patcher:** no longer builds an image from `.0pa` (it lacks the bootloader —
flashing such an image in full would erase it); the only valid input for
flashing is a full 512 KB dump with a non-empty `0xFFBFF0-0xFFFFFF` region.

**SP-Daten KOMBL2** (6974729A, 6984991A, 6984992A): addresses
`0xF90000-0xFF9FF0`, "Standard-Core" project — a different platform (pre-LCI
Low 2005–2007), unrelated to BKOML2. BKOML2 files are still missing.

## 2026-10-24 — BKOML2 (Low): 7 SP-Daten 69 images, 8 gears in 9316168A

Images: 7845777A, 9110275A, 9122593A, 9141489A, 9242395A, 9283868A,
9316168A — all `0xF80000-0xFFBFF0` (same memory map as HKOML2/DKOML2),
no bootloader. `.HWH`: chains `9260848A → 9280354A → 9283868A → 9316168A`
and `… 9110275A … 9242395A → 7845777A` (meaning of letters `G/E/F` not determined).

| Image | Table `" 1234567"` | Limit | 8 gears |
|---|---|---|---|
| 7845777A | `0xF82DFE` | `0xFAFAAD MOVN A,#7` | no |
| 9110275A | `0xF81C86` | no direct `ADDL` to table — not analyzed | ? |
| 9122593A | `0xF81D40` | `0xFAFD7F MOVN A,#7` | no |
| 9141489A | `0xF81F7C` | `0xFB6B79 MOVN A,#7` | no |
| 9242395A | `0xF82DF0` | `0xFAFAAD MOVN A,#7` | no |
| 9283868A | `0xF82F1E` | `0xFB7850 MOVN A,#7` | no |
| **9316168A** | `0xF82F1E` | `0xFB77C2 MOVN A,#8`; `0xFB77C9 MOVN A,#8; BNZ`; `0xFB77CD MOV [0x1260],0x38` (same at `0xFB7A0E…0xFB7A18`) | **yes (factory)** |

8-gear summary: factory support exists in the latest versions of **all
three** E90 families — 9316168A (BKOML2), 9316169A (HKOML2), 9347674A
(DKOML2). Whether the latest version fits a specific cluster depends on the
number from `IDENT` and the chain in `.HWH`.

### Can firmware be built from `.0pa` alone

Code and patches — yes: the E71 dump matched `.0pa` in every described byte,
so analyzing and building a patch against `.0pa` is valid. Flashing the result —
no: the BMW bootloader (`0xFFBFF0-0xFFFFFF`) resides in the same flash, the
Fujitsu Boot ROM erases it before writing, and `.0pa` does not include the
bootloader, nor the other undescribed regions (`0xFB9FF0-0xFBBFFF`, bytes near
bank ends). The image to flash over UART = the cluster's own dump + modified
bytes. Factory flashing over OBD (WinKFP) writes only `.0pa` regions and leaves
the bootloader untouched, but it enforces signature verification.
