# KOMBI Firmware Analysis (DKOML2 / HKOML2) — Working Notes

Goal: find what in the firmware controls displaying the selected gear inside a
box (DKOML2, author's cluster) vs without a box (HKOML2, "high" cluster). It
was previously proven that the cause is NOT coding (FSW/PSW) —
`SPA_IST_GANG_ENABLE` and `GETRIEBE_ART` are bit-for-bit identical between the
clusters, 294/310 parameters match, and the remaining 16 are unrelated to gear
display. So the difference is in firmware/hardware.

## File Format

`.0pa` / `.0ba` files in `прошивки приборок/{DKOML2,HKOML2}/` are plain
**Intel HEX** (ASCII, starts with `:`), with a German text header from the
developer (Siemens AG SiemensVDO, engineer Matthias Berlenbach, project
reference `01028K0F120S` / `01028K0F130S`). There is no container encryption.
Parser: `tools/parse_ihex.py`.

## Memory Map

> ⚠️ **DEPRECATED.** Kept for historical reference. The up-to-date map is below
> in the section "IMPORTANT CORRECTION: Memory Map": code resides in
> `0xF9C000–0xFEFFFF`, while `0xF80000–0xF9BFFF` holds tables/data.

Both cluster types use banked addressing (classic for 16-bit automotive
microcontrollers of that era):

- **Lower bank** `0x000000–0x00EFEF` (~60 KB) — judging by structure, interrupt
  vector table + base code/bootloader.
- **Upper banks** `0xF80000–0xFFBFEF` (~9 banks of ~64 KB each, ~500 KB total)
  — main application (logic + display resources).
- Very end `0xFFBF50–0xFFBFEF` (160 bytes) — likely a service area
  (options/checksums).

**HKOML2 has no lower bank at all in the provided files** — only the upper
banks. It is unclear whether it is shared on HKOML2 (not exported separately)
or whether the file is simply missing. Worth checking in WinKFP/ISTA whether an
additional lower-bank file exists for HKOML2.

## Key Problem: Direct Byte-by-Byte Diff Does Not Work

Unlike the coding block (where a byte-by-byte diff worked and gave the exact
address of the flag), that will not work for the firmware:

- Comparing **within the same "boxed" family** DKOML2 (4 different HW-NR:
  9213308A, 9242397A, 9283870A, 9347674A) in the upper banks (0xF80000-0xFFBFF0)
  yields **~80% differing bytes**. This means each physical hardware number is
  a SEPARATELY compiled and linked firmware image, not the same binary under
  different labels.
- In the lower bank the spread is smaller: 9242397A and 9283870A are
  **byte-for-byte identical** to each other, 9213308A differs from them by 18%,
  and 9347674A by 45%. So the lower bank is more common/stable, while the upper
  banks carry the bulk of the variations.
- Conclusion: a naive diff of DKOML2 vs HKOML2 will not isolate "that one flag"
  as cleanly as it did for coding — the code is genuinely different, not just
  a config byte toggled somewhere.

## Visualization Attempt

> ⚠️ **Conclusion was incorrect.** Bank `0xF80000-0xF90000` is NOT code: by
> entropy it is a table region. It did not render as an image because it
> contains structured tables rather than a raster — and this exact region is
> where the gear indicator attribute table was eventually found (see the MAIN
> FINDING).

One bank (0xF80000-0xF90000) was rendered as a B&W raster image at several
widths — it looked like high-entropy noise typical of compiled code rather than
a readable icon bitmap.

## Interrupt Vector Structure (Lower Bank, Address 0x0000+)

> ⚠️ **DEPRECATED / unconfirmed.** See the section "Lower Bank: 'Vector Table +
> Trampolines' — Interpretation QUESTIONABLE".

At address 0 a classic vector table is visible: most 16-bit words are `0x5644`
(common "default" handler), and several real addresses increment in ~10-byte
steps (0x55B3, 0x55BD, 0x55C7, 0x55D1, 0x55DB, 0x55E5, 0x55F4, 0x55FE, 0x5608,
0x5612, 0x561C) — looking like real interrupt handlers laid out as compact
10-byte stubs. The bytes at 0x5644 look like real code (not empty space),
which fits the hypothesis that this is a real default handler.

## Processor — IDENTIFIED ✅ (2026-08-03, from physical markings)

Denis disassembled both clusters and photographed the chip. Markings:

- DKOML2 (with box): `JAPAN MB90F395HA 1051 M01L GS E2`, board
  `A2C53 409552 PL2-DKG E89 06/11 2780`
- HKOML2 / E9XHIGH (without box): `JAPAN MB90F395HA 1121 M06L GS E2`, board
  `A2C53 440913 E9XHIGH 29/11 3003`

**Both clusters use THE EXACT SAME chip: Fujitsu/Spansion `MB90F395HA`**,
F2MC-16LX series (MB90390). Only the manufacturing lots differ (lot 1051 vs
1121, i.e., simply different production weeks in 2010/2011) — these are not
different silicon revisions. **That means the difference in the box around the
gear is 100% software; there are no hardware limitations.**

MB90F395HA specs (datasheet, alldatasheet.com):
512 KB Flash, 30 KB RAM, 24 MHz, F2MC-16LX core, QFP-120. Completely matches
what we already measured empirically: 24-bit address space
(0x000000–0xFFFFFF), banked flash organization.

Previously attempted (unsuccessful) identification paths — searching strings in
the firmware files, web searches on part numbers, a generic "Power-PC" mention
in `10flash.prg` (red herring, unrelated to KOMBI) — are kept for history, but
physical chip markings turned out to be the only reliable path, as expected.

## F2MC-16LX Disassembler — Working (MVP)

Found an existing Ghidra module for F2MC-16LX with an open-source SLEIGH spec:
https://github.com/mehmooda/F2MC-16LX (`data/languages/F2MC.slaspec`).
Instead of setting up full Ghidra (heavy, requires Gradle build), we manually
ported the opcode table from this spec into a compact Python script
`tools/f2mc_disasm.py` — self-contained, no Java/Ghidra dependencies.

Status: covers the regular portion of the instruction set (0x00–0x7F and
0x80–0xFF) well enough to locate function boundaries and walk through code
meaningfully. Not 100% verified yet — the extended addressing modes 0x70–0x7F
are implemented approximately (instruction lengths are computed correctly, but
not all operands render perfectly), so rare desynchronizations on such opcodes
are possible. For exact semantics, consult the official Programming Manual
(Fujitsu CM44-00201-3E, available on bitsavers).

**Cross-validation worked**: disassembling the lower bank from address 0
(vector table), the script correctly "saw" it as data rather than code — as
expected. Disassembling from the real target addresses (0x55B3, 0x5644, etc.)
produced plausible code: a regularly repeating register-save pattern
(`MOVX A,R7 / MOV A,R1 / PUSHW A / MOVW RW2,A`) at addresses 0x55B3,
0x55BE (+11), 0x55C8 (+10), 0x55D2 (+10), 0x55DC (+10) — the exact ~10-byte
spacing between handler stubs we predicted from the vector table before we even
knew how to disassemble. This is good independent confirmation that both the
chip identification and at least the basic forms of the disassembler are
correct.

## Tools (`tools/` directory)

- `parse_ihex.py` — Intel HEX parser → `{address: byte}` + segment list.
- `diff_hex.py` — byte-by-byte diff of two `.0pa` files over a given address
  range, grouped into contiguous difference runs.
- `dump_flat.py` — exports `.0pa`/`.0ba` to a flat binary (for a disassembler
  or importing into Ghidra/IDA), unpopulated bytes filled with 0xFF.
- `f2mc_disasm.py` — custom F2MC-16LX disassembler (MVP, see above).
  Usage: `python3 f2mc_disasm.py flat.bin 0x5644 40`

## Initial Disassembly Results (2026-08-03, After Chip ID)

**Lower bank, vector table (0x0000-0x0040):** refined — there are 11 real
unique vectors (excluding the common default 0x5644):
`0x55B3, 0x55BD, 0x55C7, 0x55D1, 0x55DB, 0x55E5, 0x55F4, 0x55FE, 0x5608,
0x5612, 0x561C` — each spaced exactly 10 bytes after the previous one.
Everything after 0x0040 and outside those 16 slots is just `0xFEFE` (unused
area) — do not confuse with "real" data.

Disassembling each vector from its own address shows the same pattern: a short
register-save "stamp" (`MOVX A,R1` / `MOVX A,R7` / `MOV A,R1` / `PUSHW A` /
`MOVW RW2,A`), followed by different code on each vector — sometimes a
conditional branch (`BNZ`/`BZ`/`BLT`), sometimes a direct `CALL VCT4[N]` with
varying N (7, 12, 0...). Looks like classic two-level interrupt dispatch: a
short unique "trampoline" per physical vector → a common handler that dispatches
via `CALL VCT4[N]` into a specific peripheral handler. The code is tightly
"interleaved" — adjacent trampolines partially overlap in bytes during a linear
sweep without restarting from the official vector address (normal for compact
code with multiple entry points, not a disassembler bug — verified manually,
opcodes decode properly).

**Upper banks (0xF80000+): start of the bank is NOT code, it is an ASCII string.**
The first ~36 bytes of each bank in both DKOML2 and HKOML2 are readable ASCII
text (in DKOML2, decoding the bytes as text literally yields `01028K0F120S` —
the same project reference as in the text header of the `.0pa` file itself,
simply duplicated inside the binary as a block "stamp"). Thus address 0xF80000
in both firmwares holds a block ID tag rather than code; real code starts a bit
later (after `NOP NOP UNLINK...` around +0x26). Important to remember for future
disassembly — do not mistake this region for real logic.

**Strategic conclusion**: HKOML2 has no separate lower bank (see above), so the
detailed interrupt vector table from DKOML2's lower bank has nothing to compare
against directly yet. The difference in rendering the box is much more likely
to live in the UPPER banks (main application/screen logic), which exist in both
firmwares — that is where further disassembly effort should focus, rather than
digging deeper into the lower bank (which looks like common runtime
infrastructure/interrupt dispatch, likely logically identical in both firmwares
even if the file was not provided).

## Disassembler: 0x70-0x7F Extended Addressing — DONE (2026-08-03)

Cloned `mehmooda/F2MC-16LX` into `tools/F2MC-16LX/` (full `F2MC.slaspec` now
available locally). Analyzed the `ear:`/`earw:`/`earl:`/`v70var:` productions
(lines ~1064-1360 in slaspec) and rewrote the `0x70-0x7F` block in
`tools/f2mc_disasm.py` (`disasm_70`, `_ext_addr_operand`, `_ext_operand`,
`_H3_TABLE`).

Byte 2 layout (verified): `bits[7:5]` = sub-operation (opcode70h3) for
0x70-0x77, OR external register (RW0-RW7/R0-R7) for 0x79-0x7F, OR mul/div
variant for 0x78; `bits[4:3]` (opcode70b34) = operand addressing mode
ear/earw/earl, shared across all of 0x70-0x7F:
- `0` — register direct (R0-R7 / RW0-RW7 / RL0-RL3; set depends on the operand
  width of the specific instruction)
- `1` — `@RWn` indirect, n=0-3, bank fixed in hardware: RW0/RW1→DTB, RW2→ADB,
  RW3→SSB (bit2 = "+1" variant); no extra byte needed
- `2` — `@RWn+d8`, n=0-7, 1 extra byte (signed d8)
- `3` — further decoded by `bits[2:1]`: `b2=0` → `@RWn+d16` (n=0-1, 2 bytes
  d16); `b2=1,b1=0` → `@RWn+RW7` (no extra bytes); `b2=1,b1=1,b0=0` →
  PC-relative (`target = inst_start + d16`); `b2=1,b1=1,b0=1` → absolute
  `addr16`

Default bank for `@RWn+d8`/`@RWn+d16` forms is DTB unless preceded by a
`PCB:`/`DTB:`/`ADB:`/`SPB:` prefix (opcodes 0x04-0x07) — the disassembler does
not track this prefix state across instructions (single-instruction linear pass),
left as a known simplification.

**Verified:** ran all 4096 `(opcode, byte2)` combinations in the 0x70-0x7F
range against random trailing bytes — no exceptions, lengths within sensible
bounds (1-10 bytes). Trial disassembly of a real DKOML2 bank (`0xF80000+0x26`
onward, ~4000 instructions in linear sweep) found 38 occurrences of 0x70-0x7F
opcodes with plausible operands (`MOV REL[0xF8217D],R4`, `MOVW @RW3+0x64,A`,
`XCH R7,@RW1+0x7E00`, etc.) — structurally looks like real code, not garbage.
Note: this is still a linear sweep without tracking function boundaries, so on
some instructions the decoder can "lose sync" on inline data within code —
fixed by the next item (recursive disassembler).

## IMPORTANT CORRECTION: Memory Map (2026-08-03)

The earlier assumption that "code starts at 0xF80000 right after the ASCII
stamp" is **incorrect**. Entropy and autocorrelation measurements in 16 KB
blocks showed:

| Region | Entropy | Repeat (stride 16) | What it is |
|---|---|---|---|
| `0xF80000–0xF9BFFF` | 3.2–5.1 | 17–62% | **tables/data** |
| `0xF9C000–0xFEFFFF` | 6.5–7.1 | 2–9% | **real code** |
| lower bank `0x0000–0x3FFF` (DKOML2 only) | 6.78 | 9% | code |
| lower bank `0x8000–0xEFEF` | 0–2.6 | 85–100% | empty/tables |

So the core point "look in the upper banks" remains valid, but specifically
**the code region is `0xF9C000–0xFEFFFF`**, while the first ~112 KB of the
upper banks (`0xF80000–0xF9BFFF`) are data. Disassembling `0xF80000` as code
is pointless since it contains tables (this also explains why attempting to
render the bank as an image produced "noise" — we were looking in the wrong
place).

Noted structural differences in the data area (may be significant or simply
different build layout — not yet verified):
- `0xF88000–0xF8FFFF`: populated in DKOML2, 60%+ erased (0xFF) in HKOML2
- `0xFEC000–0xFF7FFF`: completely erased in HKOML2, contains data in DKOML2

## Lower Bank: "Vector Table + Trampolines" — Interpretation QUESTIONABLE

The earlier conclusion about 11 interrupt handlers of 10 bytes each **was not
confirmed** upon careful inspection. Raw bytes at 0x55B3+:

```
0055B3: B1 B7 81 4C 9A  F1 19  9B EC 55
0055BD: B1 B7 81 4C 9A  E7 19  9B EC 55
0055C7: B1 B7 81 4C 9A  23 19  9B EC 55
0055D1: B1 B7 81 4C 9A  04 19  9B EC 55
```

These are 10-byte records of the form "5-byte constant header + 2 variable
bytes + 3-byte constant tail (`9B EC 55`)". They do not hold up as code: the
last byte `55` is `MOVX A, io`, which requires another byte and eats the first
byte of the next record. Real code does not look like that. This looks like a
**data table**, and the match with "10 bytes per handler" was confirmation bias
toward an expected pattern. Moreover, the 0x4000–0x7FFF block where this sits
has "mixed" entropy (5.94, 31% repeats) — not typical of dense code.

Separately: the real F2MC-16LX vector table lives at the top of bank 0xFF, not
at address 0. So the "vector table at 0x0000" claim is also doubtful.
**Conclusion: do not use the lower bank as a source for understanding logic for
now** — the code is in `0xF9C000+` anyway, and it is present in both firmwares.

## Recursive Disassembler — DONE (2026-08-03)

`tools/f2mc_cfg.py` — control-flow traversal: follows
`CALL`/`CALLP`/`JMP`/`JMPP`/conditional branches, stops at `RET`/`RETP`/`RETI`,
tracks visited addresses, outputs a list of functions (entry, size, calls,
signature). A far `JMP` (into another bank or further than 0x4000) is treated
as a tail-call rather than part of the function — otherwise a single jump merges
half a bank into one "function".

Seeds: scanning for `LINK #imm8` (0x08 — standard stack-frame prologue) +
pointers from `CALL VCT4` tables.

**Validation on bank `0xFA0000–0xFB0000`:**

| | DKOML2 | HKOML2 |
|---|---|---|
| LINK seeds | 1025 | 776 |
| "clean" functions (reach RET, no cutoffs, <5% garbage) | 971 (94.7%) | 757 (97.6%) |
| unrecognized bytes | 3 out of 137046 instr. | 0 out of 125514 |

Example of a disassembled function (reads like real code — a critical section
with interrupts disabled):

```
FA012D: LINK 0x00          ; prologue
FA012F: AND CCR, 0xBF      ; disable interrupts
FA0131: BBC [0x037F]:2, ...; bit test
FA0136: SETB [0x036B]:3
FA013A: MOV A, @RW3+0x06
FA013D: BZ ...
FA013F: SETB [0x036B]:4    ; "yes" branch
FA0145: CLRB [0x036B]:4    ; "no" branch
FA0149: OR CCR, 0x40       ; enable interrupts
FA0178: UNLINK / RETP      ; epilogue
```

## Opcode 0x6C (Bit Operations) — DONE, and Important

Fully implemented. **This is the most important instruction family for us**:
in automotive firmware every lamp/indicator/flag is a bit, so "whether to draw
a box around this element" almost certainly lives as `SETB`/`CLRB`/`BBC`/`BBS`
on a display flags byte.

Byte 2 layout: `[7:5]` operation, `[4:3]` addressing mode (0=io 1 byte, 1=dir
1 byte, 3=addr16 2 bytes, 2=undefined), `[2:0]` bit number.

**Length bug found and fixed**: operation 7 is `WBTC` in io mode (WITHOUT a
rel byte), but `SBBS` in addr16 mode (WITH a rel byte). The old code always
added a rel byte for operation 7, which would shift all subsequent decoding by
one byte.

## Other Fixes in `f2mc_disasm.py`

- `JMP`/`CALL addr16` (`pcaddr16`) ignored the bank: for code in bank 0xF8 the
  target is `0xF8xxxx`, but a bare `addr16` was printed. Now the bank is taken
  from the instruction's own address (PCB).
- PC-relative targets were computed "flat". On F2MC-16LX PC is 16-bit within a
  bank and overflow does not carry into the bank number — added `pcrel()` and
  switched all 8 target-calculation sites to use it.
- In the 0x70–0x7F block, PC-relative was computed from the end of the
  instruction, whereas per spec `reloc = inst_start + d16` — from the start.
  Fixed.
- Cosmetic: `f"[0x{fmt_imm(...)}]"` produced `[0x0x1234]` (double prefix).

## Structural Comparison DKOML2 vs HKOML2 — Initial Results

`tools/f2mc_compare.py` compares **mnemonic sequences** rather than raw bytes
(operands are stripped — they change during recompilation/relinking, while code
shape does not).

Two filters without which the numbers lie:
1. **Confirmed entries only** — a function counts only if there is a real
   `CALL` to its address from elsewhere. `LINK` scanning over-generates: byte
   0x08 inside a function body looks like a prologue and spawns a "function"
   that is actually the tail of a neighboring one (visible as clusters like
   0xFA05A9 / 0xFA05D1 / 0xFA05D9 a couple dozen bytes apart).
2. **Code region only** — recursion follows calls into the `0xF8xxxx` table
   region as well, where data decoded as code yields huge bogus functions.

Result (`9213308A` vs `9168320A`, region `0xF9C000–0xFF0000`):

```
DKOML2:  5269 raw -> 1562 confirmed functions
HKOML2:  4425 raw -> 1547 confirmed functions

exact signature match: 1101/1562 (70.5%) DK, 1078/1547 (69.7%) HK
unmatched: 461 only in DK, 469 only in HK
  of these, 96 have a function in HK of the same "shape" (same function,
            minor edit -- the most interesting class of candidates)
  and 365 have no counterpart at all
```

**This is a key breakthrough**: a byte-by-byte diff gave ~80% differences and
zero useful signal, while structural comparison aligns 70% of the code and
narrows the search from "half a megabyte" to ~460 functions, and the most
likely candidate class down to 96.

Commands to reproduce:

```
python3 tools/f2mc_cfg.py DKOML2/9213308A.0pa --range 0xF9C000,0xFF0000 --json dk.json
python3 tools/f2mc_cfg.py HKOML2/9168320A.0pa --range 0xF9C000,0xFF0000 --json hk.json
python3 tools/f2mc_compare.py dk.json hk.json
python3 tools/f2mc_cfg.py DKOML2/9213308A.0pa --func 0xFA012D   # disassemble a single function
```

## ★ MAIN FINDING (2026-08-03): Gear Indicator Attribute Table

### What Was Found

In the data region, **immediately before the gear indicator symbol table**,
sits a 4-byte field that cleanly separates the two families:

| Family | 4 bytes before symbol table | Count |
|---|---|---|
| DKOML2 (with box) | **`01 02 01 01`** | **4 of 4** |
| HKOML2 (without box) | `00 00 00 FF` (padding) | **9 of 9** |

**13 of 13 firmwares, zero exceptions.** This is not build noise: each of the
13 files has a different table address (different layout), yet the contents of
this field strictly follow the family.

The symbol table itself (identical in both families, 61 bytes):

```
" 1234567         <>      1234567     PRPN NND        SM     C"
      ^^^^^^^                ^^^^^^^      ^^^^^^^^        ^^
      gear numbers           numbers      P R N D         Sport/Manual
```

### How It Was Found

Not by disassembly, but by searching ASCII strings in the data region
`0xF80000-0xF9BFFF` — the same region that the entropy map revealed to be
tables. The string containing `PRND` and gear numbers was found in both
firmwares, and comparing their neighborhoods revealed the 4-byte discrepancy.

### Code Confirmation

Found all sites of the form `ZEXTW; ADDL A,#imm32; MOVL RL2,A` (indexed table
lookup): 41 in DKOML2, 36 in HKOML2. The tables in the gear indicator group map
one-to-one:

| DKOML2 | HKOML2 | Contents |
|---|---|---|
| **`0xF83C60` ← code `0xFAFB83`** | **absent, no references** | **`01 02 01 01`** |
| `0xF83C64` ← `0xFAFCCC` | `0xF82000` ← `0xFBF75F` | ` 1234567...` |
| `0xF83C74` ← `0xFAFCBC` | `0xF82010` ← `0xFBF74E` | ` <>` |
| `0xF83C78` ← 4 sites | `0xF82014` ← 4 sites | gear numbers |
| `0xF83C88` ← 2 sites | `0xF82024` ← 2 sites | ` PRPN NND` |
| `0xF83C98` ← 2 sites | `0xF82034` ← 2 sites | ` SM` |
| `0xF83CB8` ← `0xFBD0E3` | `0xF82054` ← `0xFBFC9C` | numeric table |

**Every table in the group has an exact counterpart in HKOML2 — except one.**
DKOML2 performs one extra indexed lookup.

Lookup code (DKOML2 9213308A, function `0xFAFAA6`):

```
FAFB7D: CALL 0xFAF86D
FAFB80: MOV  A, [0x0CFD]        ; index/selector from RAM
FAFB83: ZEXTW
FAFB84: ADDL A, 0x00F83C60      ; + base = block 01 02 01 01
FAFB89: MOVL RL2,A              ; RL2 = &attr[index]
FAFB8B: MOV  A,@RL2+0x00        ; A = attr[index]
FAFB8E: MOVW [0x0CF6],A         ; result to RAM 0x0CF6
```

RAM trace:
- `0x0CFD` (index) — 3 accesses, all in the indicator module (`0xFAF824`
  write, `0xFAFB80` read, `0xFAFDA7` write)
- `0x0CF6` (result) — 4 writes (one of them ours, `0xFAFB8E`) and exactly
  **one** read: a getter at `0xFAFEFD` (`if condition -> return 0, else return
  RAM[0x0CF6]`)

### What This Likely Means

By board marking, DKOML2 is `PL2-**DKG** E89`, i.e., a cluster for the
dual-clutch transmission (Doppelkupplungsgetriebe). The box around the gear is
most likely the **standard display style for the DKG variant**, not an
accidental difference. The values `01 02 01 01` look like a "rendering
style/variant" for 4 indices.

### ⚠️ What Is NOT Proven

The path from `RAM[0x0CF6]` to the actual drawing of the box has not been
traced yet. What is proven: (a) the field strictly separates the families
across all 13 firmwares, (b) it sits inside the gear indicator data group,
(c) DKOML2 has its own lookup for it while HKOML2 has no references to that
location at all, (d) it is the only unpaired table in the group. It is a strong
candidate, but formally not yet "here is the code that draws the box".
## Analysis of 96 "structurally identical" functions — negative result

Checked as planned. **Conclusion: these are mostly not what we're looking for.** On closer inspection, the "closest" pairs turned out to be:

1. **Equivalent code generation.** Example, pair `0xFA2545`/`0xFA16B2`:
   BOX does `MOVN A,#3; ANDW A`, NOBOX does `AND A, 0x03`. It is the exact same
   "apply mask 3" operation, just different encodings.
2. **The same thing, masked by operand width.** Pair
   `0xFA66BA`/`0xFA57D7` (similarity 0.9997): BOX masks `& 0x0001`,
   NOBOX masks `& 0xFF01`. It looks like a difference, but the result is written
   by the **byte** instruction `MOV @RW5+0x00,A`, so the upper bits
   are discarded and both masks are equivalent.
3. **Diff alignment artifacts.** With repeated mnemonics, SequenceMatcher
   picks an arbitrary insertion point, and the "difference" lands
   on an instruction that is present in both firmwares.

Tested the hypothesis that "the families were built with different compilers" — **not
confirmed**: the frequency of the `MOVN→ANDW` idiom is practically identical
(93.6 vs. 95.2 per 10,000 instructions), and the mnemonic distributions overall
match (ratios 0.89-1.21). So these are isolated code-generation differences
rather than a systematic toolchain shift.

Also fixed a methodological error: originally, matches for
"box-only" functions were searched only among "nobox-only" functions, even though a function can
be present in some HKOML2 variants and not appear in either list.
After matching against the **entire** HKOML2 pool (1,971 signatures from 9
variants), 62 truly family-unique functions remained
(down from "103"). The largest of them, `0xFEC638`, was analyzed — it is a
peripheral shutdown procedure (clears `IO[0x2D]`, `IO[0x5E]`,
`IO[0x50]`... according to mask bits) and has nothing to do with the display.

**Lesson:** comparing by mnemonic sequence is simultaneously too
coarse (ignores operands, where constants live) and too sensitive
(any equivalent re-encoding breaks the hash). To find the feature difference,
searching by data proved many times more productive than searching by code.

## Another decoder bug found along the way (0x6F)

The length rule for `0x6F` was specified as an arbitrary list of bytes
(`0x20,0x21,0x22,0x23,0x28,0x29,0x2A,0x2B`). Per the spec, the 3-byte forms
(with a trailing d8) are `b0=0` and (`h∈{3,4}` or `h=2 & b3=0`), where
`h` = upper nibble of byte 2. The old list both included extra encodings
with `b0=1` and — worse — **completely missed the `h=3/h=4` range
(byte 2 `0x30-0x4F`)**, meaning all `MOV A,@RLn+d8` / `MOV @RLn+d8,A`
were decoded one byte too short. That is exactly what tripped up the
attribute lookup: `6F 44 00` was read as a two-byte "0x6F/0x44" plus a phantom
`NOP`. Fixed; operands are now rendered (`reg6f` refers to `RL0-RL3`,
24-bit pointer registers, not `RW`).

## Cross-check against DBC-mega-merge (2026-08-03)

The project `~/Work/Develop/BMW/DBC-mega-merge`
(github.com/Maseg535/E90-and-e8x-DBC-mega-merge-project) had previously **not been used**
in the firmware analysis — an oversight, as it is directly relevant.
386 messages, 430 signals, with empirical additions from a HIL bench.

### What confirms the finding

**`0x1D2` (466) `TransmissionDataDisplay`, sender EGS, receiver Kombi:**

| Signal | Bits | Meaning |
|---|---|---|
| `ShiftLeverPosition` | 0-3 | 1=P, 2=R, 4=N, 8=D (HIL-confirmed) |
| `GearAct` | 12-15 | raw-4 = gear 1..6, active only in Sport/Manual |
| `SportButtonState` | 26 | Sport button |
| **`ShiftLeverMode`** | **32-33 (2 bits)** | **0=Drive/Normal, 2=Sport/Manual** |
| `xFF` | 40-47 | **mode byte specific to M3 DCT**; always 0xFF on ZF 6HP19 |

Comment in the DBC: *"Dashboard shows D1-D6 in Normal, S1-S6 in Sport,
M1-M6 in Manual"*.

**Two independent matches with the discovered attribute table:**

1. `ShiftLeverMode` is a **2-bit**-wide field, i.e., 4 possible values.
   The discovered table `01 02 01 01` is exactly **4 bytes**. Indexing
   a 4-byte table with a 2-bit field lines up.
2. The firmware's character table matches the documented behavior:
   `" 1234567  <>  1234567  PRPN NND  SM  C"` — gear digits,
   the letters `P R N D`, and **`SM`** = Sport / Manual, the exact modes
   documented in the DBC.

**`0x304` (772) `Status_Gang` / `GearDisplay`** — enumeration of selector
states: 0xE3=Park, 0xC2=Reverse, 0xD1=Neutral, 0xC1=Gear1_Sport,
0xC5..0xCA=Gear1..Gear6, plus transitional states.

**DKG is a separate node on the bus** with its own messages:
`0x0B8 Torque_request_DCT`, `0x37D Status_DKG`, `0x3B1 TransmissionData3`
(the latter is received by the Kombi node).

### Confirmation from the community

Forums (e90post, NA M3 forums, SpoolStreet) agree that:
- on DCT/DKG cars, **the cluster displays the gear differently** than on a standard
  automatic — this is a known difference, not an anomaly of a specific unit;
- **attempts to get DCT-style display on an automatic via coding alone have not
  succeeded** — which matches exactly the fact proven earlier here
  (FSW/PSW are bitwise identical, and so are `SPA_IST_GANG_ENABLE` and `GETRIEBE_ART`).

In other words, external sources independently confirm: the difference is built into
the cluster variant, not the coding settings. That is exactly what the
`01 02 01 01` finding showed (4 of 4 DKOML2 vs. 9 of 9 HKOML2).

### What did NOT work (so we don't repeat it)

An attempt to find a CAN filter table in the firmware in order to link code to
specific IDs **failed in two ways**:
- searching for IDs as 2-byte values is pure noise: in 500 KB any pair of bytes
  occurs dozens of times, so every ID was "found" in every firmware;
- searching for sequences of increasing IDs with a constant step yields artifacts:
  it finds incrementing byte patterns in data (`0B1 0B3 0B5 0B7...`), and the
  high percentage of "known DBC" hits is explained merely by the density of real IDs
  in the 0x0A0-0x0C0 range.

The right approach: the MB90F395HA has a **built-in CAN controller**, so IDs
are written by code into its message registers during initialization. We should look not for a
table of constants in data, but for initialization code writing to CAN registers
(I/O space). That is a separate task.

### Repositories from github.com/topics/e90

8 in total, little useful new material:
- `veikkos/e90-can-cluster` and `ilicmiljan/open-can-controller` — **were already
  in this project's reference list**. veikkos has a proof of concept:
  the cluster shows the gear plus a "gear extension" (M/S/P/A/N), but neither
  the box/border nor variant differences are documented there.
- `Maseg535/E90-and-e8x-DBC-mega-merge-project` — this is the local
  DBC project analyzed above; the most valuable of the lot.
- The rest (`kmalinich/node-bmw-client`, `nberlette/bmw-dbc`,
  `TeksuSiK/e87-cluster-simhub`, `foxpress-design/BimmerDimmer`) are
  about the bus and simulators, unrelated to firmware internals.

## ★ 0x1D2 unpacker found. Hypothesis about 0x0CFD — refuted, yet the chain closed

### How it was found

Not by CAN ID (that had already failed), but **working backward from the variable**. `0x0CFD`
had two writers. `0xFAFDA7` turned out to be a bulk reset (`MOVN A,#0` and a series
of zero writes to `0x0D02/0x0D01/0x0D00/0x0CFF/0x0CFE/0x0CFD/...`). The real
source is `0xFAF824` inside function `0xFAF7FF`.

### Function 0xFAF7FF — receive buffer unpacker

```
FAF7FF: PUSHW RLST(0x01)
FAF801: CLRB [0x2632]:0          ; clear "message updated" flag
FAF805: MOV A,[0x4140] & 0x0F -> [0x0D02]    ; B0, bits 0-3
FAF80D: MOV A,[0x4141] >> 4   -> [0x0D01]    ; B1, bits 4-7
FAF817: MOV A,[0x4144] & 0x0F -> [0x0D00]    ; B4, bits 0-3
FAF81F: MOV A,[0x4141] & 0x03 -> [0x0CFD]    ; B1, bits 0-1  <-- our index
FAF827: BBS [0x09FB]:3, FAF856   ; gate on coding bit
FAF82C: MOV A,[0x4145] & 0x0F -> [0x0D07] low nibble   ; B5
FAF83E: MOV A,[0x4145] >> 4   -> [0x0D07] high nibble  ; B5
FAF856: BBS [0x2632]:0, FAF801   ; updated during read -> re-read
FAF85D: RET
```

The `CLRB flag` … `BBS flag, →back` framing is a classic retry
loop in case an interrupt updates the buffer mid-parse. That is precisely how
a CAN receive buffer is read, confirming the nature of the `0x4140` region.

### Check of all fields against DBC (BO_ 466, DLC 6)

| Firmware | DBC signal | Match |
|---|---|---|
| B0 bits 0-3 → `0x0D02` | `ShiftLeverPosition` (0\|4) | yes |
| B1 bits 4-7 → `0x0D01` | `GearAct` (12\|4) | yes |
| B4 bits 0-3 → `0x0D00` | `ShiftLeverMode` (32\|2), superset | yes |
| **B1 bits 0-1 → `0x0CFD`** | **undocumented in DBC** | — |
| B5 nibbles → `0x0D07` | `xFF` (40\|8), M3 DCT mode byte | yes |

Exactly 6 consecutive bytes `0x4140-0x4145` are read, and the message DLC in the DBC
is also 6. Five independent fields matched the `0x1D2` description.

### ❌ Hypothesis refuted

**`0x0CFD` is NOT `ShiftLeverMode`.** In the DBC, `ShiftLeverMode` lies in
byte 4 (bits 32-33), and the firmware puts it in `0x0D00`, not `0x0CFD`.

**`0x0CFD` = byte 1, bits 0-1.** In the DBC, bits 8-11 of message `0x1D2` are not
described at all (0-3 = ShiftLeverPosition, 4-7 = its XOR, 12-15 = GearAct),
so this is an **undocumented two-bit field**. The shape of the hypothesis
(a two-bit field from `0x1D2` indexes a 4-byte table) turned out to be
right; the specific field was wrong.

### ✅ Instead, a third independent family split

Searching for the idiom `MOV A,[src]; MOVN A,#3; ANDW A; MOV [dst],A` across all 13:

| Family | Read from `[0x4141]` | Variants |
|---|---|---|
| DKOML2 | **present** | **4 of 4** |
| HKOML2 | absent (their 2-bit reads target other addresses) | **0 of 9** |

The source address `0x4141` is **identical in all 4 DKOML2 builds**, even though
the destination address varies (`0x0CFD`, `0x0B11`, `0x0B23`, `0x0B24`) — meaning
the buffer lives at a fixed address rather than being placed by the compiler.

### Side-by-side comparison of the unpackers

HKOML2 (9119936B, `0xFBF39E`, buffer `0x0332`):

```
FBF39E: [0x0332] & 0x0F -> [0x1206]   ; B0 bits 0-3
FBF3A6: [0x0333] >> 4   -> [0x1205]   ; B1 bits 4-7
FBF3B0: [0x0336] & 0x0F -> [0x1204]   ; B4 bits 0-3   (= base+4)
FBF3B8: BBS [0x0F03]:3, FBF3BD        ; same gate, but empty body
FBF3CB: RET
```

Same message, same field layout, same coding-bit gate.
**The difference is in exactly one thing: DKOML2 additionally extracts
B1 bits 0-1.** Plus DKOML2 handles B5 (the M3 DCT byte), while HKOML2 has an empty
gate body — the branch jumps straight to the very next instruction.

### The data chain is now closed

```
CAN 0x1D2, byte 1, bits 0-1        (undocumented field, read only by DKG)
   -> RAM[0x0CFD]                  (FAF824)
   -> index into table 0xF83C60    (FAFB84, ADDL A,#0x00F83C60)
      contents: 01 02 01 01        (4 of 4 DKOML2, 0 of 9 HKOML2)
   -> RAM[0x0CF6]                  (FAFB8E)
   -> getter 0xFAFEFD              (sole reader)
   -> ??? rendering                (remains unproven)
```

Only the final link is missing. Everything else is confirmed by three
independent family splits (data table, lookup into it,
reading the field from CAN) — each with a score of 4/4 vs. 0/9.

### Worth feeding back into the DBC project

Found an undocumented field: **`0x1D2`, byte 1, bits 0-1** — two-bit,
read only by DKG clusters, controlling the gear display style.
In the current DBC, bits 8-11 of this message are undocumented.


## ★★ CHAIN CLOSED: found the code that draws the box (2026-08-03)

The getter for `0x0CF6` is the function entering at **`0xFAFEB3`** (not `0xFAFEFD`, which is an
instruction inside it). It returns the attribute only if
`([0x09FB] >> 6) == 2` (a two-bit coding field), otherwise 0.

**There is exactly one caller: `0xFE6197`**, inside function **`0xFE616F`** — and this
turned out to be the gear indicator rendering code. Signs: `CBNE A, 0x20`
(comparison against the ASCII space from the discovered character table), building a string of
1 or 2 characters (`D` vs. `D3`/`S4`), centering
`SUBW A,@RW3-0x0E; NEGW A; LSRW A` = `(width − text_width)/2`.

The attribute is stored in `RW6` (`FE619C`) and used in three places:

```
FE6257: A=RW6 / CMPW #2 / BNZ →   ; if 2 — tick the blink timer:
FE625C:   now=[0xF9FF7A]; if now-[0x180C] > 50 -> toggle [0x2CDE]

FE62DD: A=RW6 / CMPW #1 / BZ  → FE62EC   ; attribute 1 -> draw box
FE62E2: A=RW6 / CMPW #2 / BNZ → FE6346   ; not 2 -> no box
FE62E7: A=[0x2CDE] / BZ       → FE6346   ; 2: box only during blink phase
FE62EC: ─────── box drawing block ───────
FE6346: ─────── text only, no box ───────
```

Block `FE62EC`:

```
FE62EC: MOVL A,0xAAAAAAAA -> CALLP [0xFDBA65]   ; 50% dithered pen pattern
FE62F9: PUSHW RW0,RW2, #2      -> CALLP [0xFDBE94]  ; horiz. line (top)
FE630A: PUSHW RW0,RW2, RW4-1   -> CALLP [0xFDBE94]  ; horiz. line (bottom)
FE6318: PUSHW RW2, #3, A-2     -> CALLP [0xFDBED7]  ; vert. line (left)
FE6329: PUSHW RW0, #3, A-2     -> CALLP [0xFDBED7]  ; vert. line (right)
FE633A: ...                    -> CALLP [0xFDBC98]  ; then the text itself
```

That these are horizontal and vertical was verified from the primitives themselves. Both
offset coordinates by the window origin (`[0x1716]`=X, `[0x1718]`=Y):
- `0xFDBE94` adds X to **two** arguments and Y to **one**
  → two X coordinates + one Y = **horizontal line** (→ `0xFDEA3B`)
- `0xFDBED7` adds X to **one** and Y to **two**
  → one X + two Y = **vertical line** (→ `0xFDEAC2`)

Two horizontal + two vertical = **a rectangle outline around the
gear character. This is the box we were looking for.**

### Full chain from bus to pixels

```
CAN 0x1D2, byte 1, bits 0-1      undocumented field, read only by DKG
  -> RAM[0x0CFD]                 FAF824   (4/4 DKOML2, 0/9 HKOML2)
  -> attr = [0xF83C60][index]    FAFB84/FAFB8B, table 01 02 01 01
  -> RAM[0x0CF6]                 FAFB8E
  -> getter 0xFAFEB3             gate ([0x09FB]>>6)==2
  -> renderer 0xFE616F, attr->RW6 FE619C
  -> attr==1 : solid box
     attr==2 : blinking box (50-tick period)
     else    : text only, no box
  -> box = 2 horiz. + 2 vert. lines = rectangle
```

The table values `01 02 01 01` now make clear sense: indices 0, 2, 3
yield **1** (solid box), index 1 yields **2** (blinking box). HKOML2 has no
table, no lookup, and never computes the attribute — the box-drawing branch is
never reached.

### Caveat on what is proven

The line primitives (`0xFDBE94`/`0xFDBED7`) and the `0xAAAAAAAA` pattern are present in
**both** families (the pattern appears 6-8 times in every firmware) — they are
general-purpose and used by other UI elements. The difference is not
in the presence of drawing code, but in the fact that HKOML2 never computes the attribute
that would enable this branch. That is exactly what the three independent
family splits (4/4 vs. 0/9) confirm.


## ⚠️ CORRECTION from the owner (2026-08-04): the box is NOT tied to transmission type

Denis reported empirical data refuting the "box = DKG display
style" interpretation:

- his car has a **regular ZF 6HP automatic**, yet the box is drawn;
- from surveying other owners, the box is also present with the **GM 6L45**.

The tie to DKG was a stretch: it was based on the board marking
`PL2-DKG E89` and forum discussions rather than on code. **Consider it refuted.**

### Yet the code predicted it — we should have noticed sooner

The table at `0xF83C60` is exactly 4 bytes `01 02 01 01`, and the index is masked
`& 0x03` (max 3). That means:

| Index | Attribute | What is drawn |
|---|---|---|
| 0 | 1 | solid box |
| 1 | 2 | **blinking** box |
| 2 | 1 | solid box |
| 3 | 1 | solid box |

**There is no 0 in the table.** Since both `attr==1` and `attr==2` lead into the
box-drawing block (`FE62DD`/`FE62E2`), once this branch runs the box is
drawn ALWAYS, regardless of transmission. The owners' observations are completely
consistent with this.

**What the 2-bit CAN field actually does:** it selects not "box or
no box", but **solid vs. blinking**. Blinking happens only at index 1
(timer at `FE6257`, 50-tick period, phase in `[0x2CDE]`).

Bottom line: the box/no-box difference is determined **exclusively by the firmware variant**
(DKOML2 vs. HKOML2), not by which transmission is installed in the car. All three
4/4 vs. 0/9 family splits say exactly that.

### The only "no box" path inside DKOML2 itself

Getter `0xFAFEB3` returns 0 (no box) if
`([0x09FB] >> 6) != 2` **AND** `DIR[0x71] < 4` (`0xFC8D66` is simply
`MOV A, DIR[0x71]; RETP`). On a 6-speed transmission the second condition does not
hold, which is why the box appears. This is a more interesting lever than the
CAN field — and worth digging into for the project's end goal.

### Is a log from the car needed?

To explain the box — **no**, the question is closed by code. A log would answer
only a narrow question: whether `0x1D2` byte 1 bits 0-1 ever takes the value
1 on a specific car (in which case the box should blink).

**Cheaper test of the model, no hardware needed:** has the owner
ever seen the box blink? If not, the field on his car is never
equal to 1. That falsifies or confirms the analysis for free.


## Analysis of 0x09FB and DIR[0x71] (2026-08-04)

The owner has never observed blinking → `0x1D2` byte 1 bits 0-1 on his
car is never equal to 1. Consistent with the table: indices 0/2/3 produce a
solid box.

### 0x09FB — central configuration byte

**133 reads and ZERO writes** across the entire code region (neighboring addresses
`0x09E2`, `0x09F2`, `0x09F4`, `0x09F8` have normal read/write pairs — so
this is not a search artifact). That means the byte is populated at initialization
by a block copy rather than a regular write.

Used throughout the firmware:
- **bit 3** — gate for roughly thirty behaviors (`BBS/BBC [0x09FB]:3`),
  including handling byte B5 in the `0x1D2` unpacker
- **bits 4 and 5** — tested individually (`MOVB A,[0x09FB]:4/:5`)
- **bits 6-7** — 2-bit value, compared against 2 in the box getter

### DIR[0x71] = address 0x0171

`DIR` is the direct page, effective address `DPR:adir`. The instruction
`MOV DPR,A` (`6F 14`) is **absent** from the code region (95 matches of the
byte pair occurred only in the data area `0xF88xxx` — accidental).
So DPR stays at its reset value `0x01`, and `DIR[0x71]` = `0x0171`.

**7 reads, zero writes** — also a configuration value. All seven are in a
tight block `0xFC8CAD-0xFC8D66`, where it is used as an **index into three
function pointer tables**:

```
FC8CAD: A = DIR[0x71] ; ZEXTW ; A *= 2
FC8CB4: ADDL A, 0x00F84084      ; base (two others: 0xF84078, 0xF8406C)
FC8CBB: MOVW A,@RL2+0x00        ; load pointer
FC8CBF: CALL RW4                ; indirect call
```

The tables have a stride of 12 bytes → 6 entries each → **range of DIR[0x71] = 0..5**.
The bounds function `0xFC882C` substitutes 6 as the default (`MOVN A,#6`), which
is consistent. `0xFC8D66` is a trivial accessor `MOV A, DIR[0x71]; RETP`.

### ⚠️ Comparison direction: community spec is unreliable

For `CMPW A` (opcode 0x2B), `F2MC.slaspec` contradicts itself: flags V and C
are computed from `AL - AH`, while Z/N are computed from `AH - AL`. This is the exact case where
the module itself notes that its pcode is incomplete.

**Resolved empirically**, using code with unambiguous semantics (`0xFE627D`):
`RW0` there is 1 or 2 (number of characters), and the branches yield widths `0x1C`=28 and
`0x25`=37. Two characters must get the wider box. So `BLE`
triggers when `RW0=1` — meaning the pattern `MOVN A,#k; CMPW A; Bcc` reads
as **"loaded_value cc k"**, not the other way around.

### Final box condition

```
attr = 0 (NO box)  <=>  ([0x09FB] >> 6) != 2  AND  DIR[0x71] < 4
else                    attr = table[index] = 1 or 2 -> box is drawn
```

On a 6-speed transmission, `DIR[0x71]` (range 0..5) is not less than 4,
so the box is drawn — **this is consistent with both the owner's ZF 6HP and the
reports about GM 6L45**. The model predicts what is observed.

### Practical conclusion

Inside DKOML2 itself, a "no box" path exists, but it is controlled by **two
configuration values, not by code and not by the CAN field**. Neither one is
written by code — both are loaded during initialization.

Important caveat: the fact that they are not written in the code region **does not prove**
that the source is coding (FSW/PSW). It could be EEPROM,
a block copy through pointers, or initialization code outside the
scanned range. Needs separate verification.

Indirect consideration: byte-for-byte identical coding blocks on both
clusters mean these values are the same in them, so they are **not
the cause** of the box/no-box difference (the cause is the presence of the
attribute table). Still, they remain a potential lever for controlling the box.


## Search for initialization code of 0x09FB / 0x0171 — hit a wall (2026-08-04)

What was checked and with what result:

1. **No direct writes anywhere in the entire image** — neither `MOV [0x09FB],A` (0x53)
   nor `MOVW` (0x5B), including the low bank. Not just in the code region.
2. **DPR is never reassigned** — `MOV DPR,A` (`6F 14`) is absent from the code region;
   95 matches of the byte pair occurred only in the data area
   `0xF88xxx` and are accidental. So `DIR[0x71]` = `0x0171`.
3. **No writes to DIR[0x71]** — not a single aligned one (7 references, all reads).
   Two candidates in the low bank (`0x000D17`, `0x001677`) have not been checked for
   alignment — the low bank has not yet been analyzed as code.
4. **Immediate loads of nearby addresses** (`0x09F0`, `0x09D6`, `0x09F5`...)
   lead not into initialization, but into the **diagnostic layer**: nearby is `MOVSI`
   (block transfer) with buffers and identifier `0xE7`, plus
   `CLRB [0x09F1]:1`. So the `0x09Dx-0x09Fx` block is serviced by diagnostics,
   and `0x09FB` sits inside it.

**Conclusion:** both values are written by a block copy whose destination address
is computed at runtime (typical when applying coding via an
element table). This cannot be pinned down statically without analyzing either the low
bank as code or the diagnostic coding-write handler.

### What would actually help (requested from the owner)

- **NETTODAT FSW/PSW from both clusters** — raw bytes of the coding block.
- **SPDATEN for KOMBI** — FSW/PSW descriptions: parameter names and their
  byte/bit layout.

Specific question for that data: is there a coding parameter that
occupies **2 bits** and equals **2** (candidate for `[0x09FB]` bits 6-7), and a
parameter that is a **small index 0..5** (candidate for `0x0171`). Also check
whether they map to already known names like `GETRIEBE_ART` /
number of gears.

Important: byte-for-byte identical NETTODAT on both clusters means these
values are the same in DKOML2 and HKOML2 — so they are **not the cause** of the
box/no-box difference. Still, they remain a potential lever for controlling the box.

## ★ NETTODAT + SPDATEN Analysis (2026-08-04)

### Previous conclusion "coding blocks are byte-for-byte identical" — REFUTED

The owner provided traces and rightly doubted the third-party check.
Files: `high box.trc` = DKOML2 (chip 1051, board `PL2-DKG E89`),
`high no box.TRC` = HKOML2 (chip 1121, board `E9XHIGH`). Both clusters are
"high" — that refers to trim/equipment level (extended vs. base low), not
firmware name; there is no contradiction with the earlier findings.

**297 bytes in each, 31 differ.** They are not identical.

### Byte 0 of each block is a checksum (XOR)

Verified: `byte0 == XOR(remaining bytes)` in **15 out of 16 blocks**
(the exception is `003B0200`). Independent confirmation: the SPDATEN name
table contains the parameter `CSUM_ST_ANZEIGE_1` (0x0098) — "checksum of
Steuerung_Anzeige_1".

So 9 of the 31 differences are a consequence, not a cause. **There are 22 real differences.**

### Block names retrieved from KMBI_PL2.C09

The file `SP-Daten 69.0/E89/daten/KMBI_PL2.C0[5-9]` is the coding description for
the PL2 family KOMBI. Blocks are extracted by the signature
`30 00 00 00 00 00 00 <length> 00 <name>\0`.

**Mapping verification:** the order and sizes of blocks in the file matched the
blocks in the trace exactly for all 11 blocks present (18, 64, 9, 2, 12, 19,
30, 6, 20, 32, 11 bytes). Matches on two independent criteria.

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

Most of the differences are expected for two used clusters from different
cars: mileage, service counters, calibrations. Two blocks stand out:
**`Steuerung_Anzeige_1`** ("display control", byte 14 differs by
exactly one bit: `00` on the cluster with the box vs. `02` without) and
**`Ausstattung_PL2`** ("PL2 equipment").

### ❌ What could NOT be done

Bit-level parameter names (`PARZUWEISUNG_FSW`) were not extracted. The BMW
DATEN format was not fully reverse-engineered: an attempt to decode records by the
signature `30 00 00 00` produced obvious false positives (every record yielded
`HEIMLEUCHTEN_NSW` — in reality it was re-reading block headers rather than
parameter assignment records). No guesses are entered into the notes.

The name table, however, was parsed successfully: `SWTFSW03.dat`, 8066
KEYID→name pairs; the rule is **KEYID is the 2 LE bytes immediately preceding the name
string** (verified: `A_MAX`=0x0C7C and `A_MIN`=0x0C7D are consecutive,
and `A_MAX_DSC`=0x1138 / `A_MIN_DSC`=0x1139 as well).

**Practical workaround:** the owner has `ncsdummy.zip` and an NCS Dummy shortcut on
their drive — this tool reads C0x/SWT natively and will show the bit-level names
without reverse-engineering the format. That is cheaper than finishing a parser.

### Decisive experiment (reversible)

On **your own** DKOML2 cluster, change `Steuerung_Anzeige_1` byte 14 from `00`
to `02` (NCS Expert will recalculate the XOR checksum automatically) and check whether
the box disappears.

This is consistent with the firmware analysis: a "no box" path was found there, gated by
configuration values (`([0x09FB]>>6) != 2` AND `DIR[0x71] < 4`), meaning
coding is in principle capable of turning off the box on DKOML2.

**The reverse — enabling the box on HKOML2 via coding — still should not
work**: all 9 HKOML2 variants lack the `01 02 01 01` attribute table itself,
so the box-drawing code isn't there. If the experiment
shows otherwise, the firmware analysis is wrong and will need to be revisited.


## ★★ CLOSED VIA SPDATEN: [0x09FB] bits 6-7 = GETRIEBE_ART (2026-08-04)

### How it succeeded (after my own format reverse-engineering failed)

I could not reverse-engineer the BMW DATEN format myself. I used the ready-made parser from
`~/Work/Develop/BMW/BimmerDaten` (`daten_parser.py`). The key
I hadn't found myself: parameter records are tagged **`0x12 0x00` at offset
+2**, groups are `0x06 0x00`, and `wortadr` is the byte offset within the block.

Important: the actual coding index of the owner's cluster is **C08**
(NCS Expert shows `KMBI_PL2.C08 / A_PL2KMB.IPO / KOMB87.PRG`),
not C09, which I analyzed first.

### All 22 real differences named — and NONE are about the gear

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

DSC, cruise control, temperature sensor, service intervals, auto headlights, tachometer
scaling, high-beam assistant. **Nothing about the gear indicator.**

### All gearbox-related parameters are IDENTICAL

| Parameter | Group | Byte | Mask | box | nobox |
|---|---|---|---|---|---|
| SPORT_ANZEIGE | Steuerung_Anzeige_1 | 5 | 02 | 0x02 | 0x02 |
| MOTORSPORT | Ausstattung_1 | 1 | 08 | 0x08 | 0x08 |
| **GETRIEBE_ART** | **Ausstattung_1** | **1** | **C0** | **0x40** | **0x40** |
| SPA_IST_GANG_ENABLE | CHECKCONTROL_ALIVE | 8 | 20 | wert_01 | wert_01 |

The project's original premise ("it's not in the coding") is **confirmed** — now
properly, by name, rather than via the erroneous "blocks are byte-for-byte identical".

### Key finding: identified what [0x09FB] bits 6-7 are

`GETRIEBE_ART` has mask **`0xC0` — that is bits 6-7**, and the firmware does
`[0x09FB] >> 6` and compares **against 2**. Parameter values per SPDATEN:

| Value | Meaning |
|---|---|
| 0 | handschalter (manual) |
| 1 | automatik |
| **2** | **ssg** (Sequentielles Schaltgetriebe) |

The check in getter `0xFAFEB3` literally means **"gearbox type == ssg"**.
Both clusters are coded `automatik` (byte `0x4C`, bits 6-7 = 01 = 1),
so execution takes the second branch — checking `DIR[0x71] < 4`.

This is **independent confirmation of the firmware analysis from a completely different
source**: a 2-bit field at bits 6-7 compared against 2 was found first
in machine code, and then — with the exact same position and semantics — in
official BMW coding descriptions.

### ❌ Previously proposed experiment is CANCELLED

I proposed changing `Steuerung_Anzeige_1` byte 14 from `00` to `02`, thinking it was
a candidate for controlling the box. **That was a mistake**: bit-level analysis
showed it is `DSC_VARIANTE` — the DSC variant, unrelated to the gear
indicator. The experiment is pointless and should not be run.

### Final, completely closed picture

```
Coding GETRIEBE_ART (Ausstattung_1 byte1 bits6-7) = automatik(1) on BOTH
   -> firmware: ([0x09FB]>>6) != 2 (not ssg)
   -> checks DIR[0x71]; for 6-speed >= 4, so does NOT return 0
   -> attr = table[index from CAN 0x1D2 byte1 bits0-1]
        DKOML2: table 01 02 01 01 exists        -> attr = 1 or 2 -> BOX
        HKOML2: table does not exist (0 of 9)   -> no box code   -> NO BOX
```

The box/no-box difference is determined **exclusively by the firmware variant**.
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

**Correction to earlier statement:** I wrote that `MOV DPR,A` was absent from the
code. That is wrong — it is right there at `0xF9BC15`, just slightly below
the `0xF9C000` boundary I had restricted the search to. The conclusion `DIR[0x71] = 0x0171`
is confirmed, now by direct assignment rather than reset value.

`main()` = `0xFECFEB`: port initialization (writes 0xED via the pointer table
`0x9F68..0x9F7C`, configures `IO[0xB0/B1/B6]`), then a single
call to `0xFEC7CA`.

### ✅ RAM 0x09FB IDENTIFIED: it is Ausstattung_1 byte 1

Proven not by finding the writer, but by **content matching**. Parsing
`KMBI_PL2.C08` gives the layout of byte 1 of the `Ausstattung_1` block:

| Bits | Parameter | How firmware accesses it |
|---|---|---|
| 0-1 | ACC_AUSSTATTUNG | — |
| 2 | KUEHL_MTL_AKTIV | — |
| **3** | **MOTORSPORT** | `BBS/BBC [0x09FB]:3` — about 30 sites |
| **4** | **SCHALT_PKT_BC** | `MOVB A,[0x09FB]:4` (0xFAD7F3, 0xFE9754) |
| **5** | **SCHALT_PKT_DAUERHAFT** | `MOVB A,[0x09FB]:5` (0xFAD7E6, 0xFE9761) |
| **6-7** | **GETRIEBE_ART** | `[0x09FB] >> 6`, compare with 2 |

**Every** bit position accessed by the firmware corresponds to
a specific coding parameter. Agreement across 4 independent positions
rules out coincidence. `RAM[0x09FB]` is a copy of `Ausstattung_1` byte 1.

This also explains why bit 3 gates dozens of behaviors: it is MOTORSPORT
(M-package), which logically affects many display elements.

### ❌ Writer NOT found; origin of DIR[0x71] NOT established

What was checked without success:
1. There are no aligned writes to `0x09FB` or `0x0171` **anywhere** — neither addr16-form
   nor dir-form, neither in the upper bank nor the lower bank.
2. The call tree from `main()` terminates at 16 functions: dispatch goes
   through indirect calls (`CALL VCT4`, `CALL RWn` via pointer tables),
   which the walker does not resolve.
3. Block transfers (`0x6E`): of 116 aligned ones, only 3 operate near the
   `0x09xx` region, and all are in the diagnostic layer (`0xFABExx-0xFAC0xx`);
   none write to `0x0171`.
4. The low bank is unreliable as a source: disassembled by LINK prologues, it yields
   incoherent code (`MOVW A, IO[0xF0]`, random `SUB`/`SWAP`). The lone
   "write" `0x001677: MOV DIR[0x71],0xC3` is almost certainly data
   disassembled as code (value 0xC3 is outside range 0..5). Consistent with the
   earlier conclusion that the low bank is not code.
5. **`DIR[0x71]` is not from coding**: C08 contains no parameter with
   range 0..5 resembling a variant index or gear count.

**Conclusion:** `DIR[0x71]` is a runtime-computed variant index (it indexes
three tables of 6 function pointers each, i.e. selecting a display
"strategy"), not a coding value. Where it comes from remains open.

The most likely write mechanism for both values: a generic coding-application
loop iterating over a descriptor table and writing to a
computed address. Finding it requires resolving indirect calls —
i.e. building a full call graph with pointer table resolution.


## Call graph via pointer tables (2026-08-04): mechanism found, writer — not

Wrote `tools/f2mc_icalls.py`: finds pointer tables by the idiom
`ADDL A,#base` -> `MOVL RLn,A` -> `MOVW A,@RLn` -> indirect `CALL/JMP`,
expands them, and adds the targets as entry points.

**Expansion result — negative:** 18 tables, 35 new entry points,
but only **+85 reachable instructions**. Indirect calls turned out not to be the
missing link.

### Additional gaps closed

- Region **`0xFF0000-0xFFC000`**, which I had never scanned before
  (previously stopped at `0xFF0000`): 258 functions, 6972 instructions. No writes to
  `0x09FB`/`0x0171` there either.
- Total across the **entire image** (178,298 inspected instruction addresses):
  there are no direct writes to these two addresses in any addressing mode.

### ✅ Real mechanism found: descriptor-driven engine

The firmware does not write configuration with direct instructions — it is **table-driven**:

```
FABF36: MOVW RW1, 0x09E4        ; RW1 = pointer variable address
FABF39: MOVL A, 0x00F8379A      ; 32-bit descriptor address in flash
FABF3E: MOVL @DTB:RW1, A        ; RAM[0x09E4] = 0xF8379A
...
FABF4D: MOVL A, @DTB:RW1        ; load pointer back
FABF4F: MOVL RL2, A
FABF51: MOV  A, @RL2+0x0A       ; descriptor field +0x0A, mask 0x0F
FABF62: MOVW A, @RL2+0x04       ; field +0x04
FABF67: MOV  A, @A              ; indirect dereference
```

And **direct-page RAM address tables** were found at `0xF81D44` and
`0xF82596`: an ascending sequence
`0x016C, 0x016D, —, 0x016F, 0x0170, `**`0x0171`**`, 0x0172 ... 0x0178`.
So `0x0171` is an entry in a "where to store value" table and is written by
a generic descriptor loop rather than a named instruction. This
explains why no search by operand address ever turned up anything.

### Correction: the low bank is not a RAM image

`main()` does `MOVW RW0,[0x9F68]` and writes through the loaded pointer. At
address `0x009F68` the image contains `FEFE` (fill). So the pointer table
is populated at runtime, and the `.0pa` low bank is **neither code nor a
RAM image**, but fill/service space. Yet another confirmation that
disassembling the low bank as code is pointless.

### What remains open

The exact loop that writes `0x0171` and `0x09FB`. It lives inside this engine;
to finish reading it, we need to decode the descriptor format at `0xF8379A`
(fields +0x04 and +0x0A are already visible) and the address tables at `0xF81D44`/`0xF82596`.

This does not affect the box conclusions: the origin of `0x09FB` is already proven
independently — by matching all used bit fields against the coding parameters of
`Ausstattung_1` byte 1.


## ★ Descriptor format at 0xF8379A decoded (2026-08-04)

The format was determined not by guessing at bytes, but by **the code itself** — function
`0xFABF32`, which walks the table:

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
starts at 1 rather than 0 is direct confirmation of the earlier finding: byte 0
of each block is the checksum itself, so it is excluded from the calculation.

### Record layout (12 bytes, 36 entries starting at 0xF8379A)

| Offset | Size | Meaning |
|---|---|---|
| +0x00 | u16 | offset (likely EEPROM address) |
| +0x02 | u16 | **block length in bytes** |
| +0x04 | u16 | **block address in RAM** (bank DTB = 0) |
| +0x06 | u32 | source: when `type & 0x10 == 0` — pointer to default values in flash; when `!= 0` — pointer to handler code |
| +0x0A | u8 | type; low nibble == 1 → included in checksum |
| +0x0B | u8 | unknown |

### "Coding block → RAM address" map

Entries 1-9 matched the trace blocks **in order and length**:

| # | Length | RAM address | Block |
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

Entry 4: length **2**, RAM address **`0x09FA`**. The `Ausstattung_1` block per
SPDATEN is exactly 2 bytes long, and `GETRIEBE_ART` lives in byte 1 →
**`0x09FA + 1 = 0x09FB`**.

Its origin is now confirmed three independent ways:
1. match of all used bit fields against SPDATEN parameters;
2. default value in flash (`0xF83955` = `00 08`: MOTORSPORT
   set, GETRIEBE_ART = 0 = handschalter — plausible factory
   baseline);
3. explicit entry in the descriptor table.

### ✅ And third confirmation that DIR[0x71] is NOT coding

None of the 36 descriptors cover address `0x0171`. Consistent with the fact
that `KMBI_PL2.C08` has no parameter with range 0..5, and that there are no direct
writes to it anywhere in the image. `0x0171` is a runtime-computed
display variant selection variable.

### Side benefit for the voltmeter/coolant-temp goal

The table provides the complete "coding → RAM" map for 36 regions. That is exactly
what will be needed to understand where the firmware stores values and which
regions can be reused.

Note: `0xFABF32` only verifies checksums. The coding **application** routine
(loading from EEPROM into RAM) uses the same table, but
lives elsewhere; its exact loop has still not been found.


## ★★ Coding application routine FOUND (2026-08-04)

Found the entire coding subsystem operating on descriptor table
`0xF8379A`:

| Address | Role |
|---|---|
| `0xFABDF1` | apply **all 36 blocks** — outer loop `i < 0x24` |
| **`0xFABE0C`** | **apply ONE block: copy to RAM** |
| `0xFABE8E` | read block from EEPROM (fields `+0x00` offset, `+0x02` length, `+0x04` RAM address) -> `CALLP [0xFBD1A4]` |
| `0xFABF00` | verify: compares checksums against `[0x09F6]`/`[0x09F5]`, result in `[0x09F8]` |
| `0xFABF32` | compute checksums over blocks |
| `0xFBD1A4` | low-level non-volatile memory access layer |

### 0xFABE0C — the actual application

```
desc = 0xF8379A + index*12           ; FABE1F CALLP multiply, FABE23 + base
RAM[0x09E4] = desc                   ; FABE28
if (type >> 4) == 1:                 ; FABE2F ASRW A,#4
    src = CALLP [desc+0x06]          ; FABE43 — invoke handler
else:
    src = pointer from desc+0x06     ; FABE4E — static values in flash
i = (type & 0x0F) ? 1 : 0            ; FABE5D — skip checksum byte
while i < word[desc+0x02]:           ; FABE83/88
    RAM[ word[desc+0x04] + i ] = src[i]   ; FABE6A..FABE7A
    i++
```

The key write instruction is `FABE7A: MOV @RW4+0x00,A`, where `RW4` is constructed as
"block address from descriptor + i". That is why no search by
operand address ever found anything: the destination address is never hardcoded in an
instruction.

### Closing the loop on 0x09FB

For the `Ausstattung_1` block (entry 4: length 2, RAM address `0x09FA`, type 0x01):
- `type & 0x0F` = 1, so `i` starts at **1** (byte 0 is the checksum)
- the loop runs while `2 > i`, so it executes **exactly one iteration**
- writes `RAM[0x09FA + 1]` = **`RAM[0x09FB]`**

That is the exact byte holding `GETRIEBE_ART` (bits 6-7) and `MOTORSPORT` (bit 3).
The chain from EEPROM to the cell read by firmware is now traced end-to-end.

### Default values in flash

Pointer `+0x06` for entry 4 = `0xF83955`, contents `00 08`. So the
factory baseline is: MOTORSPORT set, `GETRIEBE_ART` = 0
(handschalter). Actually coded: `0x4C` = automatik + MOTORSPORT.

### Type split confirmed

- type `0x01` (high nibble 0) -> `+0x06` points to **data** in
  flash `0xF8xxxx` (default values);
- type `0x11` (high nibble 1) -> `+0x06` points to **code**
  (`0xFAxxxx`/`0xFBxxxx`/`0xFCxxxx`, begins with `CALLP`) that
  computes the contents. Logical for `CBS_01` and `CHECKCONTROL_ALIVE` —
  those hold counters rather than constants.

### What this gives for the project's side goal

The full "coding -> RAM" map plus the discovered loading routine: we can see
which RAM regions are occupied by coding, where values come from, and where the
handlers live. This is the foundation for figuring out where to hook in when adding
voltage and coolant-temp readouts.


## ★ DIR[0x71] = state counter, not configuration (2026-08-04)

Answer found: `0x0171` is never **assigned** anywhere — it is only
**incremented and decremented**. That is why every search for a write of a
value was doomed.

Code (`0xFC8A82`, reachable only via dispatch tables, which is why it wasn't
found via prologues):

```
FC8A82: MOVW RW0, 0x0171          ; RW0 = variable address
FC8A85: MOV  A, @DTB:RW0          ; RW2 = old value
FC8A88: if [0x2AB6] != 0 -> exit
FC8A8F: loop:
          if [0x0171] >= target -> FC8AAD
FC8A95:   idx = [0x0171]
FC8A9C:   ADDL A, 0xF840EE ; MOVW A,@RL2 ; CALL RW4   ; "step up" handler
FC8AA9:   INC @DTB:RW0                                ; <<<< increment
          BRA FC8AC3
FC8AAD:   DEC @DTB:RW0                                ; <<<< decrement
FC8AB6:   ADDL A, 0xF840E4 ; MOVW A,@RL2 ; CALL RW4   ; "step down" handler
FC8AC3: target = CALL 0xFC882C
FC8AC7: if [0x0171] != target -> loop
FC8ACD: if [0x0171] != RW2:
FC8AD4:    MOV DIR[0x70], RW2     ; save previous state in 0x0170
```

**It is a state-transition finite state machine.** The variable steps toward a
target value (supplied by `0xFC882C`), and on each step a
handler is called from a table: `0xF840EE` when incrementing, `0xF840E4` when
decrementing. The adjacent `DIR[0x70]` = previous state.

This explains everything at once:
- why there isn't a single value write — only `INC`/`DEC`;
- why tables of exactly 6 entries are indexed — 6 states, each with its
  own enter/exit handlers (7 such tables found already:
  `0xF8406C`, `0xF84078`, `0xF84084`, `0xF840CC`, `0xF840D8`, `0xF840E4`,
  `0xF840EE`);
- why it is not among the 36 coding descriptors — it is runtime state.

### ⚠️ Correction to earlier interpretation

I had guessed that `DIR[0x71]` "looks like gear count" and that the condition
`DIR[0x71] < 4` in the box getter was tied to the number of gears.
**That is wrong.** The variable is the index of the cluster's current state/screen.
The condition in the getter means "show the box only starting from state 4",
i.e. it is tied to display mode, not transmission.

The match with the owner's observation (6-speed gearbox -> box is present)
still holds, but for a different reason: in normal operating mode the cluster is in
state >= 4, not "because 6 gears >= 4".

### What remains unknown

What exactly `0xFC882C` returns as the target state (it calls
`CALLP [0xFC8DDC]` and defaults to 6). The meaning of the six states has not
been decoded — that requires analyzing the handlers from the seven tables.


## ★ Seven-table handlers analyzed: DIR[0x71] is the initialization level (2026-08-04)

### The structure turned out to be a 10x6 transition matrix

Not seven separate tables, but a regular grid: the bases step by `-0x10`
(`0xF8406C`, `0xF84078`, `0xF84084`, `0xF84090` ... `0xF840CC`), each with
6 entries. The entries point to a row of short stubs in bank `0xFC`, with rows
spaced by `0x10` and intra-row offsets `+0, +1, +4, +7, +10, +13`:

```
FC894D: RET                      ; first entry of each row is a no-op transition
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

### Handler symmetry reveals the meaning

```
up[0]    FC885B:  MOVN A,#4 ; CALLP [0xFEC4AB]     ; ENABLE peripherals (mask 4)
down[0]  FC88DB:  MOVN A,#4 ; CALLP [0xFEC638]     ; DISABLE peripherals (mask 4)
```

`0xFEC638` is the function analyzed back at the start of the investigation:
using the mask bits, it clears peripheral registers (`CLRB IO[0x2D]:4`, `IO[0x5E]:2`,
`IO[0x50]:3`, `IO[0x52]:3`, `MOVW IO[0x7E],0` ...). Therefore `0xFEC4AB` is
its counterpart that enables the same peripherals.

The remaining handlers have the same character: `down[4]` ends with
`CLRB IO[0xA0]:4` (clearing a hardware output), `up[1]` sequentially
initializes subsystems with timings `0x14`, `0x07`, `0x0A` in
`[0x25E6]`/`[0x25E4]` and calls `CALLP [0xFECD8D]` with indices 5, 6, ...

**Conclusion: `DIR[0x71]` is the instrument cluster power-on/initialization level (0..5).**
Stepping up brings subsystems online stage by stage; stepping down shuts them down stage by stage.
`DIR[0x70]` stores the previous level.

### What this means for the frame

The condition in the getter `DIR[0x71] < 4 -> return 0` means:
**do not draw the frame until the cluster has reached initialization level 4.**
This is a safeguard against rendering on a cold/under-initialized panel, not
anything related to the transmission.

### Correction to an earlier conclusion

In the section on the 62 unique functions, I analyzed `0xFEC638` and wrote that
it is "a peripheral shutdown routine, unrelated to the display."
**It IS related**: it is the shutdown step of the very display power sequencer
that gates drawing the frame. The connection was not visible earlier because
the function is only reachable through the transition matrix.


## ★ What each DIR[0x71] level does (2026-08-04)

The handler is indexed by the **current** state: `up[i]` runs on the
transition `i -> i+1`, `down[i]` runs on the transition `i+1 -> i` (the value
is decremented before reading the index).

| Transition | Handler | What it does |
|---|---|---|
| **0 -> 1** | `FC885B` | zeros `DIR[0x78/79/7A]`, `CALL 0xFC7571`, **enables peripherals** `CALLP [0xFEC4AB]` with mask 4 |
| **1 -> 2** | `FC887A` | timings `[0x25E6]`/`[0x25E4]` = 0x14, 0x07, 0x0A; sequence of `CALLP [0xFECD8D]` with indices 5, 6 — staged subsystem bring-up with checks |
| **2 -> 3** | `FC77F2` | largest step: 131 instructions, works with `IO[0x31]`, calls ~8 modules |
| **3 -> 4** | `FC7964` | 63 instructions; **the only one that touches the gear indicator module** (`0xFAFDC6`) |
| **4 -> 5** | `FC7A4E` | **`RET` — does nothing** |
| 1 -> 0 | `FC88DB` | **disables peripherals** `CALLP [0xFEC638]` with mask 4 (counterpart to 0xFEC4AB) |
| 2 -> 1 | `FC7AD6` | 75 instructions; touches the indicator module (`0xFAFDC4`) |
| 3 -> 2 | `FC7BD2` | 92 instructions, `IO[0x31]` |
| 4 -> 3 | `FC7CD9` | 45 instructions |
| 5 -> 4 | `FC8911` | `CLRB IO[0xA0]:4` (`0xFC7D8B` itself = `RET`) |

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

So the indicator module is brought to its initial state specifically upon entering
level 4. Below level 4 it is not initialized, which is why the getter
returns 0 — there is nothing to draw. The `DIR[0x71] < 4` condition in the getter
and this reset are two sides of the same coin: **the gear indicator lives starting
at level 4**.

Separately noteworthy: the reset is **skipped when `GETRIEBE_ART == ssg`**. The same
"transmission type == sequential" check as in the frame getter: for ssg,
the module behaves differently and is not cleared to spaces.

### Level 5 is practically empty

`up[4]` = `RET`. Nothing is turned on. Only on the way back down
(`down[4]`) is `IO[0xA0]:4` cleared. It looks like 5 is the "operating" level,
differing from 4 by a single hardware signal.

### Caveat

Transitions 2 -> 3 and 3 -> 4 each call 8+ modules; I characterized them
structurally (size, peripherals used, presence of the indicator module call),
but did not name every subsystem individually — doing so requires analyzing
each called module separately. This no longer affects the question about the frame.


## ★ Modules of transitions 2->3 and 3->4 (2026-08-04)

### Architecture: each module has its own entry point per level

Transition 2->3 calls **38** functions; transition 3->4 calls **28**. Their addresses come in
pairs: `0xFC9129`/`0xFC9135`, `0xFCA1CE`/`0xFCA1FC`, `0xFD2ED6`/`0xFD2F6F`,
and so on. **19 modules are paired** (adjacent addresses = same module),
19 appear only in 2->3, and 9 only in 3->4.

So the cluster is built as a set of subsystems, each with a
**separate entry point for each initialization level**, and the `DIR[0x71]`
state machine walks through all of them on each step.

### Paired modules (entry for level 3 / for level 4)

| Level 3 | Level 4 | Instrs. | Characteristic addresses | What it is |
|---|---|---|---|---|
| `F9CEC9` | `F9CEC3` | 4/1 | `0x2A2A` | **Outside temperature** (inside the Aussentemperatur block `0x2A1B..0x2A2E`) |
| `FCEDC0` | `FCEE3C` | 30/6 | `0x0ED2`, `0x0ED4` | **Mileage/distance (WEG)** (inside block `0x0ED1..0x0ED9`) |
| `FB6DAA` | `FB6DE7` | 34/**151** | `0x09FB`, `0x2632` | **Indicator group**: reads GETRIEBE_ART and update flag `0x2632`, the same one as in the `0x1D2` unpacker |
| `FD2ED6` | `FD2F6F` | 27/13 | `0x13A5..0x13A8` | adjacent to the Steuerung_Anzeige_1 block (`0x13AA`) |
| `FC55B8` | `FC55BB` | 25/11 | `0x1060`, `0x117E` | unidentified |
| `FCA875` | `FCA89F` | 9/9 | `0x126C`, `0x2FD1` | unidentified |
| `FDAB41` | `FDAB71` | 5/17 | `0x15E6`, `0x2AE8` | unidentified |
| `FD5CD/D2` | `F9D5E0/695` | | `0x032B..0x033A` | direct page, unidentified |
| `FA00A6` | `FA0095` | 14/3 | `0x036A`, `0x037F` | unidentified |
| `FAB644` | `FAB666` | 8/7 | `0x09BA`, `0x262C` | unidentified |
| `FC8DA3` | `FC8DA3` | 27/27 | `0x1172`, `0x25FA` | shared by both levels |
| others | | | | no distinguishing features |

### Modules only in 2->3

Most notable:
- `FC7686` (108 instrs.) — **display control**:
  `Steuerung_Anzeige_1` block + `IO[0x32]`
- `FC7571` (99 instrs.) — `Ausstattung_1` block + `IO[0x31]`
- `FEC638` (196 instrs.) — **peripheral shutdown** (`IO[0x29]`, `0x2D`, `0x30`,
  `0x35`, `0x50`)

### Modules only in 3->4 — here is the key to the frame

- **`FAFDC6`** — gear indicator module reset (characters set to spaces,
  frame attribute `[0x0CF6]` zeroed). **Called only on this transition**
  — which is why the frame requires level >= 4.
- `FB6DE7` — 151 instructions, the largest module of the transition; works with
  `0x09FB` (GETRIEBE_ART)
- `FC8D9F` — `CLRB IO[0xA8]:2`

### Caveat on the scope of analysis

Using the RAM map from the coding descriptors, only those modules that access
**inside** known blocks are reliably identified: outside temperature, mileage,
indicator group, and display control. The rest work with their own
working variables, often located next to a block but outside it —
they cannot be named from addresses alone. Their entry points and
characteristic addresses are listed in the table so work can continue later.


## ★ Module FB6DE7 analyzed (2026-08-04)

The largest module of transition 3->4 (151 instructions). It turned out to be
the **state initializer for level 4 display elements**.

### Part 1: clearing the state table

17 repeated calls to `CALLP [0xFCF61B]` with arguments (address, 0, 3).
`0xFCF61B` itself was checked — inside it uses `FILSI`, so it is a **memory fill**
(memset). Seventeen 3-byte regions are cleared:

```
0BC0 0BC3 0BC6 0BC9 0BCC 0BCF | 0BD8 | 0BDE | 0BE7 | 0BED 0BF0 0BF3 |
0BF9 0BFC 0BFF 0C02 | 0C08
```

The stride is mostly 3 bytes, with gaps of 6 and 9 in places — some entries are skipped,
so the table is sparse: not all elements are zeroed, only selected ones.

### Part 2: enabling two elements with a transmission-type check

```
FB6ED5: A = [0x09FB] >> 6      ; GETRIEBE_ART
FB6EDE: BZ -> skip             ; if == ssg, the block below is NOT executed
FB6EE0: SETB [0x0BB8]:6        ; enable element A
FB6EE4: CLRB [0x0BB8]:4        ; clear its "done" flag
FB6EE8: MOV  [0x0BA8], 0       ; reset counter A
FB6EEC: SETB [0x0BB8]:7        ; enable element B — ALWAYS
FB6EF0: CLRB [0x0BB8]:5
FB6EF4: MOV  [0x0BA9], 0       ; reset counter B
```

### What these elements are: one-shot timers

Consumer — `0xFB6F38`:

```
if not "done" and enabled:
    [0x0BA8] += 1 ; if > 0x20 (32)  -> mark done, disable
    [0x0BA9] += 1 ; if > 0x3C (60)  -> mark done, disable
```

So `[0x0BB8]` is a bitmask: bits 6/7 mean "element active", bits 4/5 mean
"finished". `[0x0BA8]`/`[0x0BA9]` are counters with thresholds of **32** and **60**
ticks. Both self-disable upon reaching their threshold — classic display
timeouts.

### Mirror site for ssg

At `0xFB6D4D` there is the same check, but **with the opposite condition**:

```
FB6D4D: A = [0x09FB] >> 6
FB6D56: BNZ -> skip              ; if != ssg, do NOT execute
FB6D58: SETB [0x0BB8]:6 ; CLRB [0x0BB8]:4 ; MOV [0x0BA8],0
```

So timer A is started **in both cases, but from different places**: for a
regular transmission, on the transition into level 4; for ssg, from another point.
Timer B (60 ticks) always starts at level 4.

This is already the **third** place in the firmware where
`GETRIEBE_ART == ssg` is singled out (the first two: frame attribute getter `0xFAFEB3`
and indicator module reset `0xFAFDC6`).

### Caveat

The purpose of the timeouts themselves (what exactly is displayed for 32 and 60 ticks)
has not been established — that requires tracing who reads the "done" flags
(bits 4/5 of mask `0x0BB8`). The structure itself is completely clear.


## ★ Readers of bits 4/5 of mask 0x0BB8 (2026-08-04)

There are 19 total references to `0x0BB8`. Setting/clearing happens inside the
already analyzed `0xFB6DE7` and `0xFB6F38`; there are **two external readers**.

### Bit 4 (timer A, 32 ticks) -> ONLY for ssg

`0xFB7986`, and the decisive part is the conditions preceding it:

```
FB7970: A = [0x09FB] >> 6      ; GETRIEBE_ART
FB7979: BZ  -> continue        ; ONLY if == ssg (2)
FB797B: JMP -> exit            ; otherwise the block is skipped entirely
FB797E: BBS [0x0C31]:0 -> continue
FB7986: BBS [0x0BB8]:4 -> continue       ; only if timer A has finished
FB798E: ... actual work
```

So timer A (32 ticks) is a **delay before enabling a display branch
specific to the sequential gearbox**. Regular gearboxes never enter here
at all.

This is the **fourth** place where the firmware singles out
`GETRIEBE_ART == ssg`. Full list:
1. frame attribute getter `0xFAFEB3`;
2. indicator module reset `0xFAFDC6`;
3. timer A launch in `0xFB6DE7` / mirror site `0xFB6D4D`;
4. this branch `0xFB7970`.

### Bit 5 (timer B, 60 ticks) -> showing element 0x1E

`0xFB7642`:

```
FB763B: A = [0x410E] & 0x0C ; BZ -> skip         ; CAN buffer byte
FB7642: BBC [0x0BB8]:5      -> skip              ; timer B has not finished
FB7647: BBC [0x0C39]:4      -> skip
FB764C: PUSHW 0x20 ; PUSHW 1 ; PUSHW 0x1E
FB7654: CALL 0xFB65C7                            ; show element 0x1E
```

`0xFB65C7` is the function that shows an element by ID (nearby, at
`0xFB7630`, is the same call with ID `0x1F`). `0x410E` lies in the
CAN receive buffer area (recall that `0x1D2` is unpacked from `0x4140`).

Meaning: element `0x1E` is allowed to be shown only after 60 ticks have
elapsed since entering level 4, a confirmation has arrived on the bus,
and flag `[0x0C39]:4` is set. A classic guard against displaying on a
cold/uninitialized system.

### Summary of timers

| Timer | Threshold | What it gates |
|---|---|---|
| A (`0x0BA8`, bit 4) | 32 ticks | display branch **only for ssg** |
| B (`0x0BA9`, bit 5) | 60 ticks | showing element `0x1E` (plus CAN and flag conditions) |


## ★ 0xFB65C7 — showing an element by ID (2026-08-04)

### Signature and logic

`show_element(id, flag, cond)` — three words passed on the stack; the last `PUSHW`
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
This matches module `0xFB6DE7`: it cleared `0x0BC0`, `0x0BC3`, `0x0BC6`... and
`0x0BBA + 3*2 = 0x0BC0`, meaning it zeroed elements numbered 2, 3, 4, and onward.
Bit 4 of byte `+0x02` of an entry = "element registered"; without it, nothing is
displayed.

The second filter is a **bit condition table at `0x2888`**, indexed by the
third argument.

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
`0xFB6DE7` (10, 18, 21, 23, 24, 26) — the very same table.

### ⚠️ Correction to my wording

I wrote "elements 0x1E/0x1F/0x20." **That was inaccurate**: `0x1E` really is
an element ID, while `0x20` in the same call is the third argument
(condition index), not an element. `0x1F` is an element ID in the call at
`0xFB7633`, which did not fall into my set of reachable addresses.

### What has NOT been established

What each ID displays visually. That requires analyzing `0xFB628B`
and how element content is built. The mechanism itself is completely clear.

### Value for the project's side goal

This is the sought-after mechanism for "show an arbitrary element by ID":
element registry `0x0BBA` (3 bytes per element, bit 4 of field +2 = enabled),
condition table `0x2888`, single entry point `0xFB65C7(id, flag, cond)`.
This is the place to look when attempting to display on-board voltage and
coolant temperature in a stock slot.


## ★ How element content is built: the message queue (2026-08-04)

### 0xFB628B — content dispatcher

391 instructions; calls **35** renderer functions from the
`0xFAE924 ... 0xFAF2D8` family (the same module where the gear indicator lives).
A large chain of checks on the element ID and status flags
(`[0x0BB1]`, `[0x0C78]`, `[0x0C79]`, `[0x410E]`), each branch calling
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

So `0xFAF5A5(content_id, style4, mode2, flag)` assembles a compact
descriptor and passes it along.

### 0xF9EDEE — enqueue into the ring buffer

```
F9EDF2: AND CCR,0xBF          ; critical section
F9EDF4: RW0 = [0x06CF]        ; head
F9EDF8: RW1 = head + 1
F9EDFB: RW4 = 0x2A (42)       ; ring size
F9EE02: DIVW A,RW1            ; (head+1) mod 42
F9EE04: A = [0x06D0]          ; tail
F9EE09: BZ -> exit            ; ring full — message is dropped
F9EE19: [0x06CF] = new head
F9EE1C: OR CCR,0x40           ; end critical section
F9EE1E: head << 3             ; entry offset = index * 8
```

**Ring buffer of 42 entries × 8 bytes**, head `0x06CF`, tail `0x06D0`.
Consumer — around `0xF9EAB0` (reads and advances tail); queue reset —
`0xF9EEE0`/`0xF9EEE3` (zeros both indices).

### Complete content-building chain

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

### Value for the side goal

The architecture turned out to be a **message queue**, not direct writes to
video memory. This is fundamental: to display a custom value, there is no need
to touch the raster — it is enough to push a descriptor into the ring. Entry points:
`0xFAF5A5` (packing) and `0xF9EDEE` (enqueue). Limitation — the ring holds
42 entries; on overflow a message is silently dropped.

### What has NOT been established

The meaning of specific `content_id` values (for example `0xCF` from the call at `0xFB62D0`) and
the format of the 8-byte queue entry. That requires analyzing the consumer
around `0xF9EAB0`.


## ★ Format of the 8-byte queue entry and the consumer (2026-08-04)

### Ring buffer

| What | Address |
|---|---|
| buffer base | **`0x057C`** (`ADDW A, 0x057C` at `0xF9EE22`) |
| size | 42 entries x 8 bytes = 336 bytes (`0x057C..0x06CB`) |
| head (producer) | `0x06CF` |
| tail (consumer) | `0x06D0` |

The producer copies the entire entry: `RW0=8 ; MOVSI` from the struct
built by the caller. So the **entry format = the struct constructed by
`0xFAF5A5`**.

### Entry format (8 bytes)

| Offset | Size | Contents |
|---|---|---|
| +0 | 2 | **`content_id`** (16 bits, arg1) |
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

Reads the entry via pointer `RW1` and dispatches to the renderers:

```
F9EA9D: MOVW A, @DTB:RW1       ; +0 = content_id
F9EA95: MOV  A, @RW1+0x04 ; &3 ; +4 = mode (2 bits)
F9EAA0: CALLP [0xFD7530]       ; renderer, variant 1
   or
F9EAAB: CALLP [0xFD75B0]       ; renderer, variant 2
F9EAB0: [0x06D0] = ([0x06D0]+1) mod 42   ; advance tail
```

The final renderers are **`0xFD7530`** and **`0xFD75B0`**.

### Summary: full path from "show element" to pixels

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

The meaning of specific `content_id` values (what exactly, for example, `0xCF` draws)
and how renderers `0xFD7530`/`0xFD75B0` turn it into an image —
that is the next level, separate work.


## Studied 11 drive2.ru articles "Coding with Meaning" (2026-08-04)

A sequential series (parts 1-11) on coding BMW E60/E63/E89.
Most of it is general theory (FA/VO structure, identifiers, SSD files
for virtual simulation), with almost nothing directly about the E90/E9x
KOMBI or the bezel. However, three parts provide concrete techniques
applicable to the project.

### Part 6 (l/9267919) — DIRECT PRECEDENT for the project's secondary goal

The author reflashes the **fuel consumption gauge (KVA) to show oil
temperature** by editing NETTODAT — which is the exact technique needed
for the voltmeter and coolant temperature.

- Block at address `0x3105`, 18 (0x18) bytes: byte 0 — checksum,
  byte 1 — initial needle position, byte 2 — damping factor,
  bytes 3-12 — five 16-bit input range points, bytes 13-22 — stepper
  motor control points, byte 23 — configuration bits.
- **Bit 0 of byte 23 — needle function switch**: `0` = economizer
  (fuel consumption), `1` = oil temperature. Changing the byte `0x6E` →
  `0x6F` switches the entire needle assignment.
- Range points in little-endian, with offset: `76 00 94 00 A8 00 BC 00 DA 00`
  → 118/148/168/188/218, minus offset 48 → 70-170°C.
- Tooling: Tool32 + `codierdaten_lesen` + `KOMB60.PRG` (E60/E63; on our
  E89 we use `KOMB87.PRG`, the same class of tool).

**Conclusion: BMW has a built-in "same needle/indicator, different
physical quantity" mechanism controlled by a single configuration bit.**
Direct analogy for the project: you don't necessarily have to draw a new
element — you can check whether one of the existing needles/numeric
fields already has an assignment switch.

### Part 7 (l/9423788) — block map of the 0x31xx address family

```
0x3100  speedometer
0x3101  cruise control slider
0x3102  fuel gauge
0x3103  tachometer
0x3105  KVA / oil temperature (see part 6)
```

**Matches the address family in our own traces** —
`00300000`, `00300100`, etc. in the `Steuerung_Anzeige_1`/`Check-Control`
block is a different SGBD (KOMBI PL2, not KOMB60), but the general
addressing principle of "needle/element = block at a fixed offset" is
confirmed on another cluster family.

### Part 11 (l/487094372416880761) — KEY TECHNIQUE: exposing hidden parameters

The author finds an **undocumented but actually used byte**
(`00380017h`, value `9Dh`) in a section marked `UNBELEGT`
("unassigned"), and **adds a custom parameter name for it**
(`AC_EC_SPANNUNG`) to the FSW/PSW dictionaries plus an entry in the
`.Cxx` index — after which NCS Expert begins displaying it and lets you
change it like a normal coding parameter.

Criterion for distinguishing "truly unused" from "hidden, but real":
**"truly unused regions typically contain values like FFh"**. A
non-zero/non-FF byte in an `UNBELEGT` region is a candidate hidden
parameter.

**Direct applicability to the project:**
1. The undocumented field we found — `0x1D2` byte 1 bits 0-1
   (read only by DKG clusters) — can be **formally registered** using
   this exact technique: give it a name in SWTFSW/SWTPSW and add an entry
   to `KMBI_PL2.C08`, after which it becomes visible and editable in
   NCS Expert as a regular parameter, not just as a byte in NETTODAT.
2. The same technique works for finding **other** hidden parameters in
   KOMBI PL2 blocks — look for bytes other than `FF` in
   `UNBELEGT`/reserved regions using the same heuristic.
3. Independently confirms the `PARZUWEISUNG_FSW` format
   (`BLOCKNR×100h + WORTADR`, `MASKE`), which we already derived earlier
   via BimmerDaten — agreement across two independent sources.

### Other parts (1-5, 8-10) — general theory, not directly applicable

Parts 1-3: FA/VO structure, identifiers, manual NETTODAT editing
(general principles already applied in the project).
Part 4: editing KOMBI E60 coding directly via Tool32 (address
`00310100h`) bypassing standard NCS restrictions — the same class of
technique we used to read `KMBI_PL2`, but for E60/E63 rather than our
E89 family.
Part 5: automating checksums when coding via NETTODAT — useful to know
during practical edits (no need to compute XOR manually).
Parts 8-10: SSD files for off-car simulation, coding index (CI)
identifiers, SWT dictionary structure — background theory confirming the
analysis already done, without offering a new practical path.

### Summary

The most valuable parts are part 6 (precedent for switching needle
assignment) and part 11 (technique for exposing/registering hidden
parameters). Both apply directly to the next step of the project:
searching the `KMBI_PL2` region for undocumented non-zero bytes as
candidates for hidden parameters (including, possibly, an already
existing switch to "show system voltage" or "coolant temperature" on
one of the digital fields, not only on the needles).


## Search for non-FF bytes in uncovered regions of KMBI_PL2.C08 (2026-08-04)

No direct list of `UNBELEGT1`/`UNBELEGT2` entries was found in the
binary — those names appear once, as part of the generic `.Cxx` format
schema template (along with `CODIERDATENBLOCK`, `KENNUNG_K`, etc.)
present in every KOMBI PL2 index, rather than as a list of actually
reserved addresses for this specific one. There are no real entries of
that type for our index.

Took a practical path to the same end: found the trace block bytes
**not covered by any named parameter** in `KMBI_PL2.C08` (329 parameters
total) and checked them for non-`FF` values. 76 positions out of 297
bytes turned out to be uncovered and non-zero/non-FF. **Most are not
hidden parameters**, and it is important not to confuse them:

### Category 1: likely table/array data, not individual parameters

`WEG` (bytes 2,4,6,8), `Tank_Prozess` (bytes 10-18), and `Tank_Input`
(bytes 10-28) do have parameters in C08 (5, 11, and 7 respectively),
but those cover only part of each block — the rest looks like
continuous meaningful numbers (`2C 3A 40 46 18 29 31 37` in
Tank_Prozess), similar to the range-point array from the drive2 article
(parts 6/7 — five 16-bit points for the fuel needle). The simple
line-by-line BimmerDaten parser only decodes single-byte bit parameters
and does not extract such arrays as a single named parameter. **This
does not mean no parameter exists** — it most likely exists as an
"array" type that our parser does not decode.
`CHECKCONTROL_ALIVE` bytes 9,10 (`0x00` in both traces) — looks like
genuine padding/reserved space.

### Category 2: real candidates — isolated unlabeled bits inside otherwise coded bytes

| Block | Byte | Covered by mask | Free | Value (box=nobox) |
|---|---|---|---|---|
| **Steuerung_Anzeige_1** | **17** | none (0 parameters) | entire byte | **`0x0F`** — an entire unnamed byte in the "display control" block |
| Ausstattung_PL2 | 10 | `0x3F` (FLA_VERBAUT, etc.) | `0xC0` (bits 6-7) | `0b11` |
| ACC | 5 | `0x4F` (TEMPOMAT_SETZ_ANZ_DAUER + one more) | `0xB0` (bits 4,5,7) | `0b1011` in upper nibble |
| Check-Control | 63 | `0x01` | `0xFE` (bits 1-7) | `0x00` |

**The strongest candidate is `Steuerung_Anzeige_1` byte 17.** This is
the "display control" block (35 named parameters across the other 17
bytes), yet byte 17 is not covered by any of them while holding the
non-FF value `0x0F`, identical on both clusters. By the criterion from
the drive2 article (part 11): "truly unused regions typically contain
FF" — this byte does not match that criterion, making it a candidate
for an undisclosed parameter in the exact sense described in the article.

### ⚠️ Important caveat

None of the candidates appear, by block name, to be related to system
voltage or coolant temperature — there is nothing similar among the
names. The values `0x0F`/`0b11`/`0b1011` could be anything: a
manufacturer engineering field, a version, reserved for future use,
rather than an "enabler for the desired feature." Both candidates yield
the **same** value on both clusters — so testing the hypothesis about
a byte's meaning by toggling its value (as in the article, part 11: add
a name in SWTFSW and in C08, set `wert_02`, recode, and observe what
changes) can only be done in practice, experimentally, on your own car.

### How to proceed with this (if you decide to try it)

The technique from drive2 article part 11 is applied as follows:
1. Add a new KEYID→name pair to `SWTFSW03.dat` (for example,
   `SA_TEST_BYTE17`).
2. Add a `PARZUWEISUNG_FSW` entry to `KMBI_PL2.C08` pointing at
   `Steuerung_Anzeige_1` byte 17, mask `0xFF`, and in `SWTPSW03.dat` —
   values `wert_01`(0x0F, current)/`wert_02`(another value, for testing).
3. Recode via NCS Expert on **your own** cluster (not on a production
   unit without a backup) and observe what changes on screen or in
   behavior.

This is a first verification step for an experiment, not a guarantee
that byte 17 is related to the project goal (voltmeter/coolant temp).
Significance can only be confirmed experimentally.


## ★ 0xFD7530 and 0xFD75B0 analyzed: two different rendering mechanisms (2026-08-04)

Both take `content_id` (the first field of a queue entry, `@RW3+0x06`)
and represent **two independent paths** from `content_id` to calling
the final "painting" primitive. A shared detail: both contain the idiom
`LSLW,#0x0E; LSRW,#0x0F` — extracting **bit 1** of a byte.

### 0xFD7530 — path via direct descriptor table

```
FD7534: id = entry+0x06
FD7537: if [0x4642]==0 -> return                ; global "subsystem ready" flag
FD753C: if id==0 -> return
FD7540: RL2 = CALLP [0xF9EF7C](id)              ; descriptor = &0xF825B2 + id*8
FD754D: flag = @RL2+0x07, bit 1
FD7559: CALL 0xFD421A(flag)                     ; if flag==1: check
                                                ;   IO[0xD5] bit1 (ADB bank) —
                                                ;   looks like "peripheral/font
                                                ;   ready"
FD755E: if check failed -> return
FD7562: limit = CALLP [0xF9E892](id)            ; table 0xF81A72[id]:
                                                ;   0xFFFF if id>=0x2D0
                                                ;   or table entry != 0
FD7568: if limit >= 0x1E0 (480) -> A=1, else bit-test in
FD757C:   bitmap 0x464F[limit>>3], bit (limit&7)
FD7599: if condition not met -> return
FD75A7: CALL 0xFD4DDF(id, arg+0x08, arg+0x0C, arg+0x0A)   ; <<< FINAL CALL
```

**`0xF825B2`** — static descriptor table with "one 8-byte entry per
`content_id`" (index `id*8`), seemingly resources/font/metadata for the
content type. **`0x464F`** — bitmap of permitted `content_id`s (or
their derived values, `limit`), up to 480 positions (60 bytes).

### 0xFD75B0 — path via display slot pool

A different architecture: not a static table indexed by `id`, but a
**pool of active "slots"** — table `0x43BC`, 10-byte entries, word
`+0x00` = which `content_id` currently occupies the slot, byte `+0x09`
bit 1 = "active" flag.

```
FD6042: linear scan of slots via iterator FD49CD/FD4B26(1,4,1),
        compare table[slot].content_id == target id -> return slot
        index or 0xFF if not found
FD75B0: slot = FD6042(id)
  if slot not found (0xFF):
    CALL 0xFD49CD(2,4,1)        ; try to allocate a new slot via iterator
  else:
    confirm table[slot].id == id (could have been reused)
    clear active flag (AND ...,0xFD -- clear bit 1)
    CALL 0xFD514C(slot, id)     ; <<< FINAL CALL — render into slot
    if slot occupied by another id -> free old (0xFD4B26) and
    retry, up to 0xFF
```

This is a classic **display element pool manager**: the screen has a
limited number of simultaneously active "slots" (likely display
rows/cells), `content_id` is bound to a slot dynamically, and older
ones are evicted when space runs out.

### Summary: two rendering styles

| | `0xFD7530` | `0xFD75B0` |
|---|---|---|
| Table | `0xF825B2`, static, 8 B/entry, index = `id` directly | `0x43BC`, slot pool, 10 B/entry, `id` searched/assigned dynamically |
| Validity check | bitmap `0x464F` + IO readiness | slot occupancy |
| Final call | `0xFD4DDF(id, x, y, ...)` | `0xFD514C(slot, id)` |

Likely reason for the split: `0xFD7530` is for content with a fixed
screen position (id uniquely determines placement, static table);
`0xFD75B0` is for content competing for a limited number of identically
formatted spots (e.g., list rows/Check-Control message queue, rather
than permanent fields like the speedometer).

### Analysis boundary — intentionally stopped here

`0xFD4DDF`, `0xFD514C`, `0xFD49CD`, `0xFD4B26` (the drawing primitives
themselves and the pool iterator) are **not disassembled**. That is the
next layer down — transitioning from "content dispatch" to actually
writing pixels/segments. At this point enough is established for the
practical goal: to put a number on screen, you must either (a) obtain a
`content_id` that already has an entry in `0xF825B2` and its bit
enabled in `0x464F`, or (b) go through the `0x43BC` slot manager. Both
paths are guaranteed to be checked against garbage: the chain of checks
(readiness, bitmaps, slot occupancy) protects against rendering
non-existent content, not something you can bypass without understanding.


## ★ 0xFD4DDF and 0xFD514C analyzed: reached the generic layer (2026-08-04)

### 0xFD4DDF — two-line content dispatcher

400+ instructions. Works with the same `0x43BC` slot pool as
`0xFD75B0`, but **reserves/uses TWO slots per `content_id`** — a
characteristic pair of calls at the tail:

```
FD4F3D: CALL 0xFD514C(slot, 1)     ; line 1
FD4F46: CALL 0xFD514C(slot, 2)     ; line 2
```

This fits two-line content (for example, Check-Control message
title+body), unlike `0xFD75B0`, which occupies a single slot.

At the very end, after the slot operations, a final trio is called:

```
FD5129: RW0 = CALLP [0xF9F400](id, arg2)   ; stub -- RETP ONLY, does nothing
FD5135: CALLP [0xF9F322](RW0, id, 0)
FD5141: CALLP [0xF9F471](RW0, id, 0)
```

**`0xF9F400` turned out to be an empty stub** (`LINK; RETP` with not a
single substantive instruction) — in this specific pipeline path the
value is not computed here; it has already been prepared higher up the
call stack (in the unanalyzed `FD4578`/`FD4888`/`FD4994`/`FD4814`/
`FD48B6`/`FD492D`/`FD4C98`).

### 0xF9F322 / 0xF9F471 — not formatters, but cached buffers

Both are structured identically: a "key/buffer" pair in RAM
(`[0x073C]`/`[0x073F]` for the first, `[0x0706]`/`[0x0709]` for the
second). If the new key matches the previous one, work is skipped (the
value is already in the buffer from last time). If it differs,
`0xFCF66E(buffer, source)` is called.

**`0xFCF66E` is `strcpy`**: copies bytes from source to destination up
to the null byte. Pure string utility, nothing display-specific.

```
FCF670: dest = arg1 ; src = arg2
FCF676: loop: dest[i] = src[i] ; if src[i]!=0 continue
```

### Vertical analysis summary

Traced the chain 9 levels down — from the CAN message to this point:
```
CAN 0x1D2 -> RAM 0x09FB -> attribute getter -> show_element ->
dispatcher -> descriptor packing -> ring queue -> consumer ->
FD4DDF/FD75B0 (slot manager) -> F9F322/F9F471 (buffer+cache) -> strcpy
```

**Here the code becomes a completely generic string-buffering layer**,
unrelated specifically to gear display or any single content type — it
is infrastructure used identically by all `content_id`s. The actual
value computation (reading a sensor/counter, converting a number to
text) happens **before** this point, in functions specific to each
content type that have not yet been analyzed:
`FD4578`, `FD4888`, `FD4994`, `FD4814`, `FD48B6`, `FD492D`, `FD4C98`.
None of them contain a division (`DIVUW`/`DIVU`) — meaning number
formatting, if it lives here, does not use "digit-by-digit" arithmetic,
but something else (a table, BCD, or it sits even deeper).

### Recommendation for continuing (if you decide to)

Further vertical descent through `FD4DDF`/`FD514C` has low payoff — it
is shared infrastructure. **Faster path to the voltmeter/coolant temp
goal**: take an existing numeric `content_id` that already displays a
similar value (for example, outside temperature — known to be served by
`F9CEC9`/`F9CEC3` from the level 3->4 transition, tied to the
`Aussentemperatur` block), find its entry in the `0xF825B2` descriptor
table (via `id*8`), and trace its own formatting path — this will show
a concrete, working "sensor -> number -> on-screen text" example faster
than continuing to analyze the shared slot infrastructure.


## ★★ Found the digital BC (Bordcomputer) block: speed/consumption/range/avg consumption (2026-08-04)

At the owner's request, shifted focus from outside temperature (a
different display) to the digital on-board computer block — and found
the exact family of modes we need.

