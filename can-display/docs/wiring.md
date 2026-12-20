# Wiring Diagram and Assembly

Final wiring of the device: display, CAN, buzzer, LED, and touch button. Also
covers how bench debugging differs from permanent installation.

---

## One Ground for the Entire Device

Short answer to a common question: **the device has exactly one ground**.
Arduino GND, MCP2515 module GND, display GND, buzzer GND, LED GND, and car
chassis ground are all **the exact same wire**. There is no separate "CAN
ground."

**CAN H and CAN L are not ground.** They are a differential pair: the receiver
looks at the voltage difference between them, not their level relative to
ground. They must never be connected to ground under any circumstances.

Then why is ground needed at all if the signal is differential? Because the
TJA1050 transceiver needs its own reference point within the bus's allowed
common-mode voltage range. Without a shared ground with the car, the device's
potential floats, and the transceiver falls outside this range — communication
either fails or keeps dropping out.

![Power and ground diagram](wiring/power-tree.svg)

That also answers the power question: **the MCP2515 is powered by the
Arduino**, not by the bus. The CAN bus carries no power at all; it has only
two signal wires.

---

## Power Chain

```
+12 V (switched ignition) ──→ Mini360 ──→ 5.0 V ──→ Nano (5V pin)
                                                      │
chassis ground ─────────────→ Mini360 ──→ GND ────────┴──→ everything else
```

All modules receive power **from the Arduino**, rather than separate wires
from the buck converter. This keeps wiring simpler and guarantees a single
ground.

| From | To | Note |
|---|---|---|
| +12 V switched ignition | Mini360 `IN+` | not constant +12 V, see warning |
| chassis ground | Mini360 `IN−` | |
| Mini360 `OUT+` | Nano `5V` | **not `VIN`** |
| Mini360 `OUT−` | Nano `GND` | |

The `VIN` pin is rated for 7–12 V and feeds the onboard regulator. You cannot
apply 5 V to it: the regulator drops about 1.5 V, leaving the Arduino with
3.5 V. Regulated 5 V goes directly into the `5V` pin.

---

## Full Wiring

### Nano → MCP2515

| Nano | MCP2515 |
|---|---|
| `5V` | `VCC` |
| `GND` | `GND` |
| `D10` | `CS` |
| `D11` | `SI` |
| `D12` | `SO` |
| `D13` | `SCK` |
| `D2` | `INT` |

`D11`, `D12`, `D13` are hardware SPI and cannot be reassigned. `D2` is
required specifically because it is an external interrupt input.

### Nano → OLED

| Nano | OLED |
|---|---|
| `5V` | `VCC` |
| `GND` | `GND` |
| `A4` | `SDA` |
| `A5` | `SCL` |

Wires are soldered directly to the display board without pin headers — headers
add about 10 mm of height that the enclosure does not have.

### Nano → WS2812B

| Nano | WS2812B |
|---|---|
| `5V` | `VCC` / `5V` |
| `GND` | `GND` |
| `D6` | `DIN` |

There is a single LED. Strips have a `DIN` input and a `DOUT` output — connect
the input.

### Nano → KY-006 (buzzer)

| Nano | KY-006 |
|---|---|
| `D9` | `S` |
| `GND` | `−` |

The buzzer does not need power: it is passive, and sound comes directly from
the square wave on the signal pin. The middle pin is unconnected on most
boards.

### Nano → TTP-223 (reserved, unused in firmware)

| Nano | TTP-223 |
|---|---|
| `5V` | `VCC` |
| `GND` | `GND` |
| `D3` | `I/O` |

### MCP2515 → Car

| MCP2515 | Car |
|---|---|
| `CANH` | PT-CAN bus CAN High |
| `CANL` | PT-CAN bus CAN Low |

How to find the pair and where to tap in is covered in
[field-test.md](field-test.md).

---

## What Exits the Enclosure

**Four wires** pass through the ⌀7 cable gland:

| Wire | Destination |
|---|---|
| +12 V | switched ignition circuit |
| GND | chassis ground |
| CAN H | PT-CAN twisted pair |
| CAN L | PT-CAN twisted pair |

CAN H and CAN L should ideally be twisted together so the pair picks up less
noise. Any hookup wire gauge is plenty; current is negligible.

---

## Power Consumption

| Stage | Current at 5 V |
|---|---|
| Arduino Nano | ~20 mA |
| MCP2515 + TJA1050 | ~10 mA, briefly higher during TX |
| OLED | ~15 mA |
| WS2812B, brightness 60/255 | ~10 mA on alarm, otherwise ~1 |
| TTP-223 | ~5 mA |
| **Total** | **~60 mA** |

