# Components and How to Work With Them

Reference for the purchased modules: purpose, pitfalls, and status in the
project. Full wiring is in [wiring.md](wiring.md), enclosure in
[enclosure.md](enclosure.md).

Car: **BMW E90 318i, 2011 (LCI), N46B20 petrol, ZF 6HP19 automatic transmission.**

| Component | Qty | Pin | In build |
|---|---|---|---|
| Arduino Nano V3.0 TYPE-C, CH340 | 1 | — | yes |
| MCP2515 + TJA1050, CAN | 1 | D10 CS, D2 INT, SPI | yes |
| OLED 0.96″ 128×64 I2C, yellow-blue | 1 | A4 SDA, A5 SCL | yes |
| Mini360, DC-DC | 2 | — | 1 used |
| WS2812B, addressable LED | 5 | D6 | 1 used |
| KY-006, passive buzzer | 1 | D9 | yes |
| TTP-223, capacitive touch button | 4 | D3 (reserve) | no, future |
| BME280 | 0 | A4/A5 | not purchased |
| PLS-40, DuPont | — | — | interconnects |

---

## Arduino Nano V3.0 TYPE-C, CH340

**New bootloader.** A board with USB-C and CH340 is almost always Optiboot,
hence `board = nanoatmega328new` in `platformio.ini`. With the old
`nanoatmega328`, firmware will not upload: bootloader baud rates do not match.

This also makes the watchdog timer safe: Optiboot clears the `WDRF` flag on
startup. With the old bootloader, the first trigger of `wdt_enable()` sent the
board into an infinite reboot loop, recoverable only with an ISP programmer.

**CH340 driver.** If the port does not appear in `ls /dev/cu.*`:

```bash
brew install --cask wch-ch34x-usb-serial-driver
```

**Power.** Regulated 5 V goes to the `5V` pin, **not `VIN`**: `VIN` feeds the
onboard linear regulator rated for 7–12 V, so feeding five volts yields roughly
3.5 V on the output.

**Do not connect USB and external power at the same time.** On clones, the USB
power rail and the `5V` pin are tied together without isolation, so the two
supplies fight each other.

**Memory is the main project constraint.** 32 KB flash (30720 usable) and 2 KB
RAM. Current state: flash 76%, RAM 72%. Measured costs: FastLED 3018 bytes,
printing `float` 758 bytes, large font 402 bytes. Memory **cannot** be expanded
with an external module — ATmega328P is Harvard architecture and executes code
only from internal flash.

---

## MCP2515 + TJA1050

**Check the crystal.** The metal can next to the chip is marked `8.000` or
`16.000`. `platformio.ini` sets `-D MCP2515_CRYSTAL_MHZ=8`. With the wrong
value, bitrate timings are calculated incorrectly, and the bus either fails to
come up or spits out garbage. Reason number one why "nothing works".

**Desolder the 120 Ohm terminator.** The board ships with a resistor between
CAN H and CAN L. It is needed when building a bus from scratch and harmful when
tapping an existing one: the car already has its own two terminators totaling
60 Ohm, and a third drops resistance to 40. The symptom is sneaky — it works
intermittently. Check with a multimeter on an unpowered module.

**5 V power.** The TJA1050 transceiver specifically requires five volts.

**The library wants `unsigned long`.** `readMsgBuf(INT32U *id, ...)`, where
`INT32U` is `unsigned long`. On AVR it matches `uint32_t`, so it compiles, but
IntelliSense complains, and on STM32 and ESP32 it becomes a real error. In all
calls the variable is declared as `unsigned long`.

**Filters are mandatory.** PT-CAN produces 1500–2000 frames per second, and the
MCP2515 has two receive buffers. Without filters, frames are dropped
**silently**. Masks are set to `0x7FF` and all six filters are configured; four
are used and two duplicate the last one because an empty filter lets everything
through.

---

## OLED 0.96″ 128×64, Yellow-Blue

