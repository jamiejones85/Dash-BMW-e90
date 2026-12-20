# BMW Kombi Firmware Patcher (`kombi_patcher.py`)

Builds a patched firmware image for the BMW E90 instrument cluster (Fujitsu MB90F395HA, F2MC-16LX).

---

## 1. Purpose

[`kombi_patcher.py`](kombi_patcher.py) takes a factory SP-Daten image (`.0pa`) or a
chip dump (`.bin`, 512 KB starting at `0xF80000`), applies **only patches verified
by disassembly**, and writes a 512 KB binary image.

Before writing, every patch checks the original bytes at every address it modifies or
depends on. If even a single byte does not match (different image, already patched
image), nothing is written, no output file is created, and the exit code is 1.

---

## 2. Patches

1. **Coolant temperature on the BC display (mode 0)** — `9213308A` (DKOML2) only.
   * `0xFE996C`: `57 10 16 F1` → `63 F0 9F FB` (`JMPP 0xFB9FF0`) — entry of the default
     mode 0 handler in dispatcher `0xFE979E`.
   * `0xFB9FF0`: 35-byte handler in erased area (`0xFF`): `[0x413A] − 48` → °C × 10,
     "no data" → `0xFFFE`, exits via `JMPP 0xFE99A5`.
   * Bytes and rationale — [`docs/research/HANDOFF.md`](../../docs/research/HANDOFF.md),
     section "Final handler bytes"; execution check — `tools/re/f2mc_mini_emu.py`;
     test — `tests/patcher/test_kombi_patcher.py`.
   * Not yet tested on hardware.

Early draft modules (8-speed gear display, shift-light on ACC, telemetry, needle sweep) were
removed on 2026-10-24: shift-light and telemetry do not contain valid F2MC-16LX code, needle
sweep changes nothing on `9283870A` and corrupts the middle of an instruction on other images,
and for 8-speed gear display only the mechanics on `9283870A` are confirmed while the meaning
of the value is not. Analysis — HANDOFF.md, section "2026-10-24: kombi_patcher.py audit".

---

## 3. Usage

```bash
python3 tools/patcher/kombi_patcher.py -i local-firmware/9213308A.0pa -o kombi_custom_firmware.bin
```

The output file is exactly 524,288 bytes (512 KB), ready for the UART flasher
(`tools/fujitsu_uart_flasher/`).