On the 12 V side that is about 30 mA. The Mini360 is rated for 1.8 A — ample
headroom, nothing to make it heat up.

---

## Two Connection Modes

### On the Bench and During Bus Reconnaissance

The Arduino is powered **from the laptop over USB**; Mini360 and 12 V are not
involved at all. You still need to connect chassis ground, though — for the
transceiver's common reference point.

```
laptop USB ──────→ Nano (power)
chassis ground ──→ Nano GND
CAN H / CAN L ───→ MCP2515
```

### After Installation

USB is disconnected; power comes from the car:

```
+12 V switched ignition ──→ Mini360 ──→ Nano 5V
chassis ground ───────────→ Mini360 ──→ Nano GND
CAN H / CAN L ────────────────────────→ MCP2515
```

> **Do not connect USB and 12 V at the same time.** On Nano clones the USB
> power rail and the `5V` pin are tied together without isolation, so the two
> sources fight each other. Disconnect power from the Mini360 before
> reflashing — or at least pull the fuse on the +12 V line.

---

## First Power-On Sequence

Each step checks one thing. Do not skip any — half the items exist because
doing them in reverse fries the board.

1. **Adjust the Mini360 with no load.** Apply 12 V to the input, turn the trim
   pot, and dial in 5.0 V on the output with a multimeter. Only then connect
   the Arduino. Doing it in reverse can put the input voltage on the output,
   killing the Nano and display in a second.
2. **Check the terminator on the MCP2515.** There should not be ~120 Ω between
   `CANH` and `CANL` on the unpowered module. If there is, desolder it; see
   [field-test.md](field-test.md).
3. **Assemble everything except CAN.** Power, display, buzzer, LED. Apply 5 V:
   the display should show dashes and `NO CAN` in the yellow band — meaning
   the logic is running and there is simply no bus yet.
4. **Connect CAN.** With the ignition on, dashes should be replaced by values
   within a second.

If the screen is blank at step 3 — check power or I2C. If `NO CAN` persists at
step 4 — the MCP2515 did not come up: check crystal, SPI wiring, or
terminator.

---

## Warnings

### Switched Ignition Power Only

OBD pin 16 and most power points in the cabin are **always live**. The device
draws about 30 mA at 12 V and does not shut down when parked.

On an E90, total quiescent sleep current is roughly 30–50 mA. Our 30 mA
doubles it: the car will either fail to sleep properly or drain the battery
over a few days parked.

Take +12 V from a circuit that turns off with the ignition. The manual for a
commercial device with the same purpose suggests the cigarette lighter — but
**verify yours with a multimeter**: on some cars the front cigarette lighter
is always live, which is exactly what we are avoiding. The rule is simple:
turn the ignition off, and the voltage must disappear.

If no suitable circuit is nearby, install a toggle switch and remember to use
it — though that is strictly worse.

### Alternative: Sleep on Bus Silence

There is a way to use **constant +12 V** without draining the battery — put
the device to sleep in software. The idea comes from a DIY E90 display (see
[references.md](references.md)): its unit wakes on ignition and shuts down
when the bus reports the key is absent.

We do not even need to decode key state for this. **PT-CAN goes silent when
the car goes to sleep**, so a rule like "no frames for N seconds → sleep" is
enough. It does not depend on the specific bus or on decoding particular
frames.

What firmware would need for this:

1. Track time since the last received frame.
2. When the threshold is exceeded (30–60 s is reasonable), turn off the display
   and LED, and put the MCP2515 into sleep mode — it has a `sleep` command.
3. Put the ATmega328P into `SLEEP_MODE_PWR_DOWN` with wakeup via the interrupt
   from the MCP2515's `INT` pin: it can wake the microcontroller when a frame
   arrives.

In this mode, current draw drops by orders of magnitude: the MCP2515 in sleep
draws only a few microamps, and so does the ATmega. Everything wakes up on the
very first frame when the car is unlocked and the bus comes alive.

**This is not implemented in firmware yet.** The switched-ignition requirement
remains in force; sleep is a future option if you want simpler wiring.

### CAN Polarity

Swapping `CANH` and `CANL` is harmless — the bus simply will not come up, and
the screen will stay on `NO CAN`. If you found the right pair (about 60 Ω
between the wires with the ignition off) and still have no communication —
swap them.

### The Device Transmits on the Bus — One Request per Second

Previously the firmware ran in `MCP_LISTENONLY` mode and physically could not
transmit a single frame. With the addition of intake air temperature polling,
the mode was switched to `MCP_NORMAL`: once per second it sends request
`30 0A 01` to address `0x600` (DME). Everything else is still read passively
from broadcast traffic.

Details and rationale are in [diag-jobs.md](diag-jobs.md).