### 0xF9EF7C — confirmed: descriptor by content_id

```
F9EF7C: id = @RW3+0x06
        if id < 0 -> return NULL (0)
        else: address = 0x00F825B2 + id*8   (LSLL,#3 = *8)
```

Static descriptor table, 8 bytes per entry, index = `content_id`
directly. Confirms the analysis from the previous step.

### Found the digital BC display mode switcher

**`0xFE9AB6` — `next_bc_mode(current)`**: `mode = (current+1) mod 6`,
skipping modes not enabled by coding:

```
if [0x1610]==0 and mode==2: check validity via pointer [0x544C]
if mode==4: if DIGITAL_KVA is NOT enabled (Ausstattung_PL2 byte8 bit7,
            RAM 0x0A9C:7) -> skip, take next
if mode==5: if BC_DIGITAL_V is NOT enabled (Steuerung_Anzeige_1 byte1
            bit1, RAM 0x13AB:1) -> skip
if [0x1610]==0 and GETRIEBE_ART in {automatik,ssg} (not manual):
    stop on any mode
else (manual): mode==0 is skipped unless predicate FAD862 allows it
```

**Mode dispatcher — `0xFE979E`**, branching on `RW1` (0-5):

| Mode | Handler | Value source | Formatter | Most likely meaning |
|---|---|---|---|---|
| 0 | `0xFE996C` | — | — | unidentified |
| 1 | `0xFE9819` | `0xFCB739` | `0xFE9BDD` (own) | **likely RANGE** (own formatter, no constants shared with consumption) |
| 2 | `0xFE9856` | via pointer `[0x5448]` | — | unidentified (pluggable handler) |
| 3 | `0xFE97DE` | `0xFCAFC5` | `0xFE9B60` (same as mode 4!) | **likely AVG CONSUMPTION** (same quantity class as mode 4) |
| **4** | `0xFE9909` | `0xFE9A4E` | `0xFE9B60` | **DIGITAL CONSUMPTION (DIGITAL_KVA)** — confirmed by coding gate |
| **5** | `0xFE98A9` | `0xFCB7F6` | `0xFE9C06` (own) | **DIGITAL SPEED (BC_DIGITAL_V)** — confirmed by coding gate |

