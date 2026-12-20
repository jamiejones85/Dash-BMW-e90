# BMW E90 PT-CAN Display

Auxiliary instrument cluster based on Arduino Nano. Passively listens to the
engine PT-CAN bus and displays coolant temperature, engine oil temperature,
**ATF (transmission oil) temperature**, and system voltage on an OLED screen.
Flashes an LED and beeps if the engine or transmission overheats.

## Target Vehicle

**BMW E90 318i, 2011 (LCI), N46B20 petrol, ZF 6HP19 automatic transmission.**

What this implies:

- **N46 petrol → engine oil temperature is available.** The empty `0xFF` byte
  in `0x1D0` is a quirk of N47 diesels and does not apply here.
- **ZF 6HP19 matches the reference bench** used to capture logs in
  DBC-mega-merge; the reference logs were taken from an E90 LCI — the same
  generation.
- **2011 model year → pins 6/14 on the OBD connector carry D-CAN**, not
  PT-CAN. The transition happened around 03/2007. PT-CAN is tapped outside the
  OBD port (see below).

## Quick Start

```bash
export PATH="$PATH:$HOME/.platformio/penv/bin"   # add to ~/.zshrc
```

| Task | Command |
|---|---|
| Unit tests on Mac (no hardware) | `pio test -e native` |
| Build production firmware | `pio run` |
| Flash firmware | `pio run -t upload` |
| Bus reconnaissance | `pio run -e sniffer -t upload` |
| Serial monitor | `pio device monitor` |
| Display simulator (image) | `./sim/build.sh` |

## E90 Buses and What Lives on Each

Three buses, indistinguishable by eye:

| Bus | Speed | What it provides |
|---|---|---|
| **PT-CAN** | 500 kbit/s | engine, EGS, **ATF temperature** |
| K-CAN | 100 kbit/s | body, cluster, fuel level per tank, steering wheel buttons |
| D-CAN | 500 kbit/s | diagnostics, silent until queried |

This device is built for **PT-CAN**: transmission oil temperature is broadcast
only there (`0x0B5`, signal `TEMP_GRB`). Wiring is just two wires to CAN H and
CAN L at any convenient spot: JBE module, CAS, or the connector near the
transmission.

| Parameter | Where | Status |
|---|---|---|
| Coolant temperature | `0x1D0` B0 | working |
| Engine oil temperature | `0x1D0` B1 | working (petrol) |
| **ATF temperature** | `0x0B5` B7 | **working** |
| System voltage | `0x3B4` | working |
| Intake air temperature | not found on PT-CAN | **reconnaissance** |
| Fuel level | `0x349` — this is K-CAN | **reconnaissance** |

Fuel level per tank in liters exists only on K-CAN, and intake air temperature
is not in our DBC at all. Slots in the layout for both parameters are ready and
filled with dashes.

### How to Get What Is Missing

In addition to broadcasts, PT-CAN has an **addressed UDS channel** directly to
modules:

| Module | Request | Response |
|---|---|---|
| DME (engine) | `0x600` | `0x608` |
| EGS (ZF 6HP19) | `0x604` | `0x60C` |
| DSC (ABS) | `0x612` | `0x61A` |

You send UDS service `0x22` with a data identifier there. According to the DBC,
`0x60C` holds transmission adaptations and ATF temperature calibrations. The
identifiers are not publicly documented — they have to be probed with a scanner
on a live car.

## Reconnaissance Before Installation

Step-by-step guide for working on the car — from bench checks to tapping into
PT-CAN: **[docs/field-test.md](docs/field-test.md)**.

```bash
pio run -e sniffer -t upload && pio device monitor
```

The scanner listens silently twice for 10 seconds — at 100 and at 500 kbit/s —
because any bus looks dead at the wrong baud rate. Then it prints a dictionary
of IDs and checks it against markers with known bus membership:

```
0x1D0   412   8B FF 6A C8 ...   <- [B] EngineData coolant/oil
0x0B5   205   00 00 .. .. 78    <- [P] EGS torque + ATF temp
markers: PT-CAN-only 1, K-CAN-only 0
=> PT-CAN. lib/PtCan decoders apply. ATF temp available.
```

