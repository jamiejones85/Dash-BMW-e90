# Dumping MB90F395HA Flash via UART (Fujitsu Boot ROM)

> [!WARNING]
> **`fujitsu_flasher.py` in this folder is unverified and is not suitable for use.**
> Its command opcodes (`0x05`, `0x10`, `0x40` …) were not taken from any
> Fujitsu document and have never received a response from the chip (tested
> 2026-10-24). The script runs only with the `--unverified-protocol` flag.
> Use **isp-mb9x** to dump the flash — see below.

## What to Use for Reading

**isp-mb9x 3.00** (Windows, command line) — works on top of the files from
the official "FUJITSU FLASH MCU Programmer for F2MC-16LX": it requires
`CHIPDEF.ini` from the installed Fujitsu utility (the path is set in
`isp-mb9x.cfg`; in the Fujitsu utility it is located in `C:\Program Files (x86)\…`).

**Read-only** command (the `/R` switch means read; without it the tool erases
and writes the chip, so `/R` is mandatory):

```
.\isp-mb9x.exe /LCOM4 /t /a /o4 /MB90F395H /b kombi_dump.bin /R /sf80000
```

| Switch | Meaning |
|---|---|
| `/LCOM4` | Adapter COM port (substitute your own port number) |
| `/t` | Do not toggle RTS/DTR — reset is performed manually |
| `/a` | Automatic baud rate detection |
| `/o4` | 4 MHz crystal frequency (check the crystal marking on your board) |
| `/MB90F395H` | Microcontroller type |
| `/b kombi_dump.bin` | Output file for saving the dump (required even for reading) |
| `/R` | **Read-only** |
| `/sf80000` | Flash start address |

The switches come from an actual run by the project owner, except `/o4`: that
run used `/o5`, but the crystal on the board turned out to be 4 MHz. Sync with
the chip has not been achieved yet.

## Wiring

Up-to-date diagrams for both variants are on
[rzhavoezubilo.github.io/Dash-BMW-e90/uart/](https://rzhavoezubilo.github.io/Dash-BMW-e90/uart/)
and in [FUJITSU_MB90F395_UART_PINOUT.md](../../docs/hardware/FUJITSU_MB90F395_UART_PINOUT.md) §3.
Start with **variant A** — a third-party contributor successfully dumped the
flash using it:

```
Adapter TXD -> SIN0, pin 7
Adapter RXD <- SOT0, pin 5
Adapter GND -> VSS,  pin 16
MD2 (87), MD1 (88) -> +5 V (pulled up on board; verify with a multimeter)
MD0 (89)            -> GND
P00 (93), P01 (94)  -> GND via ~10 kOhm
Adapter in 5 V mode; do not connect its VCC
```

Power the board separately with +12 V on connector X11175 (pin 9 = +12 V, pin 18 = GND).

## Procedure

1. Solder according to variant A, then verify with a multimeter that MD2/MD1 are
   at +5 V and that there are no solder bridges between adjacent pins.
2. Apply power, run the command above, then briefly short
   RST (pin 90) to GND.
3. **Read twice** into different files and compare — the dump is valid only
   if both files match byte for byte.
   In PowerShell (it should respond "no differences encountered"):
   ```
   fc.exe /b kombi_dump_1.bin kombi_dump_2.bin
   ```
4. Save the dump into `local-firmware/` (gitignored, not committed to the
   repository) — this is your backup and source file for patching.
5. If sync fails, try variant B in full rather than swapping wires one by one.