**Modes 4 and 5 are proven** — tied to specific named coding
parameters (`DIGITAL_KVA`, `BC_DIGITAL_V` from `KMBI_PL2.C08`). Modes 1
and 3 are a **hypothesis** based on structural similarity (shared
formatter with consumption for mode 3, dedicated one for mode 1), not
confirmed by names.

### Consumption smoothing — 0xFE9909 (mode 4)

```
FE990D: raw = CALL [0xFE9A4E]
FE9913: if raw == 0xFFFE (no data) -> use previous filtered value
        else: if F9FF7E([0x2CFE],[0x2D00]) did not pass:
                  [0x2D02] = raw ; [0x2D00] = CALLP F9FF7A(...)
              else: use [0x2D02]
```

Classic instantaneous-consumption filtering — smoothing against jumpy
readings, typical "instantaneous consumption" behavior across on-board
computers.

### Raw consumption value source — 0xFE9A4E

Does not work with the CAN buffer directly (unlike `0x1D2`) — calls
`0xFBEC36` (fetch raw + unit indicator via `0xFC1ACD`), then rescales
using one of three constants depending on units:
`0x2710`(10000), `0x6E58`(28248), `0x5BE1`(23521) — these are
L/100km ↔ mpg (imperial/US) conversion factors. Missing-data sentinel
is `0x03E7` (999).

