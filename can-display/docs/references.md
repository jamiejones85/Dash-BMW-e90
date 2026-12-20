# External Sources

What was used along the way and what exactly each source provided. This is
useful because it makes clear which conclusions are independently confirmed and
which ones rest on a single source.

---

## Bus Data

### DBC-mega-merge

`github.com/Maseg535/E90-and-e8x-DBC-mega-merge-project`, cloned into
`../DBC-mega-merge`. Consolidated DBC for E8x/E9x: 386 messages, 430 signals,
plus captures from a live car and a HIL bench.

**Provided:** all definitions in `lib/KCan` and `lib/PtCan`. The file
`tools/known_values.json` contains the most frequent bytes per ID — the
decoder tests are built on them.

**Limitations:** 275 of 386 messages have not a single signal; 104 IDs appear
in the logs but are missing from the DBC entirely. The raw logs themselves are
not in the repository — only a summary, from which neither periods nor
correlations can be reconstructed.

### loopybunny.co.uk/CarPC

K-CAN reference for E90. **Already absorbed into the DBC** — cited there as
the source of ten signals, including speed, doors, climate, and turn signals.

The separate page on the interface contains no specifics: it lists Arduino and
MCP2515, but gives no pinout, no tap points, and no termination requirements.

### SP-Daten 69.0 + BimmerDaten

Factory diagnostic descriptions. `.prg` decoder — `decoderPrg.py`, coding
data parser — `daten_parser.py`.

**Provided:** request telegrams for all ECUs (see [diag-jobs.md](diag-jobs.md)),
confirmation of the ATF temperature range, and diagnosis of the head-unit
coding issue (see [rad2-coding.md](rad2-coding.md)).

---

## Third-Party Devices for the Same Purpose

### Manual for a Production Mirror-Display

Paper manual for a commercial unit for E9x/E7x/E8x.

**Provided:** the exact PT-CAN tap point — the **JBBF** module, blue connector
**X14271**, pin 1 = CAN H (blue/red), pin 2 = CAN L (red). This was missing
from every other source.

Plus the idea for steering-wheel button learning: the device does not know the
ID ahead of time, and instead finds it by watching which bit changes while the
button is held. Implemented in `lib/BtnLearn`.

### veikkos/e90-can-cluster

`github.com/veikkos/e90-can-cluster` — an Arduino driving an E90 instrument
cluster.

**Provided:** the pinout of the cluster's 18-pin connector (pin 6 CAN H, pin 7
CAN L, pin 9 12 V, pin 18 GND) and the termination warning: “There should NOT
be 120 Ohm termination in the CAN bus adapter”.

### drive2 Post Series (E90 2007, M57 Diesel)

Three posts by the same author: a similar device on ESP32, three iterations
from a 2.4″ to a 5″ DWIN display.

**Independently confirms:**

| Conclusion | How it is confirmed |
|---|---|
| No broadcast traffic on the OBD port | the author reached the same conclusion and moved to the cluster |
| Two buses: K-CAN 100, PT-CAN 500 | stated explicitly with the same numbers |
| `0x3B4` = voltage, first 2 bytes | matches our decoder |
| 120 Ω terminator must be removed | uses an SN65HVD230 with the resistor desoldered |
| `0x2FC` doors | matches the DBC |

**New details we did not have:**

- **Bus-driven sleep.** The device powers on with ignition and shuts down when
  the bus reports no key present. Better than hunting for an ignition-switched
  circuit — see [wiring.md](wiring.md).
- **Multi-value replies.** He notes that diagnostic messages pack several
  parameters into one reply, which lets him hold ~30 parameters every 100 ms.
  We saw the same thing in SGBD: `STATUS_TANKINHALT` returns five values in a
  single request.
- **K-line as a parallel channel** for data missing from broadcasts. Not
  available to us: his car is a 2007 model, while on our 2011 car K-line was
  replaced by D-CAN (transition around 03/2007).

He searched a long time for a tap point — dome light, light module, fuel pump
— and eventually tapped the instrument cluster. For us that problem is solved
by the commercial unit's manual; the tap point is known up front.

---

## Cluster Firmware Reverse Engineering

`../прошивки приборок` — the owner's own project: analysis of KOMBI firmware
(Siemens VDO PL2, Fujitsu MB90F395HA, F2MC-16LX) with a custom disassembler.

**Provided:** the insight that cluster firmware contains authoritative unpackers
for the frames it receives — the unpacker for `0x1D2` was found. This is a
fundamentally more reliable source of definitions than log correlation.

**Blocked by:** flash signature verification (`FLASH_SIGNATUR_PRUEFEN`), which
prevents a modified image from being flashed back. Noted by the author himself
as unsolved.

---

## What Is Confirmed by How Many Sources

| Conclusion | Sources |
|---|---|
| OBD port does not carry broadcast traffic | 3: DBC, manual, drive2 |
| 120 Ω terminator interferes | 2: veikkos, drive2 |
| `0x1D6` = steering-wheel buttons | 3: DBC, SGBD DSC, drive2 (indirectly) |
| `0x3B4` = voltage | 2: DBC (captures), drive2 |
| ATF temperature in `0x0B5` | 2: DBC, SGBD ZF (range) |
| DME intake temperature reply layout | **0 — inferred only from field order** |
| Steering-wheel buttons available on PT-CAN | 1: SGBD DSC, not verified on the car |

The last two rows are what should be checked first.