`[P]` — PT-CAN only, `[K]` — K-CAN only, `[B]` — present on both (DME
broadcasts, the gateway relays). Next is a sweep of standard PIDs `0x00..0xA0`.

## Structure

```
include/pins.h          pinout, the single place with pin numbers
lib/PtCan/              PT-CAN decoder — used by the firmware
lib/Screen/             screen layout on u8g2 C API, shared with the simulator
lib/Alerts/             warning thresholds
lib/BtnLearn/           steering wheel button discovery in the frame stream
lib/KCan/               K-CAN decoder — fallback if we move to the body bus
lib/Obd/                OBD-II client — fallback if we return to the OBD port
lib/Buttons/            debounce — reserve for buttons
src/main.cpp            hardware glue: reception, rendering, indication
src/sniffer.cpp         bus reconnaissance and PID sweep
docs/field-test.md      in-car reconnaissance guide
docs/enclosure.md       3D-printable enclosure sketch
docs/wiring.md          wiring and assembly order
docs/components.md      component reference and handling notes
docs/cluster-menu.md    hidden cluster menu: what it shows natively
docs/rad2-coding.md     RAD2 head unit: why it won't code, indices
docs/references.md      external sources and what each contributed
docs/diag-jobs.md       module requests extracted from SP-Daten
tools/sgbd_extract.py   telegram extractor from SGBD
cad/enclosure.scad      parametric enclosure model (OpenSCAD)
cad/enclosure.stl       ready-to-print 3D model
sim/                    display simulator for macOS
test/                   native tests (70 total: btnlearn 11, diag 10, kcan 14, obd 17, ptcan 11, ui 7)
```

Everything worth testing lives in `lib/` and has no Arduino dependency, so
`pio test -e native` runs right on the host in a couple of seconds. `src/` is a
thin layer over hardware (Arduino Core), isolated from tests.

`lib/KCan`, `lib/Obd`, and `lib/Buttons` are not linked into the current
firmware and occupy no flash, but they are covered by tests and ready to wire
in.

### Where Signal Definitions Come From

From the **DBC-mega-merge** repository (`bmw_e9x_e8x1_merged.dbc`). This is a
merged DBC for E8x/E9x assembled from opendbc, loopybunny.co.uk, and forum
sources, supplemented by captures from a live car and a HIL bench.

DME frames are verified against **real bytes** (recorded as reference constants
in the `test/test_ptcan.cpp` and `test/test_kcan.cpp` fixtures) — these are the
most frequent values from actual CAN logs:

| Frame | Captured bytes | Decoder result |
|---|---|---|
| `0x1D0` | `8B FF 6A C8 ...` | coolant 91 °C, oil absent (`0xFF`, N47) |
| `0x3B4` | `CB F3 00 FC ...` | 14.57 V |

The EGS `0x0B5` frame does not appear on K-CAN, so we do not have live-car
bytes for it: its decoder is verified **against the DBC only** — bit width,
offset, and formula. This is the only part not empirically verified.