### Speed source — 0xFCB7F6

Not a single source, but a chain of candidates with validity checks:
`CALLP [0xFAE649]` → if invalid and flag `[0x0C50]:2` is not set →
`CALLP [0xFAE63C]` → if invalid → `CALLP [0xFAE5A3]`. Looks like
selection among multiple speed sources (wheel sensor / ABS / backup).

### Analysis boundary

Did not reach the specific CAN addresses/messages where `0xFBEC36` and
the `FAE649/FAE63C/FAE5A3` chain get their raw data — that is the next
level down, analogous in spirit to how the `0x4140` buffer was found
for `0x1D2`. Also unanalyzed are the mode 0 and 2 handlers and the
number formatters themselves
(`0xFE9B60`,`0xFE9BDD`,`0xFE9C06`,`0xFE9C06`) — that is most likely
where the actual number-to-text conversion lives (division/modulo by 10,
etc., not found at the previous layer).

### Practical value for the project goal

This is the closest path found to what is needed for the voltmeter and
coolant temperature: a **ready-made, coding-controlled, cyclic BC
display infrastructure** with a clear pattern
`raw_fetch -> (optional smoothing) -> formatter -> show_element`.
When adding a new value, the natural path is not to build a separate
element from scratch, but either to extend this `next_bc_mode` cycle
with a seventh mode, or to reuse one of the existing ones (0, 2 —
unidentified, potential candidates for replacement/extension).

