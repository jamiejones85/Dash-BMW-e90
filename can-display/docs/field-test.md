# Bus Reconnaissance on the Car

Step-by-step guide: from breadboard to connecting to PT-CAN. The order is
intentional because each step checks exactly one thing. If you skip ahead and
go straight into the wiring, when there is no data it will be unclear what is
at fault — the crystal, wiring, bus speed, or tap point.

Car: **E90 318i 2011, N46B20, ZF 6HP19.**

---

## Step 0. Bench Checks, Before the Car

### 0.1 Crystal on the MCP2515 Module

Check the marking on the metal crystal can next to the MCP2515 chip:
`8.000` or `16.000`.

In `platformio.ini` it is set to:

```ini
-D MCP2515_CRYSTAL_MHZ=8
```

If yours is 16 — change it to `16`. With the wrong value, bitrate timings are
calculated incorrectly, and the bus either fails to open or spews garbage.
This is the number one reason "nothing works."

### 0.2 120 Ω Terminator — Remove It

Almost every MCP2515 board has a 120 Ω resistor soldered between CAN H and
CAN L. It is needed when building a bus from scratch, and **interferes when
connecting to an existing one**: a healthy car bus already has two terminators
of its own, totaling 60 Ω. A third one drops the resistance to 40 Ω, and
communication starts failing.

On an **unpowered** module, measure with a multimeter between the CAN H and
CAN L terminals. If you see about 120 Ω — the resistor is in place; desolder it
(some boards use a jumper instead, in which case just cut it).

### 0.3 Nano ↔ MCP2515 Wiring

| MCP2515 | Arduino Nano |
|---|---|
| VCC | 5V |
| GND | GND |
| CS | D10 |
| SI | D11 (MOSI) |
| SO | D12 (MISO) |
| SCK | D13 |
| INT | D2 |

The module must be powered from **5 V**: the TJA1050 transceiver requires five
volts.

The display, LED, and buzzer are not needed for reconnaissance — the scanner
outputs everything to Serial. You can leave them disconnected.

### 0.4 Verify That Firmware Uploads

Connect the Nano to your Mac over USB and confirm the port appeared:

```bash
ls /dev/cu.*
```

You should see `/dev/cu.wchusbserial*` or similar. If nothing appears, install
the CH340 driver: `brew install --cask wch-ch34x-usb-serial-driver`, then
reboot.

Upload the scanner:

```bash
pio run -e sniffer -t upload
```

### 0.5 Verify That the Chip Responds

Without connecting anything to the car, open the serial monitor:

```bash
pio device monitor
```

Expected behavior: the scanner runs two 10-second censuses and declares both
silent — since there is no bus. This is normal.

**What matters:** if instead you see

```
MCP2515 init FAILED: check CS wiring and crystal
```

— then the Nano does not see the chip at all. There is no point going further:
check the SPI wiring, module power, and crystal from Step 0.1.

---

## Step 1. First Connection — to OBD, to Verify the Chain

The goal of this step is to make sure the entire chain works on a real car, in
the safest place — the factory diagnostic port, without disassembling anything
or tapping into wiring.

On your 2011 car, pins 6/14 carry the diagnostic **D-CAN** bus. There is no
broadcast traffic there, so the census will show silence — **and that is the
expected result, not a fault**. What we are testing is the second phase:
responses to requests.