Useful neighboring projects at [github.com/topics/e90](https://github.com/topics/e90):

| Repository | Why it's useful |
|---|---|
| `veikkos/e90-can-cluster` | cluster connector pinout, termination resistor warning |
| `Maseg535/E90-and-e8x-DBC-mega-merge-project` | the exact DBC we use |
| `ilicmiljan/open-can-controller` | controlling the E9x cluster over K-CAN via KWP2000 |

## Pinout

| Pin | Function | Note |
|---|---|---|
| D2 | MCP2515 INT | must be D2 or D3 (INT0/INT1) |
| D6 | WS2812B DIN | single LED |
| D9 | KY-006 buzzer | passive, driven via `tone()` |
| D10 | MCP2515 CS | |
| D11/D12/D13 | SPI MOSI/MISO/SCK | hardware SPI, cannot be reassigned |
| A4 / A5 | I2C SDA / SCL | OLED, address 0x3C |
| D3, D4, D5, D7 | reserve for TTP-223 | unused |

Power: one Mini360 stepping 12 V vehicle power down to 5 V. The second module,
four buttons, four of the five LEDs, and BME280 are spares for the future and
not used in the build.

Full wiring, power chain, and first power-on sequence —
**[docs/wiring.md](docs/wiring.md)**.

Layout inside the 3D-printable enclosure — **[docs/enclosure.md](docs/enclosure.md)**:
floor plan, cross-section, lid, and print settings.

## Display Simulator

```bash
./sim/build.sh          # -> sim/out/screens.png
```

Renders all screen states into an image, with no hardware and no car. This is
not a mockup: the simulator runs **the exact same `lib/Screen`** as the
firmware, on top of the u8g2 C core compiled for macOS. By construction, it
cannot drift from the real output.

On AVR, u8g2 draws page-by-page into a 128-byte buffer; on the host, it draws
into a full 128×64 buffer that the simulator inspects directly. No display or
bus is needed; output callbacks are stubbed out. Then the buffer is colorized
according to the physical split of the matrix: rows 0–15 in yellow, 16–63 in
blue.

That is why `lib/Screen` is written against the **u8g2 C API** rather than the
Arduino wrapper `U8g2lib.h`: the C core is portable, while the wrapper drags in
`Print` and all of Arduino. A side benefit is manual number formatting, without
`sprintf`, which costs about 1.5 KB on AVR.

Scenarios are listed in `build_scenarios()` in `sim/sim_main.cpp`. The first
build compiles the u8g2 C core and caches object files in `sim/out/`; subsequent
builds are instant.

## Pitfalls

Collected during development. Most items would have cost an evening of
debugging.

### Without MCP2515 Hardware Filters, Frames Are Dropped Silently

PT-CAN at 500 kbit/s produces roughly 1500–2000 frames per second. The MCP2515
has two receive buffers, and the Nano drains them over SPI — without filters,
overflow is guaranteed, and **with zero signs in the logs**.

The firmware configures masks of `0x7FF` (exact match of all 11 bits) and all
six filters. Currently three IDs are needed; the remaining filters duplicate the
last one because an empty filter would let everything through. The three free
slots are spare for whatever reconnaissance finds. The list is in `kWanted` in
`src/main.cpp`.

### FastLED.show() Must Not Be Called on Every loop() Pass

On AVR, `show()` disables interrupts for the entire duration of shifting data
to the strip. If called unconditionally on every pass, the CPU spends almost
all its time with interrupts disabled. The consequences are subtle and nasty:
**`millis()` starts lagging** — and all data-staleness logic depends on it —
`tone()` breaks because it needs a timer ISR, and I2C reception suffers.

The right approach is to call it only when the LED state changes. Blinking with
a 400 ms period gives a couple of calls per second instead of thousands.
Implemented in `update_alerts()` in `src/main.cpp` by comparing against the
previous state.

### Watchdog Timer and Bootloader

`wdt_enable(WDTO_2S)` at the end of `setup()`, `wdt_reset()` at the start of
`loop()`. The device lives in a car unattended; nobody will reboot a hung unit
there.

This works safely **only because the board has the new bootloader** (Optiboot,
`board = nanoatmega328new`): it clears the `WDRF` flag and disables the timer
on startup. With the old bootloader, a watchdog trigger sent the board into an
infinite reboot loop, recoverable only by reflashing via an ISP programmer.

In `sniffer`, the watchdog is intentionally disabled: its enumeration phases
run for 10 seconds inside a single blocking loop, so the timer would have to be
reset from inside. The tool is run attended, so there is no point.

### Remove the 120 Ohm Terminator on the MCP2515 Module

Cheap boards ship with a 120 Ohm resistor soldered between CAN H and CAN L. It
is needed when building a bus from scratch and **harmful when connecting to an
existing one**: a healthy bus already has its own two terminators, totaling
60 Ohm. A third drops the resistance to 40 Ohm, and communication starts
flaking out.

The symptom is sneaky: it works intermittently or drops out when warmed up.
Check with a multimeter across CAN H and CAN L on an unpowered module — if you
see ~120 Ohm, desolder the resistor (some boards have a jumper instead).

Source: README of
[veikkos/e90-can-cluster](https://github.com/veikkos/e90-can-cluster) —
"There should NOT be 120 Ohm termination in the CAN bus adapter".

### mcp_can Wants `unsigned long`, Not `uint32_t`

`readMsgBuf()` is declared as `readMsgBuf(INT32U *id, ...)`, where `INT32U` is
`unsigned long`. On AVR, `uint32_t` and `unsigned long` are the same type, so
`uint32_t id` compiles without complaint, **but**:

- VS Code IntelliSense parses the file using the host model, where `uint32_t`
  is `unsigned int`, and complains "no overload" even when `pio run` is green;
- on STM32 and ESP32, `uint32_t` is also `unsigned int`, and there it becomes
  a real compile error.

Therefore, the variable is declared as `unsigned long` in every call. Editing
`.vscode/c_cpp_properties.json` does not help: the file is regenerated.

### MCP2515: 8 or 16 MHz Crystal

`platformio.ini` sets `-D MCP2515_CRYSTAL_MHZ=8`. Cheap boards are made with
both crystals — **check the marking on the crystal** and adjust the flag. If
the value is wrong, bitrate timings are calculated incorrectly, and CAN either
fails to come up or spits out garbage.

### Engine Oil Byte May Be `0xFF`

On N47 diesels, `0x1D0` B1 is always `0xFF`. The naive formula `raw - 48` would
give 207 °C and a constant false overheat alarm, so the decoder discards this
value. On your N46, the byte should be live.

### Yellow-Blue OLED: Boundary at Row 16

The dual-color split is physical, not software: rows 0–15 are always yellow,
16–63 are always blue, and the boundary cannot be moved. A large font placed
without accounting for this gets sliced in half and looks defective.

The layout accounts for this: the yellow strip is dedicated to status, and all
data lies completely below row 16 — four lines with baselines 27 / 38 / 49 / 60.

### tone() and FastLED Share Interrupts

`tone()` on AVR always uses Timer2 regardless of the chosen pin, and
`FastLED.show()` briefly disables interrupts. With a single LED the pause is
tiny, but if you hear clicks in the beep, this is why.

### Configure the Mini360 Before Connecting the Load

Set the trimpot **before** connecting any electronics to the output. Otherwise
the input voltage may appear at the output, and the Nano along with the display
is fried in a second.

### Miscellaneous

- A board with USB-C and CH340 is almost always **new bootloader** (115200),
  hence `board = nanoatmega328new`. With the old `nanoatmega328`, firmware will
  not upload.
- If the port does not appear in `ls /dev/cu.*`, you need the CH340 driver:
  `brew install --cask wch-ch34x-usb-serial-driver`.
- The main firmware does not open Serial and **never transmits on the bus**
  (`MCP_LISTENONLY`). Use the `sniffer` env for debugging.

## Memory

```
RAM:   54.4% (1114 / 2048)
Flash: 60.5% (18580 / 30720)
```

About 12 KB of flash headroom. Full-frame U8g2 mode (1024-byte buffer) does
not fit on a Nano, so page mode is used: 128-byte buffer drawn in a
`firstPage()/nextPage()` loop.

### What Costs How Much

Measured on this project, each item a separate build:

| Item | Flash |
|---|---|
| FastLED library | **3018 bytes** |
| Printing `float` (`print(x, 1)`) | **758 bytes** |
| Large font `logisoso20_tn` | 402 bytes |
| `Serial.begin()` | 106 bytes |

FastLED is the most expensive component, and that cost is for **the library
itself**, not the LEDs: each LED takes 3 bytes of RAM, so the difference between
one and five is twelve bytes. For a single LED, 3 KB is wasteful; the
alternative is manual WS2812 bit-banging in roughly 100 bytes, though timings
are critical there.

Printing floats pulls in `dtostrf`. The project does not use it: values are
stored as integers in tenths and printed manually.

### Is It Worth Buying "Memory Expansion"?

**No — no such module exists for this task.** ATmega328P uses a Harvard
architecture and executes code **only from internal flash memory**. SD cards,
EEPROM, and SPI flash store *data*, not executable code.

If the project outgrows 32 KB, there is only one option — change the board:

| Board | Flash / RAM | What to change |
|---|---|---|
| **Mega 2560 Pro Mini** | 256 KB / 8 KB | pin numbers only, 5 V logic |
| **STM32F103 "Blue Pill"** | 64–128 KB / 20 KB | built-in CAN, 3.3 V logic |
| **ESP32** | 4 MB / 520 KB | built-in CAN, Wi-Fi, 3.3 V logic |

At the current 60%, that is purely theoretical.