## ⚠️ Correction: 0xFE9B60/0xFE9C06 are NOT formatters, but range sanitization (2026-08-04)

Analysis showed that what the previous note called a "formatter" is
actually a set of functions for **clamping the value range based on the
unit of measurement**, called BEFORE real formatting rather than instead
of it.

### 0xFE9C06 (mode 5, speed) — 12 instructions, no calls

```
if value != 0xFFFE (no data):
    if value > 0x270F (9999) -> clamp to 9999
```

### 0xFE9B60 (modes 3 and 4, consumption) — dispatcher by unit of measurement

`0xFC1ACD` returns the unit code (0-3), each with its own range:

| Unit code | Min | Max |
|---|---|---|
| 0 (default) | — | `0x18B` (395) |
| 1 | `0x46` (70) | `0x3E7` (999) |
| 2 | `0x3C` (60) | `0x3E7` (999) |
| 3 | `0x19` (25) | `0x3E7` (999) |

Plausibly: unit 0 is L/100km×10 (max 39.5), units 1-3 are different
variants of mpg (UK/US) and km/L, with non-overlapping valid ranges of
reasonable consumption values.

### Significance of the finding

**The actual number-to-text conversion has not been found yet.** It happens
either (a) in code that receives the already-clamped value from these
functions and runs AFTER them (not checked yet — we disassembled the
caller before these functions, so we need to go one level up and see what
happens to the result after calling the clamp), or (b) via a lookup table
(precomputed lookup instead of division), which would explain why none of
the previously checked functions (`FD4578`, etc.) contained `DIVUW`.