OBD-II connector pinout (standard, looking at the car's socket):

| Pin | Function |
|---|---|
| 6 | CAN High |
| 14 | CAN Low |
| 4 or 5 | ground |
| 16 | +12 V, constant |

Connect: `6 → CANH` on the module, `14 → CANL` on the module, `4 → GND`.

About ground, so there is no ambiguity: **the device has only one ground**.
The MCP2515 GND and the Arduino GND are the exact same wire; they are already
tied together during wiring. Pin 4 of the connector connects to this shared
ground, i.e. effectively to the Arduino's `GND`.

CAN H and CAN L are **not** ground — they are a differential pair and must not
be connected to ground. Ground is needed separately and is mandatory: without a
common reference point with the car, the device's potential floats, the
transceiver goes outside its allowed range, and communication fails.

Do not take power from pin 16 right now — the Nano is powered from the laptop
over USB. How to wire power after installation is described in
[wiring.md](wiring.md).

Procedure:

1. Ignition off; plug in the wires.
2. Turn ignition on (no need to start the engine).
3. Start the serial monitor:

```bash
pio device monitor
```

The monitor resets the board on connect, so you will see the output from the
beginning. Full cycle: 10 s + 10 s census, then the PID sweep.

**What you should get:**

```
== phase 1: silent census @ 100 kbit/s (K-CAN), 10 s ==
frames: 0   ~0/s   unique ids: 0
SILENT at this bitrate.
== phase 1: silent census @ 500 kbit/s (PT-CAN / D-CAN), 10 s ==
frames: 0   ~0/s   unique ids: 0
SILENT at this bitrate.
== phase 2: PID sweep 0x00..0xA0 @ 500 kbit/s ==
-> PID 00
   <- 0x7E8  06 41 00 BE 3F A8 13
-> PID 01
   <- 0x7E8  ...
```

The `<- 0x7E8` lines are responses from the engine. If they start coming in,
then **all hardware and all code are working**: the crystal is right, the
wiring is right, the bitrate is right. You can safely move on to PT-CAN.

If there are no responses at all — go back to Step 0.1 (crystal) and Step 0.2
(terminator).

Save the output from this phase; it will be useful: it shows which standard
PIDs the car supports, including `0x5C` (engine oil) and `0x6C` (per one
source — ATF temperature, unconfirmed).

---

## Step 2. Connecting to PT-CAN

Here we start working with the car's wiring, so proceed carefully.

### Where to Look

Specific tap point for E9x / E8x / E7x, from the manual of a commercial device
with the same purpose:

| | |
|---|---|
| Module | **JBBF** (also known as JBE, junction box electronics / fuse box) |
| Location | on the right, **under the glovebox** |
| Connector | **blue connector X14271** |
| Pin 1 | PT-CAN **H**, blue/red wire |
| Pin 2 | PT-CAN **L**, red wire |

There is a second connector X14272 next to it on the same module — do not mix
them up; you need the blue X14271.

Wire colors are given as an extra sanity check: if pin 1 is not blue with a
red stripe, stop and double-check. Differences are possible across model years
and trim levels.

### Check Before Connecting

Even with the exact pinout, it is worth confirming with a measurement: between
pins 1 and 2 with the ignition off there should be about **60 Ω**.

That is the two factory 120 Ω terminators in parallel. No other wire pair in
the car will read that — so this measurement confirms you hit an actual CAN
bus and not neighboring pins. Which exact bus it is will be shown by the
scanner.

It is best to measure a couple of minutes after turning the ignition off so
the modules have had time to go to sleep.

### How to Tap In

Do not cut wires. Options in increasing order of neatness:

- insulation-piercing needle probe — quick, but leaves a pinhole;
- back-probe: a thin probe inserted from the back of the connector alongside
  the wire;
- inline breakout/splitter harness for the connector, if you can find one for
  your module.

Polarity: swapping CAN H and CAN L is harmless — the bus simply will not come
up, and the census will show silence. If a pair with ~60 Ω is silent at both
bitrates — swap the wires and try again.

As before, take ground from the chassis or from pin 4 of the OBD connector.

### Running

Ignition on, preferably with the engine running — then all modules broadcast,
including the EGS with transmission oil temperature.

```bash
pio device monitor
```

**What you should get:**

```
== phase 1: silent census @ 500 kbit/s (PT-CAN / D-CAN), 10 s ==
frames: 15234   ~1523/s   unique ids: 28
TRAFFIC -> broadcast bus. Hardware filters required.
id      count   data            signal
0x1D0   412     8B FF 6A C8 ...  <- [B] EngineData coolant/oil
0x0B5   205     00 00 .. .. 78   <- [P] EGS torque + ATF temp
...
markers: PT-CAN-only 1, K-CAN-only 0
=> PT-CAN. lib/PtCan decoders apply. ATF temp available.
```

Legend for markers: `[P]` — frame appears only on PT-CAN, `[K]` — only on
K-CAN, `[B]` — on both, because the gateway relays it.

The final `=>` line tells you which bus you tapped into.

---

## What to Send Me

Copy the full output from the serial monitor:

1. Both census tables (100 and 500 kbit/s) with their summary lines.
2. The PID sweep output from Step 1 — which PIDs responded.

From this I will be able to:

- confirm that the ATF temperature decoder (`0x0B5`) reads real bytes
  correctly — right now it is verified only against DBC, with no live car
  data;
- find fuel and intake air temperature among unidentified IDs, if they are
  there;
- configure MCP2515 hardware filters for what actually arrives.

If the table ends up with more than 40 unique IDs, the scanner will print
`WARNING: table full` — let me know and I will raise the limit.

---

## Troubleshooting

| Symptom | Most likely cause |
|---|---|
| `MCP2515 init FAILED` | SPI wiring, module power, wrong crystal |
| Silent at both bitrates, but OBD responded | CAN H and CAN L swapped, or not a CAN bus |
| Garbage IDs, nonsensical values | wrong crystal (Step 0.1) |
| Works intermittently, glitches when warm | 120 Ω terminator not removed (Step 0.2) |
| Port does not appear in `/dev/cu.*` | CH340 driver missing |
| Monitor shows nothing | board reset before monitor opened — reopen it |

The scanner runs in `MCP_LISTENONLY` mode during the census: it transmits
nothing onto the car's bus during that time. In the second phase it sends
standard diagnostic requests — the exact same thing any $10 scanner does.
