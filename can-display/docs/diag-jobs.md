# Diagnostic Requests from SP-Daten

Everything that could not be obtained from broadcast traffic is retrieved via
diagnostic requests. BMW data identifiers are not publicly documented, and we
originally planned to find them by sniffing Tool32 traffic. It turned out that
this is unnecessary: **the request telegram sits right inside the SGBD
bytecode**.

Source: SP-Daten 69.0, directory `E89/ecu`. `.prg` decoder —
[BimmerDaten](https://github.com/…/BimmerDaten), `decoderPrg.py`.

```bash
python3 tools/sgbd_extract.py ".../E89/ecu/KOMB87.prg" TANK
```

---

## Telegram Format

In a job's disassembly, a request looks like this:

```
move  S1,{$82.B,$FF.B,$F1.B,$21.B,$0A.B}
             │     │     │     │     └── data identifier
             │     │     │     └──────── KWP2000 service
             │     │     └────────────── tester address
             │     └──────────────────── ECU address, filled in by EDIABAS
             └────────────────────────── format: 0x80 | payload length
```

The method is verified on a job where the identifier is repeated in a comment:
`STATUS_TANKINHALT` states “`$21 ReadDataByLocalIdentifier`, `$0A Tankinhalt`”,
and the extracted telegram `82 FF F1 21 0A` matches.

Byte `FF` is a placeholder for the ECU address; EDIABAS substitutes the real
address at runtime, and it is not stored in the `.prg` itself. The significant,
transport-independent part is the **service and identifier** — the last two or
three bytes.

---

## What Was Found for Our Parameters

### Instrument Cluster — KOMB87

| Job | Request | What it returns |
|---|---|---|
| `STATUS_TANKINHALT` | `21 0A` | **liters for sender 1 and sender 2**, sum, smoothed sum, tank phase |
| `STATUS_KLEMMENSPANNUNG` | `21 21` | instrument cluster supply voltage, mV |
| `STATUS_A_TEMP_LESEN` | `21 22` | ambient temperature: displayed value and raw value |

`STATUS_TANKINHALT` closes our main gap — **separate tank levels in liters**.
They are not on PT-CAN, on K-CAN they live in frame `0x349`, and here you can
simply ask the cluster for them. `Tankphase` is also returned: 1 — both senders
are healthy, 2 — at least one is faulty.

### Transmission — GS19D (ZF 6HP19)

| Job | Request | What it returns |
|---|---|---|
| `STATUS_GETRIEBETEMPERATUR` | `21 01` | ATF oil temperature, **range −40…215 °C** |
| `STATUS_MOTORTEMPERATUR` | `21 02` | engine temperature according to EGS |
| `STATUS_GETRIEBEPOSITION` | `21 18` | current transmission position |

The range `−40…215` **matches exactly** the description of signal `TEMP_GRB`
in frame `0x0B5` in DBC-mega-merge, on which our `lib/PtCan` decoder is built.
This is independent factory-side confirmation: until now the decoder was only
verified against the DBC, without data from a live car.

The SGBD is signed by authors from ZF — meaning this is documentation from the
transmission manufacturer, not community reverse engineering.

### Engine — MEV17N46 (N46)

| Job | Request | What it returns |
|---|---|---|
| `STATUS_AN_LUFTTEMPERATUR` | `30 0A 01` | **intake air temperature**, A2L name `tans` |
| `STATUS_UBATT` | `30 1C 01` | terminal 87 voltage |

Intake air temperature is our second missing parameter. Note the service: on
the DME it is `0x30` rather than `0x21`, and the identifier is two bytes long.
The job also returns the sensor's raw ADC voltage.

For the N46, both `MEV17N46.prg` and `MEV9N46.prg` sit in the directory — which
one belongs to your car is determined by the response to `IDENT`.

---

## ★ Jobs That Read Bus Messages

The DSC has a group `STATUS_F_CAN_*` with comments of the form “Auslesen der
CAN Botschaft”. Their request identifier **equals the frame's CAN ID**:

| Job | Request | Frame | What it decodes |
|---|---|---|---|
| `STATUS_F_CAN_TASTER_AUDIO_TEL` | `22 01 D6` | **`0x1D6`** | six steering-wheel buttons |
| `STATUS_F_CAN_TEMPOMAT_ACC` | `22 01 94` | `0x194` | cruise-control stalk, 9 fields |
| `STATUS_F_CAN_WISCHERTASTER` | `22 02 A6` | `0x2A6` | wiper stalk |
| `STATUS_F_CAN_LW` | `22 01 18` | `0x118` | steering-angle sensor, 11 fields |
| `STATUS_F_CAN_TYP_SENSORCLUSTER` | `22 01 40` | `0x140` | sensor cluster type |

`0x1D6` decodes into: Telefon, Audio Lautstärke, Audio Suchlauf, Push to
Hear, Sonderfunktion, Push to Talk. Those are the exact six buttons described
in DBC-mega-merge — factory-side confirmation.

### Important Consequence for the Steering-Wheel Button

The DSC sits on **PT-CAN** and reads `0x1D6` as a foreign message. That means
the button frame is available on PT-CAN — either natively or through the
gateway.

This removes the main doubt about the screen-cycling feature: in the
DBC-mega-merge captures, `0x1D6` only appears on K-CAN and there are no PT-CAN
logs at all, and I cautioned several times that button learning might simply
fail to find a candidate. Now there is factory evidence that it will. Final
confirmation will come from `sniffer`.

---

## What of This Is Implemented

### Intake Air Temperature — Done

`lib/Diag` polls the DME once per second with request `30 0A 01` on `0x600` and
waits for the reply on `0x608`. The temperature is shown on the first screen in
the `IAT` field.

The scaling is taken from the SGBD and is unambiguous: “2 BYTE in −2048 bis
2048 Celsius, Min −2047.9375” — a signed 16-bit integer with a step of
1/16 °C.

**The response layout is inferred, not confirmed.** From the SGBD we know the
job returns two 16-bit values in the order “raw ADC, then temperature”; it is
assumed they appear in the frame in the same order right after the echoed
identifier. The decoder discards values outside −60…150 °C — if the layout is
wrong, garbage will land there, and showing a dash is better than showing a
made-up number.

One run verifies it: in its third phase, `sniffer` sends the same request and
prints the **raw response**. If bytes 6–7 divided by 16 yield a plausible
temperature, the layout is correct.

This changes the firmware's bus posture: `MCP_NORMAL` instead of
`MCP_LISTENONLY`. One request per second, but the device now **transmits** on
the engine bus.

### Fuel Tanks — Not Done, and Here Is Why

Two independent reasons:

1. **KOMBI is not on PT-CAN.** The cluster sits on K-CAN, while `0x600`-block
   addressing works within PT-CAN. You can reach it through the gateway from
   the OBD port, but that is a different bus and a different tap.
2. **The response scaling is unknown.** In the SGBD comments for
   `STAT_HEBELGEBER1_WERT` and the other results, it simply says “Zahlenwert”;
   the unit is returned as a separate string at runtime. Neither multiplier nor
   bit width is given. So even after reaching KOMBI, the scale would have to be
   determined empirically.

And there is an easier path: frame `0x349` on K-CAN broadcasts **both senders
directly in liters**, and its decoder is ready and tested on real bytes —
`lib/KCan`. Polling loses to broadcasting here on every count.

**Correction on scaling.** The second reason goes away: the cluster's hidden
menu displays the same senders in liters (`06.00`) and in ohms (`06.02`). It is
enough to compare the menu readings with the raw reply to `21 0A` at two
different fuel levels — multiplier and offset follow from that pair.
See [cluster-menu.md](cluster-menu.md). The bus limitation remains: the cluster
is on K-CAN.

## What This Costs for the Device

Both missing parameters are reachable, but **at the cost of transmitting**.
Right now the firmware runs in `MCP_LISTENONLY` and physically cannot put a
single frame on the bus — that was a deliberate stance.

Another consequence: the cluster sits on K-CAN, the engine and transmission on
PT-CAN, while diagnostic requests sent via the OBD port reach **all** ECUs
through the gateway. So polling requires a different bus than the one we
currently tap.

Possible configurations:

| Option | What it gives | Trade-off |
|---|---|---|
| PT-CAN, listen-only (current) | coolant, engine oil, ATF, voltage | no intake temp or fuel tanks |
| OBD, polling only | everything, including tanks and intake | transmitting, slower, no longer passive |
| PT-CAN listen + poll | everything | transmitting on the engine bus |

The transport is still an open question: the `82 FF F1` header is
K-line/KWP2000 format, whereas on CAN the tester operates over ISO-TP on ID
`0x6F1`. The service and identifier are independent of the transport, but the
framing needs to be confirmed with a capture — the scanner can already do that;
we just need to widen the printed response range beyond `0x7E8..0x7EF`.

---

## What This Is Worth for DBC-mega-merge

Directly — not much: SGBD describes diagnostics rather than broadcasts, so it
will not close the 275 empty messages.

Indirectly — three things:

1. **Cross-checking.** Ranges and units from SGBD confirm or refute DBC
   signals. The `TEMP_GRB` example above is exactly that kind of case.
2. **Ground-truth source.** By polling a job once per second while logging the
   bus, you get pairs of “known value — raw bytes”. That is the missing input
   for finding the scale and offset of unknown signals.
3. **Vocabulary of names.** A2L names like `tans` and the German descriptions
   provide meaningful names for discovered signals instead of `Unknown_3`.

And separately — a method worth running across all of SP-Daten. The
`STATUS_F_CAN_*` jobs document broadcast frames **from the factory side**: the
request identifier gives the CAN ID, and the result list gives the field names.
That is not correlation or guesswork, it is the manufacturer's own description.

### Exhaustive Search: Result

Run across all 379 `.prg` files (302 in `E89/ecu`, 77 in `BASE/ecu`) using
`tools/scan_fcan.py`. **The payoff turned out noticeably smaller than
expected** — I assumed the method would scale, and I was wrong.

```
confident matches: 13, unique frames: 7
total jobs containing Botschaft/Nachricht: 158
```

Out of seven frames, five turned out to be real, and **all of them belong to
one ECU family** — DSC_87 / DSC_89 / DXC_90, i.e., the same code in three
variants. No other E90 ECU has such a group of jobs.

The other 158 mentions of “Botschaft” are bus-state diagnostics (“CAN signal
error”, “message timeout”), not frame decoding.

`ZGW_01` looked promising — a gateway with 14 mentions and even a job to
“output all messages from selected buses” — but that is the F-series gateway:
IP configuration, MOST, “CAN reception starting from F10”. Does not apply to
E90.

### What It Still Gave the DBC

Comparison of factory field names against the current DBC:

| Frame | Factory | DBC | Outcome |
|---|---|---|---|
| `0x1D6` | 7 fields, including **`STAT_TASTER_HORN`** | 6 fields | factory gives the horn button, missing from the DBC |
| `0x2A6` | 4 fields | 2 fields | factory adds `WISCHERPOTI` and two values |
| `0x194` | 3 fields | **11 signals** | DBC is richer: the community uncovered more |
| `0x118`, `0x140` | present | — | require separate analysis |

**Key limitation.** Factory `RESULT` entries give only the *list* of fields,
not their position in the frame: bit extraction happens inside the job's
bytecode. So we learn that `0x1D6` has a horn button, but not which bit it is.
Getting down to bits requires interpreting the job's parsing code — a separate
and noticeably more labor-intensive task.

### Other ECUs: What Else Is There

| ECU | Useful items |
|---|---|
| `DSC_87` | `STATUS_RADGESCHWINDIGKEIT` `21 07` — individual wheel speeds |
| `CAS` | `STATUS_HS_UBAT` `21 5D`, `STATUS_FZG_ZUSTAND` `22 10 15` — 14 bytes of vehicle state |
| `IHKA87` | `STATUS_SENSOREN_ANALOG_PORT` `30 13 01` — climate sensors, including cabin sensors |
| `FRM_87` | `STATUS_DIGITAL_INPUTS` `30 06 01` — lighting and switch inputs |
| `JBBF87` | `STATUS_INTERNAL_VARIABLES` `30 06 01` — **122 results** in a single request |

`IHKA87` is interesting because the climate control already measures cabin
temperature — meaning the BME280 you deferred partially duplicates a factory
sensor.