Status update: the practical chain for the BC display now looks like this:

```
raw_fetch -> (smoothing, consumption only) -> range clamp by unit of
measurement (FE9B60/FE9C06) -> ??? number-to-text (not found) ->
show_element/queue -> rendering
```


## ★★★ Found number-to-text: 0xFDC80D — universal itoa() (2026-08-04)

Went back to the caller right after the `0xFE9C06` clamp in the mode 5
handler (`0xFE98A9`) and found the actual formatting.

### Tail of 0xFE98A9 — building the "INT.FRAC" string

```
FE9A00: DIVUW value/10                  ; quotient = integer part/10... (see below)
FE9A0C: RW1 = CALLP [0xFDC80D](quotient) ; <<< formats the INTEGER part to ASCII
FE9A22: buf[RW1] = 0x2E                 ; '.' decimal point
FE9A2B: DIVUW value/10 -> remainder     ; last digit (tenths)
FE9A2E: digit = remainder + 0x30        ; '0'..'9' ASCII
FE9A3C: buf[RW1+1] = digit
FE9A44: buf[end] = 0                    ; null terminator
```

Output format is **`INT.F`** (integer part plus one digit after the
decimal point).

### 0xFDC80D — universal 32-bit integer to decimal string converter

```
result = FDC80D(value, output_buffer)
```

Classic algorithm (no variable-length stack):
1. **Loop 1** (`FDC81F-FDC839`): divides `value` by 10 via `FCF48C`,
   while accumulating the divisor `10^(N-1)` in `@RW3-0x04` by multiplying
   it by 10 via `FCF5A0` on each iteration until the quotient becomes 0 —
   i.e., **first counts how many total digits** are in the number.
2. **Loop 2** (`FDC83D-FDC874`): extracts digits from most significant to
   least significant: quotient = `value / divisor` (`FCF48C`),
   digit = `quotient % 10` (`FCF52F`), `digit + 0x30` → ASCII, writes to
   `output_buffer[pos]`, then `divisor /= 10` and repeats.
3. Returns `RW0` = number of digits written.

Helper routines — software implementation of 32-bit operations (the chip
has no hardware 32-bit divider):
- **`0xFCF48C`** — unsigned 32/32 division (with a fast path through
  hardware `DIVUW` when the divisor fits in 16 bits; otherwise a classic
  shift-and-subtract algorithm with normalization via `NRML`)
- **`0xFCF52F`** — same algorithm, returning the remainder instead of the
  quotient
- **`0xFCF5A0`** — 32-bit multiplication via a combination of `MULUW`

### Summary: complete, confirmed BC display chain

```
CAN/sensor -> raw_fetch -> (smoothing, for consumption) ->
  range clamp by unit of measurement (0xFE9B60/0xFE9C06) ->
  0xFDC80D(value, buf) -> "INT" (32-bit itoa, FCF48C/FCF52F/FCF5A0) ->
  append '.' and one fractional digit ->
  show_element / ring queue -> slot manager -> rendering
```

**`0xFDC80D` is a ready-made, universal, 32-bit-tested "number → ASCII
string" converter, not tied specifically to speed or consumption.** This
is the key finding for the project's practical goal: to display board
voltage or coolant temperature as a number on screen, we don't need to
write our own numeral-to-text routine — we can call `0xFDC80D(value, buf)`
directly and get a ready-made decimal string, just like the rest of the
firmware does.

### Next steps, if continuing on the practical side

1. Check the corresponding tail in the mode 4 handler (consumption,
   `0xFE9909`, after its own clamp `0xFE9B60`) — very likely it uses the
   same "0xFDC80D + dot + fractional digit" pattern, though not yet
   confirmed by reading the code.
