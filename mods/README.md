# Custom Firmware Modules for BMW E90 (DKOML2)

This directory contains assembly modules that modify instrument cluster functionality.

> [!CAUTION]
> **Unverified drafts (2026-10-24 audit).** `mod_shiftlight.asm` and
> `mod_telemetry.asm` are idea drafts that are **not confirmed by disassembly and
> are partially disproven**: the semantics of `0xFF2843` are unverified; the RPM
> thresholds in the sections below are **made up** (no such constants exist in
> the image, and the values in this README even disagree with those in
> `mod_shiftlight.asm`); the telemetry hook `0xFDC1CD` lands in the middle of an
> instruction; `RAM_COOLANT_TEMP = 0x1016` is wrong (the verified coolant temp
> source is `RAM[0x413A]`). These modules were **removed from
> `tools/patcher/kombi_patcher.py`** (commit `7f9914b`) and must not be flashed.
> Item-by-item verdicts are in `docs/research/AUDIT_2026-10.md`.
> The RPM numbers and addresses below are left as-is **only as a design draft**,
> not as fact. The `mod_drive_gears.asm` module (8th gear) is the only one with
> verified bytes, and only for the `9283870A` image.

---

## 1. Module `mod_shiftlight.asm` (Shift-Light on ACC Lamps)

### Memory Placement
* **Base address:** `0xFB9FF0` (start of free pocket H2 in bank `0xFB`, window size — 8,208 bytes).
* **Call stack:** uses stock cluster subroutines:
  * `CALLP [0xFD47ED]` — toggle the ACC car silhouette (`ID = 0x24`).
  * `CALLP [0xFF2843]` — direct control of the ACC distance bar scale `(level 0..4, max 4)`.

### Operation Logic
1. The module is called from the regular display timer loop (period 20–50 ms).
2. Checks the first character of the gearbox mode in `RAM [0x0B2A]`: if the mode is not `M` (ASCII `0x4D`), the bars are not lit.
3. When mode `M` is active, compares the current RPM:
   * `< 5000 RPM`: bars off.
   * `5000 – 5499 RPM`: 1 bar.
   * `5500 – 5999 RPM`: 2 bars.
   * `6000 – 6199 RPM`: 3 bars + ACC car silhouette.
   * `≥ 6200 RPM`: strobe (inverts byte `RAM [0x0EB4]` on each call, flashing all 4 bars).

---

## 2. Module `mod_drive_gears.asm` (D1..D8 Display)

Patch to the stock procedure `0xFB98D0` / `0xFB9950`:
1. **Removing the 7-gear limit:**
   * Address `0xFB9958`: replace opcode `D7` (`MOVN A, #7`) with `D8` (`MOVN A, #8`).
2. **8th gear glyph in the character generator:**
   * Address `0xF83DEE`: replace byte `0x20` (space) with `0x38` (ASCII `'8'`).
3. **Displaying the gear number in D mode:**
   * In procedure `0xFB98D0`, the second byte `RAM [0x0B2B]` is not overwritten with a space, and is instead filled with the current gear from CAN frame `0x1D2`.