**SSD1306** controller, address `0x3C`. U8g2 library in **page mode**:
128-byte buffer instead of 1024; full-frame does not fit on a Nano.

**The dual-color split is physical.** The top 16 rows out of 64 are always
yellow, below that blue, and the boundary cannot be moved. The layout accounts
for this: the yellow strip is status and alarms, data sits completely below row
16. A large font placed without regard to the boundary gets sliced in half and
looks defective.

**The active area is offset.** The glass is 27 × 27 mm, the lit area is
21.7 × 10.9 mm — not centered on the PCB. Before modeling the enclosure,
measure with calipers from the PCB edge to the lit edge along both axes.

**Solder wires directly, no pin headers.** A male header adds roughly 10 mm of
height that the enclosure does not have.

**`logisoso*_tn` fonts contain digits only.** A decimal point or minus sign may
be missing there, so the integer part is drawn large and the tail (`C`, `.1V`)
in a small font; the minus sign is drawn manually as a rectangle.

---

## Mini360

**Adjust before connecting the load.** Apply 12 V, set the trimpot to 5.0 V
using a multimeter, and only then connect the Arduino. Doing it in reverse may
put the input voltage on the output, frying the Nano and display in a second.

1.8 A rating against our ~60 mA draw gives ample headroom. One of the two
modules is used; the second is a spare.

---

## WS2812B

**You pay for the library, not the LEDs.** FastLED costs 3018 bytes of flash
regardless of count; each LED is 3 bytes of RAM. The difference between one and
five is twelve bytes. For a single LED, 3 KB is wasteful; the alternative is
manual bit-banging in roughly 100 bytes, though timings are critical there.

**`show()` must not be called on every `loop()` pass.** On AVR it disables
interrupts for the entire transfer. Subtle consequences: `millis()` lags (which
all data-staleness logic depends on), `tone()` breaks, and I2C reception
suffers. Called only when the state changes.

Connect `DIN`, not `DOUT`. It is worth putting a drop of clear hot glue in the
⌀5 hole above the LED, otherwise the die dot is visible.

---

## KY-006

Passive: no power needed, sound comes straight from the square wave on the
signal pin. `S` → `D9`, `−` → `GND`, and the middle pin is unconnected on most
boards.

`tone()` on AVR always occupies **Timer2** regardless of the chosen pin. With
`FastLED.show()`, which briefly disables interrupts, the conflict is
unnoticeable with a single LED, but if you hear clicks in the beep, this is
why.

---

## TTP-223 — Future Provision, Not Used in Firmware

**Capacitive: no hole needed**, triggers through plastic. The enclosure has an
exterior finger dimple ⌀16, 1.8 mm deep — it also thins the wall, leaving
1.2 mm under the finger.

Three requirements: thin the wall, press the module against the lid **with no
air gap**, and mark the touch spot. If it fails to trigger, first check the
pressure, then thin to 1.0 mm, then stick a 12 × 12 mm piece of foil onto the
pad.

By default it works as momentary active-high — exactly what `lib/Buttons`
expects. No need to touch the mode jumpers.

Screen switching is currently done via a **steering wheel button** over CAN, so
TTP-223 stays as a fallback option.

---

## BME280 — Not Purchased

Planned for cabin climate. Note: **IHKA already measures cabin temperature**
and returns it via diagnostic request `30 13 01`
(`STATUS_SENSOREN_ANALOG_PORT`). So the module partially duplicates the factory
sensor — you may not need to buy one at all.

It sits on the same I2C bus as the display, address `0x76` or `0x77`. Requires
no extra pins.

---

## Quick Commands

```bash
export PATH="$PATH:$HOME/.platformio/penv/bin"

pio test -e native          # tests on Mac, no hardware
pio run                     # build firmware
pio run -t upload           # flash firmware
pio run -e sniffer -t upload && pio device monitor   # bus reconnaissance
./sim/build.sh              # screen image without hardware
```