2. Understand the buffer output format in `show_element`/descriptor
   `0xF825B2` — how the ASCII string enters the `content_id` record (the
   last missing link between "I have a ready string" and "it appeared on
   screen").
3. Find the source of raw voltage/temperature values on the bus (this part
   is not directly inside the KOMBI firmware — physical DME/PT-CAN, a
   separate ECU not present in the available dumps).


## ★★★ Three questions closed: BC draw path, and voltage/coolant sources (2026-08-04)

### 1. Mode 4 (consumption) confirmed — literally the same code

`0xFE9909` (mode4) does a `JMP` (not `CALL`, i.e. no new stack frame) into
the shared tail `0xFE99A5`, byte-for-byte identical to the tail of
`0xFE98A9` (mode5, speed). This isn't "similar code" — it's **the exact
same code**, shared by modes 3/4/5. The `0xFDC80D + '.' + one fractional
digit` formula is confirmed for consumption just as strictly as for speed.

### 2. How the string reaches the screen — FOUND A SECOND, SEPARATE DRAW PATH

An important correction to the previous picture. Tracing where the output
buffer comes from (`0xFE930E`, which calls the mode dispatcher `0xFE979E`)
revealed that **the digital BC display does NOT go through the
`content_id` / ring queue / slot pool system**
(`FB65C7`/`FD4DDF`/`FD75B0`/`0xF825B2`) that we analyzed earlier. It has
**its own, more direct path**:

```
0xFE930E: buffer = local variable on the stack (LINK 0x1E, ~26 bytes)
  -> CALL 0xFE979E(mode, ..., &buffer)    ; get the formatted string
  -> CALLP [0xFDB9E0] / [0xFDBB85]        ; measure text width
  -> CALLP [0xFDBC25]                     ; fill background (same fill
                                          ;   primitive as in the frame!)
  -> CALLP [0xFDB9F0]                     ; measure string for centering
  -> CALLP [0xFDC0D1]                     ; DRAW TEXT
```

**`0xFDB9F0` and `0xFDC0D1` are the EXACT SAME text measurement and
drawing functions** used in the very first function analyzed in the
project — `0xFE616F`, which draws the gear letter and the square frame
around it! `0xFDBC25` (fill) is from the same family as `0xFDBA65`
(dithered fill of the frame outline).

**Conclusion: the firmware has at least two independent screen output
mechanisms.** The `content_id`/queue/slots system is likely for
Check-Control messages and icons. The direct
`format -> measure -> center -> fill -> draw text` path is for digital
readouts (speed, consumption) AND for the gear indicator. **This is good
news: the mechanism needed for the project's goal is the exact same one
already fully analyzed from the start of the investigation.**

### 3. Do we need a DME dump? NO — confirmed on two independent grounds

The owner's intuition is right. Checked against the community DBC project
(already available locally, no new source needed):

| Signal | CAN ID | Byte/bits | Formula | Receiver |
|---|---|---|---|---|
| **Coolant temp** | `0x1D0` `EngineData` | byte 0, `TEMP_ENG` | raw−48 = °C | **Kombi, CIC** |
| **Board voltage** | `0x3B4` `PowerBatteryVoltage` | bits 0-11, `BatteryVoltage` | raw×0.015 = V | **Kombi, CIC** |

**Both messages already list `Kombi` as a receiver** — meaning the cluster
normally receives them already (which explains where diagnostic items
`09.00 UB` and `07.00 KTMP-MOM` from early KOMB87.PRG reconnaissance come
from — now it's clear where they read those values).

We do not need to disassemble DME firmware for three reasons:
1. We don't care **how** DME computes the values internally — what matters
   is what's already on the bus, and the community DBC already documents
   it with a verified formula.
2. KOMBI is already officially listed as a receiver of both messages — so
   the KOMBI firmware likely already has an unpacker (a buffer like
   `0x4140` for `0x1D2`), just not currently used to display them on the
   main dial.
3. DME firmware is engine management — a completely different level of risk
   and effort, far beyond the KOMBI analysis already started.

**Next practical step**, if continuing: search the KOMBI firmware for
unpackers of `0x1D0` and `0x3B4` using the same technique that found
buffer `0x4140` for `0x1D2` — the idiom "read buffer, mask/shift, write to
RAM gated by an update flag." If found, they will provide a ready source
of live data that only needs to be hooked into the already understood
`format(0xFDC80D) -> measure -> draw` path.


## Search for 0x1D0 and 0x3B4 unpackers (2026-08-04): incomplete, methodological reason

### What was checked

1. **Generalized the `CLRB flag ... BBS flag,→back` idiom** (which found
   `0x1D2`) across the entire image. Found exactly 7 such pairs. Besides
   the already known one (`[0x2632]`/`0x1D2`) and a second, also
   transport-related one (`[0x2630]`, buffer `0x4170-0x4171` — looks like
   the **`0x304 GearDisplay` unpacker**, builds a character via the same
   `0xF83C64/0xF83C74` tables as the gear indicator), the remaining 5 pairs
   turned out to be ordinary state flags of various subsystems, not a CAN
   idiom.
2. **Mapped range `0x4000-0x4400`** by the "read-only, no writes"
   criterion (CAN buffer signature). Found several dense 6-8-byte
   candidate clusters.
3. **Searched for "bursts" of accesses** — several different buffer
   addresses read consecutively in a narrow instruction window (signature
   of a real unpacker). Found 5 such sites:
   - `0xFAA3BB`, buffer `0x41B4-0x41BA`: **rejected** — range checks
     `<=0x3B(59)` and `<=0x17(23)` give it away as hours:minutes:seconds
     (probably `GPS_UHR`), not temperature/voltage.
   - `0xFCCDE0` (and its two twins `0xFCCE53`/`0xFCCED0`), buffer
     `0x425C-0x4262`: content-change detector (comparison against cache
     `0x2F9C..0x2FA2`, flag `[0x2FD6]:4`) — structurally resembles a real
     CAN message unpacker, used from **three independently compiled
     places**, but no value-conversion code was found nearby
     (multiply/subtract matching `raw−48` or `raw×0.015` from the DBC), so
     its identity **could not be confirmed**.
4. **Direct search for `SUB A, 0x30`** (offset −48 from the temperature
   formula) — **zero matches** in the entire image.

### Why it didn't work (unlike 0x1D2)

For `0x1D2`, the search worked because there was a **known consumer**:
`RAM 0x0CFD`, found via the frame chain, and from there we could trace
backward to the unpacker. For `0x1D0`/`0x3B4` there is no such consumer —
KOMBI currently **does not display** either coolant temperature or board
voltage on the main dial, so there is no code that *uses* them to anchor a
backward search. And forward search (guessing a buffer via "read-only" /
"access burst" heuristics) yields candidates, but cannot unambiguously
confirm which CAN ID maps to which buffer — because the CAN controller
filter table (the "message ID -> buffer address" mapping) has still not
been found (see the earlier note on the same dead end when searching for
`0x09FB` initialization).

### More promising path for the next attempt

Diagnostic items `09.00 (UB)` and `07.00 (KTMP-MOM)` mentioned at the very
start of the investigation (EDIABAS job list from `KOMB87.PRG`) almost
certainly query a fixed **diagnostic service identifier** (analogous to
UDS "Read Data By Local Identifier"), which the diagnostic handler in
firmware resolves to a specific RAM address. If we find the dispatcher for
these identifiers (similar in spirit to the previously found coding
descriptor table `0xF8379A` — probably also an "identifier -> address,
length" table), we can reach the needed addresses directly without
guessing via buffer heuristics. That's not the same as finding the CAN
unpacker itself — it's potentially a shorter path, since the diagnostic
handler must explicitly know where to pull data from to answer a given
identifier.


## ★★★ KEY FOR PRACTICAL USE: the diagnostic protocol already does what we need (2026-08-04)

### Tool: decoderPrg.py from BimmerDaten decrypts .prg (XOR 0xF7)

`KOMB87.prg` turned out to be encrypted with a simple XOR (`0xF7`), which
is why strings couldn't be found. `BimmerDaten/decoderPrg.py` is a
ready-made EDIABAS BEST/1/BIP format decoder that gives the full list of
140 jobs with bytecode.

### Map of KWP2000 $21 (ReadDataByLocalIdentifier) identifiers

Extracted from the telegram built in each job, `82 FF F1 21 <ID>`:

| ID | Job | Meaning |
|---|---|---|
| 0x05 | STATUS_TACHO_LESEN | speed |
| 0x06 | STATUS_DREHZAHL_LESEN | RPM |
| 0x09 | STATUS_CHECKCONTROL_LESEN | Check-Control |
| 0x0A | STATUS_TANKINHALT | fuel level |
| 0x0B | STATUS_GLOBAL_KM | odometer |
| 0x0E | STATUS_KLEMMEN | terminal state |
| **0x21** | **STATUS_KLEMMENSPANNUNG** | **board voltage** |
| 0x22 | STATUS_A_TEMP_LESEN | outside temperature |

**KOMBI has no coolant temperature job at all** — neither in the list of
140 jobs nor under this service. This confirms the conclusion: DME
measures coolant temperature, and KOMBI does not expose it as its own
diagnostic parameter (even if it receives it over CAN for internal use,
such as Check-Control "overheat").

### Dispatcher for these IDs in firmware — NOT found in this session

Checked all `CMP A, 0x21` sites in the code — they turned out to be
**false positives**: comparisons against range `0x20-0x25`, likely
diagnostic **session** codes (`StartDiagnosticSession`), not a data
identifier dispatcher. The real dispatcher for `$21` requests has not been
located. Open task if returning to this question.

### ★ More important finding: built-in mechanism to override a needle value

```
STEUERN_TACHO: "Tacho auf beliebige Geschwindigkeit (0..300) setzen"
               KWP2000: $30 InputOutputControlByLocalIdentifier

STEUERN_KVA:   "Momentanverbrauch in L/100km vorgeben...
               In gleicher Weise ist die Ansteuerung der
               Oeltemperaturanzeige möglich - gleiches Argument
               für gleiche Zeigerstellung übergeben"
               KWP2000: $30 InputOutputControlByLocalIdentifier
```

BMW itself documents in the factory diagnostic job: **the KVA needle can
be overridden with an arbitrary value via the built-in `$30` diagnostic
service, and the same needle drives the oil temperature gauge** — this is
the exact trick from the drive2 article (part 6), but confirmed by
official job documentation rather than just the article's reverse
engineering.

Such jobs exist for: `STEUERN_TACHO`, `STEUERN_DREHZAHL`, `STEUERN_KVA`,
`STEUERN_TANK`, `STEUERN_ACC_ZEIGER`, `STEUERN_VWF`. Under KWP2000, the
`$30 InputOutputControlByLocalIdentifier` service normally remains active
as long as the diagnostic session is kept open (`shortTermAdjustment`) —
meaning an external device that speaks K-CAN/KWP2000 and keeps the session
alive can **continuously overwrite an existing needle reading in real
time**, without a single firmware patch and without bypassing
`AUTHENTISIERUNG`/`FLASH_SIGNATUR_PRUEFEN`.

**Limitation: confirmed only for analog needles**, not for the digital BC
display (our main finding of this session). No
`STEUERN_SPANNUNG`/`STEUERN_TEMP` jobs targeting the digital field were
found in the list of 140.

### Side, deferred finding: authentication jobs are now readable

`AUTHENTISIERUNG_ZUFALLSZAHL_LESEN` (@0x4390A) and `AUTHENTISIERUNG_START`
(@0x446AD) are now available for disassembly via `decoderPrg.py` — so
path B (reflashing) has become a step more explorable if you decide to
pursue it separately. Did not examine it in this session — it was out of
scope, and it is a separate, larger risk.


## ★★★ FOUND ADC subsystem: source of board voltage (2026-08-04)

The previous attempt to find CAN unpackers for `0x1D0`/`0x3B4` failed.
This time I came at it from a different angle and found the **right
source**: the cluster measures voltage with its **own ADC**, rather than
taking it from the bus. This follows from the diagnostic job name itself —
`STATUS_KLEMMENSPANNUNG` = "Klemmenspannung", the voltage at the
**cluster's own terminal**, and is confirmed by the code.

### ADC result handler (0xF9C4B7)

```
F9C4B9: MOV  A, IO[0x35] ; AND 0x40 ; BZ exit    ; conversion complete flag
F9C4D8: MOVW A, IO[0x36] ; ANDW A, 0x03FF        ; 10-bit result
F9C4FD: A = ch ; LSLW (x2) ; ADDW 0x02A0
F9C504: MOVW @RW4+0x00, A                        ; results[ch] = value
F9C507: MOV  @RW1+0x02B0, 1                      ; ready_flag[ch] = 1
```

| Item | Address |
|---|---|
| **ADC result array** | **`0x02A0`**, 2 bytes per channel, 10-bit (0-1023) |
| ready flags | `0x02B0`, 1 byte per channel |
| ADC registers | `IO[0x34]/[0x35]` control, `IO[0x36]` result |

### Read API

| Function | What it does |
|---|---|
| **`0xF9C607`** | `read_adc(logical_ch)` -> value |
| `0xF9C647` | same, but returns the cell **address** |
| `0xF9C58E` | alternative variant (used more often) |

All three work the same way: logical channel number -> mapping table at
**`0x29DA`** (8 bytes per entry, in RAM, populated during init) ->
physical channel -> `0x02A0 + 2*channel`.

### Seven channels (0-6)

Confirmed by diagnostic handler `0xFB07A4`, which loops `RW1 = 0..6`,
reads all channels, and puts them into the response. Right next to it
(`0xFB07ED`) is a variant that reads a single channel selected by a
telegram subparameter, with a `<= 6` check.

Channels actually used in code: **1, 3, 4, 5, 6**.

| Channel | Readers |
|---|---|
| 1 | `0xFC36BC`, `0xFC36C8`, `0xFC3755` |
| 3 | `0xFAB4B0`, `0xFBD3B0` |
| 4 | `0xFAB2B4` (in the diagnostic layer) |
| 5 | `0xF9D42A`, `0xF9D434`, `0xF9D4E0`, `0xF9D4EF` |
| 6 | `0xFBE03A` |

### ⚠️ Which specific channel is voltage — NOT yet established

Reviewed the context of each — found no unambiguous marker in any of them
(for example, conversion to millivolts, which must exist since
`STATUS_KLEMMENSPANNUNG` returns mV). Candidates by indirect evidence:
channel 4 (read directly in the diagnostic layer `0xFAB2xx`, alongside
coding and checksums) and channel 5 (most references). **Needs further
verification** — either find the conversion to mV, or empirically: apply
different voltages to the cluster and see which `0x02A0+2n` cell changes.

### Why this matters more than finding the CAN unpacker

For the project's goal this is **better** than bus data:
1. The value already sits in cluster RAM at a known address
   (`0x02A0+2n`), updated by hardware with zero dependency on CAN.
2. There is a ready-made API (`0xF9C607`) — a firmware patch can call it
   exactly the same way stock code does.
3. No need to unpack anything or synchronize with message update flags.

For coolant temperature this **does not apply** — the cluster does not
measure it with its own ADC (no job, and judging by names, no suitable
channel); it comes over CAN `0x1D0` from DME. So for coolant temp the
unpacker question remains open, while for **voltage the source is found**.


## ★★★ ANSWER: ADC channel 1 = board voltage, value in mV at 0x0FA0 (2026-08-04)

### Proof

**1. Linear conversion to millivolts** (`0xFC36E9`):
```
FC36E9: MOV A, 0x13         ; 19
FC36EB: MULUW A,RW0         ; 19 * ADC
FC36EE: MOVW A, 0x026C      ; 620
FC36F1: ADDW RW0,A          ; + 620
```
**`mV = 19 x ADC + 620`**. With a 10-bit ADC (0-1023) that yields a range
of 620 mV ... 20,057 mV — exactly what you need for measuring board
voltage through a resistor divider.

**2. Automotive thresholds with hysteresis** (`0xFC38E9-0xFC3924`) —
decisive confirmation:

| Condition | Threshold | Reset | Flag |
|---|---|---|---|
| Undervoltage | < `0x1D4C` = **7500 mV** | > `0x1F40` = 8000 mV | `[0x0FA4]:3` |
| Overvoltage | > `0x4074` = **16500 mV** | < `0x3E80` = 16000 mV | `[0x0FA4]:4` |

Classic 7.5/8.0 and 16.5/16.0 V thresholds with 0.5 V hysteresis for a
12 V electrical system. No other measured quantity could have such
thresholds.

### Summary map: where voltage lives

| Item | Address | Format |
|---|---|---|
| raw ADC reading | `0x02A0 + 2*phys_ch` | 10-bit (0-1023) |
| **voltage, millivolts** | **`0x0FA0`** | **16-bit, ready value** |
| same, 32-bit version | `0x0F9C` | 32-bit |
| state machine state | `0x0FA6` | 1..3 |
| undervoltage flag | `[0x0FA4]:3` | bit |
| overvoltage flag | `[0x0FA4]:4` | bit |
| logical ADC channel | **1** | for `read_adc(1)` = `0xF9C607`/`0xF9C58E` |

Readers of `[0x0FA0]`: `0xFC376D`, `0xFC38E9`, `0xFC38FA`, `0xFC390B`,
`0xFC391C`, `0xFCE6AB`.

### Also identified: channel 5 = outside temperature (NTC)

Channel 5 (`0xF9D4E0`) runs through linearization tables `0xF8199A` (ADC
counts: 207, 275, 358, 452, 551, 599, 644, 685, 721, 779, 818, 843) and
`0xF819B2` (values: 1440, 1280, 1120, 960, 800, 720, 640, 560, 480, 320,
160, 0). The inverse relationship (value drops as count rises) is the
characteristic curve of an NTC thermistor. That's the outside temperature
sensor, not coolant.

### What this gives us in practice

To display voltage on screen, **nothing more needs to be searched**: the
ready value in millivolts already sits at the fixed address `0x0FA0`,
updating automatically. In a firmware patch it's enough to read this word
and pass it into the already analyzed pipeline
(`0xFDC80D` -> number-to-text -> render), just like stock code does for
speed.

Coolant temperature is still unavailable from inside the cluster — it's
neither among the ADC channels (channel 5 is outside temp) nor among the
diagnostic jobs. It only arrives over CAN `0x1D0` from DME, and its
unpacker in firmware has not been found yet.

## ★★★ FOUND coolant temperature: raw value at address 0x413A (2026-08-04)

Previous attempts searched for the CAN unpacker blindly. This time I searched for the **DBC formula**
(`raw - 48 = degC`) across all encoding variants, not just
`SUB A,0x30` — and found it via `SUBW A, 0x0030`.

### Formula application site (0xF9D1BE)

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

**Exact match with DBC**: `TEMP_ENG : 0|8@1+ (1,-48)` formula
`raw - 48 = degC`, and the note about `0xFF` = "signal not available".
This is byte 0 of message `0x1D0 EngineData` from the DME.

### Map: where coolant temperature lives

| Item | Address | Format |
|---|---|---|
| **raw value** | **`0x413A`** | 1 byte, `value - 48 = °C`, `0xFF` = no data |
| validity flag | `[0x28B9]:0` | bit |
| copy for diagnostics | `0x12B8` | via handler `0xFCDB14` |
| timeout reset | `0xFB6C45` | writes 0 on signal loss |

Readers: `0xF9D1BE`, `0xF9D1CD` (main path), `0xFCDB14`
(diagnostic measuring-values block).

### Consumer 0xF9CF7E — scaling for gauge needle

```
F9CF80: A = temperature
F9CF82: ADDW A, 0x0028    ; +40
F9CF85: LSLW A            ; x2
F9CF86: MOVW [0x02F4], A
```
`(°C + 40) x 2` — a typical conversion to needle/scale position
(-40°C -> 0, +100°C -> 280). So the cluster **already uses**
coolant temperature internally.

### ADC channel 5 also confirmed

Handler `0xFCDB14` is the measuring-values dispatcher for diagnostics:
`RW1 == 1` -> reads `[0x413A]` (coolant temperature),
`RW1 == 2` -> calls `read_adc(5)`.
This independently confirms that **ADC channel 5** is a separate quantity
(ambient temperature), while coolant temperature arrives over CAN, not from the ADC.

### What remains unfound

The exact code that **writes** `0x413A` from the CAN receive buffer. There are no direct writes
(the only one is the timeout zeroing), so the write goes through a
pointer, just like the other signals and the coding applicator.
**For practical purposes this does not matter**: the value sits at a fixed
address, updates on its own, and the formula is known and matches the DBC.

### SUMMARY: both quantities found

| Quantity | Address | Formula | Source |
|---|---|---|---|
| **Battery / board voltage** | `0x0FA0` | already in millivolts | internal ADC, channel 1 |
| **Coolant temperature** | `0x413A` | `value - 48 = °C` | CAN `0x1D0` from DME |

Both are accessible from firmware at fixed addresses. Together with the previously
analyzed output pipeline (`0xFDC80D` number-to-text -> measure ->
render), this is the complete set needed for a patch that displays either one in a
numeric field.

## Where to dig next

1. **Trace the path from `RAM[0x0CF6]` to rendering.** That is the only thing
   missing for a complete proof. There is a single reader — the getter at
   `0xFAFEFD`; need to find who calls this getter and what it does with the
   returned value. From there — down to the code that places pixels/segments.
2. ~~Understand the meaning of index `RAM[0x0CFD]`~~ — **done**, see above. It is
   byte 1 bits 0-1 of message `0x1D2`, not `ShiftLeverMode`. What remains is to
   find out what EGS/DKG physically puts there (capture a log from a car with DKG
   and check whether this field changes when switching D/S/M mode).
3. **Find the CAN controller initialization code** (message registers in
   I/O space) to tie message parsing to specific IDs from the DBC.
   Searching for IDs as data constants does not work — see the DBC section.
4. **Check the remaining differing data tables.** The table-matching
   tool (searching for `ZEXTW; ADDL A,#imm32; MOVL RL2,A`) is already
   written inline — worth factoring it out into a standalone script and running
   a comparison of ALL tables across both families, not just the indicator group.
   The same trick ("every table should have a counterpart") may reveal other
   feature differences, including ones useful for the side goal with
   voltmeter and coolant temperature.
4. The remaining 62 family-unique functions have only been partially analyzed
   (the largest turned out to be peripheral shutdown). Low priority — data-driven
   search proved more productive.
5. Disassembler: `0x6E` (block transfers) is still unfinished —
   mnemonic only. Rare, does not affect conclusions.
6. **Do not attempt to flash a patched image** through the standard procedure until
   `AUTHENTISIERUNG` and `FLASH_SIGNATUR_PRUEFEN` are resolved (see HANDOFF).
   All work for now is reading and understanding, not modification.

## Can 080101DKOML2 be flashed in place of 080100HKOML2 (with standard tools)?

Short answer: no, and it hits not one check, but three independent ones.

### 1. The hardware-number sets are disjoint

From `Zusbauvorschrift` (`*.DAT`, format `ZB-NR,TYP-NR,HW-NR,IX,SW-NR,...`):

| | HW-NR |
|---|---|
| DKOML2 | 9213308A, 9242397A, 9283870A, 9347674A (4 pcs, 24 ZB numbers) |
| HKOML2 | 4256458A, 9119936B, 9130234A, 9147949A, 9168320A, 9242396A, 9260849A, 9280355A, 9283869A, 9316169A (10 pcs, 123 ZB numbers) |

Intersection by HW-NR is empty. By ZB-NR — empty. By `Hardwarehistorie` chains (`*.HWH`) — also empty
(H has 9213307A, D has 9213308A; adjacent numbers, but in different chains).

### 2. The "hardware → firmware" mapping is strictly 1:1

There is exactly one `.0pa` per HW-NR (DKOML2 4/4, HKOML2 9/10 — no file for 4256458A).
Both types share the exact same `.ipo` flash script `08FLASH 8.01`, differing by **one byte**
(the module-type string). Among the jobs is `PhysHwNrLesen`. The sequence is: WinKFP reads the
physical hardware number from the cluster → looks it up in Zusbauvorschrift → the number uniquely
determines the file. There simply is no "pick firmware" step to bypass.

That is also why an "update" does not work either: a `.0ba` is a delta between two SW versions
within the same line (`H01028K_0102FH.0ba` = 01028K → 0102FH, both DKOML2).

### 3. The images have different block structures

| | blocks |
|---|---|
| DKOML2 | Block 0 `000000-00EFEF` (61424 B) + Block 1 `F80000-FB9FEF` + Block 2 `FBC000-FFBFEF` |
| HKOML2 | Block 0 `F80000-FB9FEF` + Block 1 `FBC000-FFBFEF` (262064 B) |

DKOML2 has a **third block of ~60 KB at address 0x000000**, which does not exist in any HKOML2 image;
in return, DKOML2's upper block is smaller (232-247 KB vs. 262 KB). The block
contents are binary, with no text, and differ between DKOML2 versions (82% / 55% match),
so it is not a fixed stub. **Which device address 0x000000 maps to is
not established**; it does not fall within the 512 KB internal flash window (`F80000-FFFFFF`).

### Ident header at address 0xF80000

```
+0x00  12-byte SW-ID, repeated 3 times   (e.g. "01028K0F120S")
+0x26  HW-NR in BCD, repeated 3 times    (e.g. 09 21 33 08)
+0x3B  variant discriminator: DKOML2 = 0xE0, HKOML2 = 0xC0..0xC3
+0x42  0x08 on DKOML2 and early HKOML2, 0x09 on late HKOML2
```

### Is there an "M3 firmware" for HKOML2?

No. E89 SP-Daten has exactly four cluster types: KOMBL2, BKOML2, HKOML2, DKOML2 — these are
trim/equipment tiers of one platform, not models. You can see it in the consecutive triples of
hardware numbers: 9242395 (B) / 9242396 (H) / 9242397 (D) and 9283868 / 9283869 / 9283870.
There is no separate M type, and the 1:1 mapping means that for any specific cluster there is
exactly one firmware. The latest in the HKOML2 line is 9316169A, SW `0102JU0F1F0S`.

## Four cluster types: KOMBL2 / BKOML2 / HKOML2 / DKOML2

All measurements are from E89 SP-Daten 69.0 (the volume was later unmounted).

### Overall statistics

| type | .0pa | ZB numbers | Freikennung | size | range | discriminator 0xF8003B |
|---|---|---|---|---|---|---|
| KOMBL2 | 3 | 52 | HD | 359 KB | F90000-FF9FEF | no ident header |
| BKOML2 | 7 | 91 | RP | 487 KB | F80000-FFBFEF | 0x80 / 0x81 |
| HKOML2 | 9 | 123 | RQ | 487 KB | F80000-FFBFEF | 0xC0..0xC3 |
| DKOML2 | 4 | 24 | VF | 518-533 KB | +000000-00EFEF | 0xE0 |

### KOMBL2 — previous generation, not a variant

It differs by platform, not equipment level:
- hardware numbers from the old 69xxxxx series (6974729A, 6984991A, 6984992A), with predecessors
  693xxxx-696xxxx in `.HIS` — the earliest in the set;
- different memory map: F90000-FF9FEF instead of F80000-FFBFEF;
- **no ident header at 0xF80000** (no SW-ID, no BCD hardware number, no discriminator);
- short gear-symbol table, 37 bytes vs. 61: only ` 1234567` + `PRPN NND` + `SM` + `C`,
  **without `<>`** (manual-mode up/down indicator) and **without `123456789`** (9 gears).

So KOMBL2 knows at most 7 gears and cannot do manual mode; B/H/D know 9.

### B / H / D — three tiers of one platform, released in parallel

Hardware numbers come in consecutive triples with matching release dates in the header:

```
9242395 (B) / 9242396 (H) / 9242397 (D)
9283868 (B) / 9283869 (H) / 9283870 (D)
9316168 (B) / 9316169 (H) /    --
```

Discriminator 0xF8003B is a cumulative upper-bit mask: B=0x80 (1000____),
H=0xC0 (1100____), D=0xE0 (1110____). Lower bits vary within a family = revision.

All share the same coding — a single `KMBI_PL2.C05..C09` set. So the differences
are not codable; they are baked into firmware/hardware.

SW version lines: B and H ride the same release train with adjacent codes
(`0631I4`→`0632JT` on B, `0101I5`→`0102JU` on H), while D is separate (`01028K`→`0102FH`).
At the same time, the `0101/0102` prefix is shared between H and D, while B uses `0631/0632`.

### Box/frame around the gear letter — extending the previous finding

4 attribute bytes sit immediately **before** the symbol table (at `table-4`).
Verified across all 23 firmwares:

| type | attributes | code reference (ADDL A,#table-4) |
|---|---|---|
| DKOML2 | `01 02 01 01` — 4/4 | yes, 4/4 |
| BKOML2 | `01 02 00 00` — 4/7 (late) | yes, 4/7 |
| HKOML2 | `00 00 00 ff` — 9/9, inert | **no, 0/9** |
| KOMBL2 | none (old table format) | — |

Value != 0 → frame is drawn. Hence:
- **DKOML2 draws the frame in all four selector modes** (which is why it is always there, regardless
  of which transmission is actually installed);
- **BKOML2 draws it only in modes 0 and 1**, not in 2 and 3;
- **HKOML2 never draws it** — the table is inert, and the code that reads it simply does not exist.

Early BKOML2 units (9110275A with the old 37-byte table; 9122593A and 9141489A with zero
attributes) do not draw the frame — the feature appeared partway through that line.

### Main difference in DKOML2 — an extra ~60 KB of code

Block 0 at address `000000-00EFEF` (61424 B) is present in all 4 DKOML2 images and absent in all
others. Checked with the disassembler — **it is real F2MC-16LX code**:

| region (DKOML2 9283870A) | recursive-traversal coverage |
|---|---|
| Block 0 (000000) | **67.4 %** |
| control, known code FA0000 | 63.5 % |
| control, data region F80000 | 30.3 % |

Contents are version-specific (82 % and 55 % match between DKOML2 versions), without text,
and begin with a table of 16-bit pointers into the 0x55xx-0x56xx range — i.e.,
self-contained within its own bank. In return, DKOML2's upper block is
smaller (232-247 KB vs. 262 KB on HKOML2).

**What address 0x000000 maps to is not established.** It does not fall within the 512 KB
internal flash window (F80000-FFFFFF).

### What I did not get to finish

Signature comparison of all four families (how much closer D is to H than to B) —
the external volume with BKOML2/KOMBL2 unmounted. Only D and H remained locally.
Measurement units (km/h, mph, l/100, mpg, km/l, l/h) are identical across all four —
not a discriminator.

### Signature comparison of the four families (completed)

15 builds: KOMBL2 ×3, BKOML2 ×4, HKOML2 ×4, DKOML2 ×4. Each function is reduced to an
operand-free mnemonic signature (stable across relinking), and the sets are compared.

Within-family controls are all high, so the comparison is meaningful:
KOMBL2 0.692, BKOML2 0.753, HKOML2 0.851, DKOML2 0.799.

Mean Jaccard matrix:

```
           KOMBL2   BKOML2   HKOML2   DKOML2
KOMBL2      0.692    0.347    0.157    0.164
BKOML2      0.347    0.753    0.232    0.238
HKOML2      0.157    0.232    0.851    0.572
DKOML2      0.164    0.238    0.572    0.799
```

Discriminating signatures (in all builds of one, in none of the other):
- DKOML2 vs HKOML2: 190 / 172
- BKOML2 vs (HKOML2+DKOML2): 447 / 440
- KOMBL2 vs BKOML2: 269

**Conclusion, overturning the previous interpretation.** The cumulative mask 0x80/0xC0/0xE0 is real,
but there is NO linear "B < H < D" ladder in the code. There are two lines:

```
  KOMBL2 ──0.347── BKOML2          (low line)
  HKOML2 ──0.572── DKOML2          (high line)
       between lines: 0.157-0.238
```

- H and D are the closest pair in the whole set (0.572): one codebase, two branches.
  Confirmed by the shared SW-ID prefix `0101/0102`.
- B is nearly equidistant from H (0.232) and D (0.238) — i.e., it is not "between" them,
  but off to the side. Its own codebase with prefix `0631/0632`.
- B is closest to KOMBL2 (0.347) — the low line was ported from the old platform
  to the new memory map (B already uses the new one, F80000-FFBFEF, like H/D).

This resolves the anomaly from the previous step: B draws the frame while H does not, not because
the hierarchy is strange, but because B is a completely different codebase.

**Independent confirmation of block 0x000000 on DKOML2.** The code-block detector in
`f2mc_batch.py` (entropy > 6.3 + lag-16 autocorrelation < 0.15, without invoking the disassembler)
flagged block `000000-004000` in all 4 DKOML2 builds and in none of the other 11
builds. This is a second independent method after recursive traversal.

## What DKOML2 Block 0 is (address 0x000000-0x00EFEF, 61424 B)

### CORRECTION to the previous conclusion

Earlier in these notes it was recorded that Block 0 is "real F2MC-16LX code", and that this was
confirmed by two independent methods. **That is wrong, and the methods were not independent.**

Both relied on the same quantity — entropy:
- the "67.4 % recursive-traversal coverage" is inflated because long runs of
  padding byte `FE` (31 % of the block) decode into chains of formally valid instructions;
- the code-block detector in `f2mc_batch.py` is literally an entropy threshold (> 6.3),
  and the region 0x0000-0x4000 at 6.78 passes it.

The decisive test that was missing is byte-histogram correlation:

| | vs F2MC code |
|---|---|
| DKOML2 code FA0000 ↔ HKOML2 code FA0000 | **0.836-0.906** |
| DKOML2 code FA0000 ↔ DKOML2 code FD0000 | 0.702 |
| **Block0 ↔ any F2MC code** | **0.098-0.220** |
| Block0 (0x4000-0x8000) ↔ data region F81000 | 0.773 |

No byte-wise transform recovers F2MC: all 256 XOR keys, bit reversal, and nibble swap were
tested — best result 0.324 (XOR 01) vs. 0.906 for real F2MC code
from another family. So it is neither F2MC nor obfuscated F2MC.

### Actual layout of the block

```
0x0000-0x0004   header 0f 0a fe fe
0x0004-0x0040   table of 30 16-bit entries: default 0x5644 (28 times)
                + 11 specific entries (0x55B3, 0x55BD, 0x55C7, ... 0x561C, stride 10)
0x0000-0x6000   24 KB of unique content, entropy 6.19-6.87,
                ZERO matches with the main firmware
0x6000-0xA000   16 KB of data, entropy 2.49-4.55,
                45-96 % of chunks also present in the main DKOML2 firmware
0xA000-0xEFEF   FE padding (empty)
```

Trampolines: 9 occurrences of the pattern `b1 b7 81 4c 9a <2 bytes> 9b ec 55` at the exact addresses
from the header table. Fixed wrapper + variable 16-bit address; all variable
values (0x19F1, 0x19E7, 0x1923, 0x1904, 0x415A, 0x321D, 0x40F0, 0x3906, 0x0CE0)
lie inside the unique 24 KB. Classic "vector → trampoline → handler" linkage.

### What it is, based on the combined evidence

Signs of executable code: entropy 6.88 (F2MC code is 6.99, data regions are 4.8-5.2);
all 256 byte values used, max frequency ~5 % — the same shape as code;
vector table with a default handler and trampolines. No fixed instruction width
(entropy by position mod 2 and mod 4 is identical) — variable-length instruction set.
Share of repeated 8-byte motifs is 21.8 % vs. 45.8 % for F2MC code.

Conclusion: **this is firmware for a second processor on the DKOML2 board**, with an architecture
other than F2MC-16LX, plus ~16 KB of data shared with the main firmware. Which processor exactly is
**not established**; I do not rule out that it could be structured data of an
unknown format, although the vector table with trampolines argues against that.

The block is present in all 4 DKOML2 builds and absent in all 11 checked builds of
BKOML2 / HKOML2 / KOMBL2. Its content changes between DKOML2 versions (82 % and 55 % match).

---

## 2026-10-08: graphics engine recon — pixel depth and row stride (LCD resolution)

**Question:** are there real numeric screen-resolution constants in the firmware
(rather than the visual "coarse/fine raster" estimate from §2 of
`BMW_KOMBI_PL2_RESEARCH.md`)? Since the firmware itself knows where to position
elements, there should be a computable constant.

**Method:** disassembly of `9283870A.0pa` (DKOML2, HW 09) around already
known graphics entry points (`0xFDBE94`/`0xFDBED7` — gear-frame
lines, see above) — calls traced down to low-level primitives.

### Call chain (confirmed by disassembly)

```
0xFE616F  gear frame/widget renderer (caller;
          pushes literal coordinates 0x16..0x28 — coordinates INSIDE
          the widget, not the whole screen)
  -> 0xFDDCB2   fill-rect(x1,y1,x2,y2): clipping (x1>x2 / y1>y2 -> exit),
                absolute coords = (x,y) + window offset [0x1542]/[0x1544],
                computes w=x2-x1+1, h=y2-y1+1
    -> 0xFED9D3   low-level blitter:
         RW4 = CALLP[0xFEE3F9]             ; RW4 = 4   <- CONSTANT, see below
         RW1 = 8 / RW4                     ; = 2 (pixels per byte at 4 bpp)
         A = 0x50                          ; = 80 (decimal)
         RW0 = A * RW1                     ; = 160
         if (passed width RW2 > RW0): RW2 = RW0   ; CLIP TO MAXIMUM 160
```

### Confirmed facts

1. **`0xFEE3F9` is a two-instruction function returning the constant `4`**
   (`MOVN A,#4; RETP`), unconditionally, with no branches. Used as
   "bits per pixel" in the blitter. **Conclusion: the screen is not 1-bit monochrome,
   but at least 4 bits per pixel (16 brightness levels)** — this explains
   why digits on real cluster photos appear with "smooth" rounded
   strokes (see `~/Work/Develop/BMW/рендеры/*.jpg`,
   zoom crops from this session), rather than single-color jagged blocks:
   it is real hardware brightness anti-aliasing, not a camera or photo
   artifact.
2. **Immediately before calling the low-level fill
   (`0xFED9D3`), width is clipped to the constant `0x50` (80, decimal),
   multiplied by pixels-per-byte (2 at 4bpp) = 160.** That is the **upper
   bound of addressable row width** in 4 bits/pixel packing, i.e.,
   `80 bytes/row × 2 px/byte = 160 addressable 4-bit pixels
   per row`.

### What this does NOT prove yet

- **160 is the addressing capacity (hardware ceiling), not necessarily the
  visible screen width.** Segment LCD controller chips typically have an
  address space wider than the segments actually routed to the glass
  (headroom for module variants on the same chip). It is possible that fewer
  than 160 columns are physically visible.
- **Height (row count) was not found by this method.** Unlike width,
  no analogous constant clip for height was found in `0xFED9D3`
  within the analyzed section — either it is elsewhere, or height is not
  hardware-limited the same way (per-character/row addressing without
  byte packing like width).
- The attempt to find the **outermost** "set window = full screen" call
  (which should live in display initialization / reset vector code and
  contain literal screen width/height as constants) is incomplete:
  the default clip-stack initialization function (`0xFDDA20`) was found,
  but it sets an **unbounded** range `[0x2934]=0x00000000`,
  `[0x2938]=0xFFFFFFFF` (i.e., "no limit", not the screen size) —
  so the real screen size is set LATER, by a separate call
  that has not yet been located. That is the logical follow-up if
  we keep digging: look for LCD controller initialization code
  (likely near the reset vector / early hardware init, not yet
  traced from the start).

### Practical takeaway for the emulator

`tools/ui_simulator/index.html` was NOT updated to a hard-coded "160" —
that would just replace one unconfirmed guess with another
(160 is the upper addressing bound, not the proven visible width). The emulator
UI keeps the explicit "no ROM-confirmed resolution" label, while
adding the **disassembler-confirmed** fact of 4 bits per pixel
(16 brightness levels) — which can already be used for future renderer
improvements (halftones on character edges) if we need to match the
appearance of the real screen more closely.

**Next step, if continuing:** find the LCD controller initialization code
(after reset, before the first draw) — that is where literal
screen width/height constants are usually passed to the display controller's
"set active area" call.

## 2026-10-08 (continued): attempt to reach the reset vector — three new facts, resolution still not found

Continued from the same file (`local-firmware/9283870A.0pa`, DKOML2), looking
literally for hardware initialization code starting from the reset vector. Honest
summary: **the exact screen resolution is still not found**, but along the way
three new facts surfaced that were not in the previous entry.

### Fact 1 (confirmed): the MCU's actual interrupt vector table is 0xFFBF00-0xFFBFFF, not 0xFFFF00-0xFFFFFF

The full linear dump `/tmp/flat.bin` (0xF80000-0xFFFFFF) shows that **the last
non-empty (non-0xFF) byte of the firmware is 0xFFBFEF**; everything from there
to 0xFFFFFF is pure erased flash. This matches the already documented table row
at the top of this file ("BKOML2/HKOML2: F80000-FFBFEF") — but here the same
thing is empirically confirmed for DKOML2 9283870A as well (disassembler, not
assumption).

When bytes 0xFFBF00-0xFFBFFF (256 bytes, exactly 64 entries of 4 bytes each) are
parsed as 24-bit LE addresses (3 address bytes + 1 reserved `0x00`), they form
a meaningful picture: ~54 entries are the same "stub address" `0xFBFFE7` (and
once `0xFBFFE1`), while ~10 entries are real handlers in the narrow range
`0xFEF00C`-`0xFEF0C0`. Disassembling at those "real" addresses confirms this is
genuine interrupt code, not garbage — each starts with the same wrapper template:

```
MOV RP, <bank>
LINK 0x00
INC [0x242C]      ; interrupt nesting counter (reentrancy)
CALLP [real_handler]
DEC [0x242C]
UNLINK
RETI
```

This is a **new fact, not previously documented** (the previous entry in this
file only discussed the `0xF83912` table for EEPROM descriptors and did not
mention the reset vector at all). However, the last entry of the table
(0xFFBFFC, "vector #0" by F2MC-16LX convention) points to `0xFEF00C` — and that
address disassembles as **an interrupt handler ending in `RETI`**, not as reset
code (which does not return). That means this is NOT the reset vector, just a
regular peripheral interrupt — the true reset vector is not defined in this file
(the region where it must physically reside in the full 16 MB F2MC address
space, 0xFFFFFC, is completely erased/unprogrammed in this `.0pa`). Conclusion:
**either the MCU's real reset vector resides in a region separate from the
calibration file (mask bootloader / another bank), or the firmware switches the
vector table base (the `INTB` register on F2MC-16LX) at runtime**, and "the very
beginning" cannot be reached by standard disassembly from this file. Tracing from
the true reset vector had to stop here — a technical dead end with the files
currently available.

### Fact 2 (new observation, NOT confirmed as resolution): third field in the same "window struct" as the already known dimensionless clip rect

Upon re-examination, the already known function `0xFDDA20` (default clip-rect
initialization, described above) turned out to be slightly longer than
previously documented — immediately BEFORE writing `[0x2934]=0` /
`[0x2938]=0xFFFFFFFF`, it writes:

```
0xFDDA48: MOVW A, 0x9C54
0xFDDA4B: MOVW [0x293C], A     ; RAM[0x293C] = 0x9C54 (16-bit)
```

`0x293C` immediately follows the already known `0x2934`/`0x2938` in memory
(looks like a third field of the same "default window/clip" struct). **This is
NOT claimed to be the screen resolution** — bytes `0x9C`/`0x54` (156/84 decimal)
do not convincingly match any already known number (neither the confirmed
addressing ceiling of 160 nor the screen dimensions in the emulator). This is
simply an honestly recorded new fact: there is a third written field adjacent to
the two already known ones; its purpose is undetermined.

### Fact 3 (new observation, incomplete): looks like an indexed widget descriptor table, but its source data is not in this file

In the same function as `0xFDDA20`/`0xFDDFA7` (entry address `0xFDDFAE`, second
code block at the same file offset), code was found that reads the window origin
`[0x1542]`/`[0x1544]` (the exact same fields from the already known
`0xFE616F`→`0xFDDCB2` chain), adds them to the coordinates of the passed-in
rectangle, then loads the **fixed address `0x48B2`** and computes `MULUW`
(unsigned multiply) — by code pattern it resembles "offset = index × entry_size"
for indexing into a widget descriptor table (structs of the form "x,y,w,h,flags"
for each UI element, possibly including the entire screen itself as a
"backdrop widget").

Problem: `0x48B2` is a RAM address (`0x0000-0xFFFF` on F2MC-16LX is internal
RAM/registers, not flash), meaning the table itself **does not reside statically
in this `.0pa` file** — it is assembled in RAM at runtime (apparently by copying
from flash elsewhere during initialization). To learn its contents, we need to
find the ROM→`0x48B2` copy code and disassemble the source — we did not have time
to do that within this session.

### Screen resolution summary

Still **not found**. The new facts (1-3 above) expand our map of the graphics
engine, but none gives literal screen width/height with evidentiary certainty.
The most promising unfinished lead is Fact 3 (the descriptor table at base
`0x48B2`): if we find the code that populates it from flash at startup, the ROM
source of that copy will likely contain the literal dimensions of every widget,
including (probably) the bounds of the screen itself. Reset-vector tracing
(Fact 1) hit an erased region for this same file — for that, we may need to
look at a different `.0pa` (for example `H01028K_0102FH.0ba`, a separate
bootloader file in `local-firmware/`, not examined in this session).

## 2026-10-08 (further continued): `0x48B2` is a dead end (rechecked), real candidate found — pointer table `0x2A3A`, also hit a RAM wall

Followed up on the lead from Fact 3 (the table at base `0x48B2`). Unexpected
result: **`0x48B2` turned out to be a false lead**, not a table — that was a
mistaken assumption in the previous entry, now corrected. The real candidate was
found nearby — a pointer table at address `0x2A3A`.

### Fact 4 (confirmed): `0x48B2` is not a table, just a one-off unrelated variable

The line `MOVW RW0,0x48B2` in `0xFDDFAE` turned out to be **the only reference
to this address in the entire firmware** (verified by a raw byte search across
the entire 0xF80000-0xFFFFFF dump — one match). It is not used in a loop and not
multiplied by an index — it is simply loaded and immediately copied into a local
variable on the stack. Not a memcpy, not a table. Earlier in this same function
we found `MULUW` (a multiplication resembling `width×height`) — but as a closer
re-examination revealed, it operates on fields of a completely different pointer
(the function parameter `@RW3+0x06`, passed by the CALLER), not on `0x48B2`. I
(the agent) mistakenly linked two facts from the same disassembly window in the
previous entry — correcting it explicitly here so we don't carry the error
forward.

An interesting detail: `0x48B2` turned out to be exactly 1 byte past the end of
the already known `Check-Control` EEPROM coding block (`RAM 0x4871`, length 64
= range `0x4871..0x48B1`, see §11 of `BMW_KOMBI_PL2_RESEARCH.md`) — i.e., it is
simply the compiler's next variable in memory, an address coincidence, not a
relationship.

### Fact 5 (structurally confirmed, values still not in ROM): widget descriptor pointer table, RAM base `0x2A3A`

Found the real candidate nearby. The rectangle-combiner function (`0xFDDFAE`,
already known) turned out to be **the most heavily used graphics primitive in
the firmware — 192 call sites** across all screen-rendering code (identified by
a raw search for the 24-bit address `0xFDDFAE` in `CALLP` operands).

The third argument of this call (pointer to a widget descriptor) is constructed
in two ways at different call sites:

1. **Via index** (example, `0xFCFFBB`):
   ```
   MOVW A, [0x15B2]      ; current screen/widget-group index (RAM variable)
   LSLW A                ; ×2 (slot size -- 16-bit pointer)
   ADDW A, 0x2A3A         ; + pointer table base
   MOVW A, @A             ; dereference -- get the descriptor pointer itself
   PUSHW A
   CALLP [0xFDDFAE]
   ```
   The same pattern appears with neighboring bases: `0x2A3C` (`0xFE1398`),
   `0x2A74` (`0xFE242D`) -- i.e., `0x2A3A`, `0x2A3C`, `0x2A74`, etc. look like
   **different slots of one large pointer table** (possibly one slot per screen
   type / BC mode).

2. **Directly, with a fixed slot** (example, `0xFE62EE`, the same function
   `0xFE616F` that draws the D/M/S gear indicator box):
   ```
   MOVW RW0, 0x2A3A
   ...
   MOVW A, @RW0+d8(0x0E)  ; table slot #7 (offset 0x0E = 7*2 bytes)
   PUSHW A
   CALLP [0xFDDFAE]
   ```
   Here the index `0x15B2` is not used -- for the gear-indicator renderer the
   slot is hardcoded (sensible: it is not user-selectable, unlike the upper
   display where `0x15B2` selects one of several BC modes).

Inside `0xFDDFAE`, the retrieved value (from the table slot) is used
specifically as a **pointer** (`MOV A, @DTB:RW0` -- reading a byte through a far
pointer) to a struct with at least these fields: byte 0 and byte+1 (copied into
a local buffer, apparently x/y or w/h), and byte+3 bit 0x80 (a flag).
Separately (in another branch of the same function, not in the `0x48B2` code),
there is a `MULUW` on fields `+0x01` and `+0x02` of this struct -- from its
place in the code it looks like `width × height`, but those are already fields
of the descriptor that the table slot POINTS to, not fields of the slot itself.

### Why we hit a wall again

`0x2A3A` is unambiguously RAM (not ROM with a non-standard DTB bank): for this
exact same address class (`[0x2934]`, `[0x293C]`, `[0x1540]`, etc.), runtime
WRITES are already proven (function `0xFDDA20`), and ROM flash cannot be written
with an ordinary `MOVW [addr],A` instruction -- so this entire address class is
read with DTB=0 (the RAM bank), including `0x2A3A`.

Searched for a **direct write** to `0x2A3A`/`0x2A3C`/`0x2A74` (word (`0x5B`) and
byte (`0x53`) direct-store opcodes, plus loading into a register via immediate
value, opcodes `0xA8`-`0xAF`) -- across the entire 0xF80000-0xFFFFFF dump, **not
a single write was found**. `0x2A3A` appears only 3 times as a READ (in the
gear-indicator renderer code), and `0x2A3C`/`0x2A74` do not appear directly at
all (only via index arithmetic). Also checked the already known EEPROM coding
descriptor table (`0xF83912`, 36 entries of 12 bytes -- format decoded for the
first time in this session: bytes 0-1 = source ID in EEPROM, 2-3 = length (LE),
4-5 = destination RAM address (LE), 6-7 = unknown, 8-11 = bank/flags; verified
against all 5 already known blocks -- exact match): the range `0x2A3A-0x2A80`
**is not covered by any of the 36 blocks**, meaning the widget pointer table
**is not copied from the vehicle's EEPROM coding** (good news -- the screen
resolution does not depend on a specific car's coding, so that could not
explain variability, though it also didn't help find the constant).

Conclusion: the `0x2A3A` table is almost certainly populated by **a single bulk
copy from flash to RAM at program startup** (the typical C-runtime "copy the
`.data` section"), rather than by per-address instructions -- which is why its
source cannot be found by raw searching for individual addresses. To find the
ROM source of that copy, we need the actual initialization code (`crt0` /
equivalent), which begins at the reset vector -- and, as in the previous
attempt, that is not available in the files we have.

### Fact 6 (checked, also a dead end): the second, separate file `H01028K_0102FH.0ba` does not contain the reset vector

In `local-firmware/` there is another, separate and noticeably smaller (~72 KB
vs. 512 KB) "bootloader" candidate file: `H01028K_0102FH.0ba` (same project
reference `01028K0F130S` mentioned in the headers of the other files). Parsed
it as Intel-HEX accounting for `:02000004` (extended linear address) records --
inside there are only two data ranges:
* `0xF80000-0xF86A50` -- a stripped-down (27 KB) version of the program;
* `0xFFBF50-0xFFBFF0` -- **the exact same** interrupt vector table already
  analyzed above (byte-for-byte the same address range).

This is NOT a separate bootloader with a true reset vector -- just another
(smaller/earlier?) variant of the same firmware with the same vector table
format. The true `0xFFFFxx` reset-vector region is absent in this file as well.
The second source confirms the same dead end rather than opening a new path.

### Practical conclusion and next steps

By static disassembly from the available `.0pa`/`.0ba` files, the screen
resolution appears **fundamentally unreachable** -- the actual initialization
(`crt0` + loading `.data` from flash into RAM) lies outside the dumps present
in the project. Two realistic paths forward:

1. **Live RAM read via Boot ROM over UART** (since the project is already
   wiring up UART to read flash via `tools/fujitsu_uart_flasher/`, see
   `docs/hardware/FUJITSU_MB90F395_UART_PINOUT.md`) -- if the MB90F395HA Boot
   ROM monitor supports a RAM-read command (not just flash), after powering on
   the cluster we can literally read the live bytes at `0x2A3A` (and follow the
   pointer chain further) to get the true, NON-estimated width/height. That is
   not a disassembly guess but a direct measurement -- the most reliable path if
   available on hardware.
2. Find/obtain another file with genuinely different contents in the `0xFFFFxx`
   region (for example, a full flash image read with a programmer in its
   entirety, rather than a calibration `.0pa`/`.0ba` export from
   WinKFP/SP-Daten) -- in both files currently available this region is
   identically empty, so without a new source there is nothing left to dig into.
