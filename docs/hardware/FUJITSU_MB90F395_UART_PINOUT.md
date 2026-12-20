# Wiring Diagram for Connecting to the Fujitsu MB90F395HA MCU (E9X BASIS / HKOML2 / DKOML2) via UART

This document describes the pinout, built-in bootloader programming mode (Flash Programming Mode), and wiring diagram for a USB-UART adapter (FTDI / CH340 / CP2102) to read and write Flash/EEPROM on the Fujitsu F2MC-16LX MB90390 series microcontroller.

Applies to all BMW E8x / E9x instrument clusters based on this chip:
- **E9X BASIS (Low)** (for example, ZB NR: 9242338-01, HW 27, SW B3.41.81)
- **E9X HIGH (HKOML2)**
- **PL2-DKG (DKOML2)**

> [!IMPORTANT]
> **Pin numbers in this revision have been verified against the official
> Fujitsu/Spansion datasheet** **DS07-13723-8Ea "MB90390 Series"**, section
> "PIN ASSIGNMENTS" → table **"MB90394HA/MB90F394HA/MB90F395HA"**
> (TOP VIEW, LQFP-120, package FPT-120P-M21) — specifically for our chip, not
> for the neighboring `MB90V390HB` in the same series, which has a different
> pinout.
> The previous revision of this document contained **incorrect pin numbers**
> (erroneously Pin 11/12/19-22/23-24) — if you soldered according to it,
> double-check your wiring against the table below before applying power.

> [!CAUTION]
> **2026-10-11: critical correction — the UART pins for entering Boot ROM are
> different.** The entire previous revision of this paragraph (below) named
> `SIN0`/`SOT0` (Pin 7 / Pin 5) as the pins for communicating with the firmware
> bootloader. This **turned out to be wrong** — verified live after hours of
> unsuccessful sync attempts on a completely correctly wired board (re-checked
> multiple times with a multimeter and probe needle): power, MD0/MD1/MD2, RST,
> GND were all right, yet the MCU never responded at any baud rate or on any
> sync byte.
>
> Reason: `SIN0`/`SOT0` are the **general-purpose UART0** pins documented in
> the general MB90390 hardware datasheet. However, **Boot ROM entry on this
> specific chip listens on a different, dedicated UART channel** — this is
> documented only in the separate **Fujitsu "FLASH MCU Programmer for
> F2MC-16LX" Specifications** (table "Serial data I/O pins and start pins for
> each type of microcontroller"), not in the general hardware datasheet, so the
> previous revision of this document missed it. For the `MB90F395H` row in that
> table:
>
> | | Pin | LQFP-120 pin # (from MB90390 datasheet) |
> |---|---|:---:|
> | Serial Data **Input** (Boot ROM RX) | `PB4/SIN4` | **Pin 52** |
> | Serial Data **Output** (Boot ROM TX) | `PB6/SOT4` | **Pin 54** |
> | Starting pin `P00` | = **H** (+5V) | **Pin 93** |
> | Starting pin `P01` | = **L** (GND) | **Pin 94** |
>
> The chip package marking is `MB90F395HA`, which corresponds to the
> `MB90F395H` row of the table (5/10/20 MHz reference oscillator, hence
> `P00=H`) — not the `MB90F394/H` row (4/8/16 MHz reference oscillator, which
> would use `P00=L`).
> **Independently confirmed by two sources**: the same Fujitsu specification
> and a screenshot from the **iProg** programmer pinout database (row
> `MB90394HA/MB90F394H/MB90F394HA/MB90F395H/MB90F395HA`, explicitly showing
> `SIN4`→52, `SOT4`→54 at the same location on the package).
>
> `MD0`/`MD1`/`MD2`/`RST`/`GND` in §2 below remain valid unchanged — the only
> mistakes were the UART signal pin pair and the missing `P00`/`P01`.
> The current final diagram is in §2.1 and §3 below.

> [!CAUTION]
> **2026-10-22 — NOT TESTED LIVE, but a direct contradiction was found in the
> sources: MD0/MD2 in this document may be swapped.**
> The whole document claims `MD2=0 (GND)`, `MD0=1 (+5V)` — yet the very same
> official **Fujitsu FLASH MCU Programmer for F2MC-16LX** specification (the
> same document that provided `SIN4/SOT4/P00/P01` above), section "4. PINS USED
> FOR ON-BOARD REPROGRAMMING", explicitly states:
>
> > *"When **MD2** and **MD1** are set to **"H"** and **MD0** is set to
> > **"L"**, they enter the reprogramming mode."*
>
> This is a **single table row for the entire chip family** (not a special
> exception for one particular chip), placed BEFORE the row-by-row differences
> for `Starting pin` (`P00`/`P01`, etc.) — so it looks like a general rule,
> not something easily confused with a quirk specific to another chip.
>
> Where `MD2=0` in this document originally came from is unknown (it cites "a
> separate F2MC-16LX programming manual" with no exact file or page, see §7). It
> may be an error inherited from an earlier, less carefully verified revision of
> the document (the same one that previously had wrong pin numbers and wrong
> `SIN0/SOT0`, see the callouts above) — meaning this document has already had
> two serious errors caught in this exact area, so default trust should not be
> high until verified.
>
> **Do not flash using the old `MD2=GND` without checking.** If it is currently
> wired `MD2→GND, MD0→+5V` and sync still fails, the next cheap test is to swap
> them: try `MD0→GND, MD2→+5V` (leave MD1 untouched, it stays `+5V` in both
> cases) and check whether the Boot ROM responds. Until that check is done, the
> table in §2 below has **not been corrected** — it still shows the old
> (possibly wrong) option so as not to silently replace one unverified guess
> with another.

> [!CAUTION]
> **2026-10-22 — PRIORITY REVISION: a third party has a complete,
> result-confirmed working setup that differs from what is in this document.**
> This is not just advice — they have technical details about the contents of
> the firmware region `0xFFBFF0-0xFFFFFF` (reset vector, EEPROM flag check,
> etc.) that physically do not exist in `.0pa` calibration files and can only
> be obtained from a real dump via a live Boot ROM. Details and analysis are in
> `docs/research/HANDOFF.md`, section "★★ Revision: the third party...".
>
> **Their working setup (try this NEXT, as a whole, not piecemeal):**
> ```
> Adapter TX -> SIN0 = Pin 7   (NOT SIN4/Pin 52, as above in this document!)
> Adapter RX <- SOT0 = Pin 5   (NOT SOT4/Pin 54!)
> MD2 -> +5V
> MD1 -> +5V
> MD0 -> GND
> P00 and P01 -> GND, through a ~10 kΩ resistor (not directly)
> Adapter set to 5V mode
> ```
> This **directly contradicts** the `SIN4/SOT4` pair above in this document
> (found in the official Fujitsu spec + iProg screenshot, yet never once
> produced a response from the chip live). Since there is a demonstrated result
> versus our theoretical finding, priority temporarily changes: **the next
> attempt must use this entire setup as a whole**, not a hybrid. The remaining
> sections of this document (§2 and below) have not yet been rewritten for this
> — waiting for confirmation on real hardware so we do not rewrite the document
> around an unverified, though promising, third-party report.

---

## 1. General MCU Specifications

* **MCU model:** Fujitsu MB90F395HA (MB90390 family, row
  "MB90394HA/MB90F394HA/MB90F395HA" in the datasheet)
* **Package:** LQFP-120, 0.5 mm pitch, 16×16 mm (package code `FPT-120P-M21`)
* **I/O logic level:** **5.0 V** (set the voltage jumper on the USB-UART adapter to **5V**)
* **Programming interface:** Built-in hardware Bootloader on **UART4** (`SIN4`/`SOT4`, asynchronous serial port) — **not UART0**, see the 2026-10-11 callout above.

---

## 2. Pinout for Programming (LQFP-120)

The built-in bootloader is activated by a specific combination of logic levels on the mode select pins (**MD0, MD1, MD2**):

> [!WARNING]
> **2026-10-24 — table corrected against the primary source.** The MD0/MD1/MD2
> rows below are updated to match the values from the **local** Fujitsu document
> `инструкции фуджицу/*FLASH*MCU*Progr*.pdf`, section "4. PINS USED FOR
> ON-BOARD REPROGRAMMING", which states explicitly: *"When **MD2** and **MD1**
> are set to "H" and **MD0** is set to "L", they enter the reprogramming mode"*
> — i.e., `MD2=+5V, MD1=+5V, MD0=GND`. This agrees with the Fujitsu FLASH MCU
> Programmer specification and with the third party's working wiring. **The old
> value `MD2=GND, MD0=+5V` was incorrect** (see the 2026-10-22 CAUTION callout).
> The `SIN4/SOT4` and `P00/P01` pairs are still unconfirmed live on our board —
> see the callouts above.

| LQFP-120 Pin | Pin Name | Normal Mode Function | State During Programming | Connection to Programmer / Board |
| :---: | :---: | :---: | :---: | :---: |
| **Pin 52** | **SIN4 / PB4** | UART4 RX input ("SIN input for Serial I/O 4") | Receive commands from PC (Boot ROM) | Connect to USB-UART adapter **TXD** |
| **Pin 54** | **SOT4 / PB6** | UART4 TX output ("SOT output for Serial I/O 4") | Transmit response to PC (Boot ROM) | Connect to USB-UART adapter **RXD** |
| **Pin 93** | **P00** | General-purpose GPIO | Logic **1** (+5V) | **to +5V** — required to enter Bootloader! |
| **Pin 94** | **P01** | General-purpose GPIO | Logic **0** (GND) | **to GND** — required to enter Bootloader! |
| **Pin 89** | **MD0** | Mode Select 0 | Logic **0** (GND) | **tie to GND** to enter Bootloader! |
| **Pin 88** | **MD1** | Mode Select 1 | Logic **1** (+5V) | pulled up to +5V on the board |
| **Pin 87** | **MD2** | Mode Select 2 | Logic **1** (+5V) | pulled up to +5V on the board |
| **Pin 90** | **RST** | MCU reset (CMOS Schmitt, pull-up) | Low = Reset | momentarily to GND |
| **Pin 16, 47, 106** | **VSS (GND)** | Common power ground | Common ground | to USB-UART adapter **GND** |
| **Pin 15, 105** | **VCC (+5V)** | Core/peripheral power | +5.0 V | from the board (12V on connector), NOT from the adapter |

> [!NOTE]
> **No longer used** (erroneously listed in the previous revision as the UART
> signal pins for flashing): **Pin 7 (SIN0/P36)**, **Pin 5 (SOT0/P34)**,
> **Pin 6 (SCK0/P35)**. These are real, working UART0 pins — but that is the
> NORMAL application communication channel (for example, K-Line or other
> diagnostics may run over it during normal operation), not the one Boot ROM
> listens on during flashing. If you have already soldered to them, you can
> unsolder them or simply leave them disconnected from the adapter; no harm
> done.

> [!WARNING]
> **Do not confuse with similarly named neighboring pins:** **Pin 1 (RX0)** and
> **Pin 2 (TX0)** are labeled in the datasheet as "RX input / TX output **for
> CAN Interface 0**" — that is the CAN bus, not UART, despite the similar name.
> And **Pin 7 (SIN0)** / **Pin 5 (SOT0)**, which previously looked like the
> obvious candidate from the name "UART 0", turned out **not to be the channel**
> the bootloader listens on (see the callout at the top of the document). The
> required pins are specifically **SIN4 (Pin 52)** and **SOT4 (Pin 54)**.

**Convenient soldering landmark:** `MD2(87) → MD1(88) → MD0(89) → RST(90)` are
four consecutive pins on the same side of the package — find one and the other
three are counted right next to it. `SIN4(52)` and `SOT4(54)` on the opposite
side of the package are not adjacent (there is one more pin between them,
53 — unused in this wiring), but according to iProg there is a labeled `VSS`
(another GND) nearby — a convenient anchor to count from.

> [!IMPORTANT]
> **How the MCU enters flashing mode (Flash Serial Programming Mode):**
> * **Normal operation in the car:** Internal ROM mode (specific MD levels for
>   normal mode are not stated in the local source); `P00`/`P01` have no effect.
> * **In-circuit programming mode:** **`MD2 = 1` (+5V)**, **`MD1 = 1` (+5V)**,
>   **`MD0 = 0` (GND)** — **plus `P00 = 1` (+5V), `P01 = 0` (GND)**, otherwise
>   the bootloader either fails to start or listens on the wrong UART channel.
> Thus, to put the MCU into dump/flash mode, tie **MD0 (Pin 89)** and
> **P01 (Pin 94)** to **GND**, leave **MD1/MD2 at +5V**, apply **+5V to P00
> (Pin 93)**, and momentarily pull **RST (Pin 90)** to ground!
> (MD0/MD1/MD2 levels are from the **local** Fujitsu document
> `инструкции фуджицу/*FLASH*MCU*Progr*.pdf`, section "4. PINS USED FOR
> ON-BOARD REPROGRAMMING": *"MD2 and MD1 → "H", MD0 → "L""*; `P00`/`P01` are
> from the **Fujitsu FLASH MCU Programmer for F2MC-16LX** specification (table
> "Serial data I/O pins and start pins"). **Corrected 2026-10-24:** the earlier
> `MD2=0, MD0=1` contradicted this source.)

---

## 3. Electrical Wiring Diagram

> [!NOTE]
> **2026-10-24:** the images below were generated by `tools/site/gen_uart_svg.py`
> and show both variants with `MD0=GND, MD1=MD2=+5V` — where the local Fujitsu
> PDF, the Fujitsu FLASH MCU Programmer spec, and the third party's working
> wiring all agree. The ASCII diagram below has been updated to the same levels.

**Variant A** — UART0, third party's working wiring (not tested on our board):

![Variant A: UART0, pins 5/7](../../site/assets/img/uart-wiring-a.svg)

**Variant B** — UART4 per Fujitsu specification:

![Variant B: UART4, pins 52/54](../../site/assets/img/uart-wiring-b.svg)

ASCII diagram (corrected 2026-10-24: **MD0** goes to GND, not MD2 — per the
local Fujitsu PDF `MD2=MD1=+5V, MD0=GND`):

```
   [ USB-UART Adapter ]                          [ MB90F395HA MCU ]
       (5V jumper)                                   (LQFP-120)
    +-------------------+                           +-----------------+
    |               TXD |-------------------------->| Pin 52 (SIN4)   |
    |               RXD |<--------------------------| Pin 54 (SOT4)   |
    |               GND |-------------------+------>| Pin 16 (VSS)    |
    +-------------------+                   |       +-----------------+
                                            |
                                            |       +-----------------+
    [ Cluster connector X11175 ]            +------>| Pin 89 (MD0)    |  <-- Flash Bootloader mode!
    |  Pin 9:  +12V (Kl.30) |               +------>| Pin 94 (P01)    |  <-- Required for Bootloader!
    |  Pin 18: GND  (Kl.31) |---------------+------>| Pin 90 (RST)    |  <-- Momentarily to GND to reset
    +-----------------------+                       +-----------------+

    MD1 (Pin 88) and MD2 (Pin 87) remain at +5V (pulled up on the board).
    Pin 93 (P00) -- jumper on the board to MD1/MD2 (both at +5V) -- it is the
    exact same +5V rail; no separate power supply is needed.
```

---

## 4. Safe Connection and Dump Procedure

1. **Board power:**
   * Apply normal +12 V power to the cluster connector X11175 (Pin 9 = +12V, Pin 18 = GND).
   * The instrument cluster's internal regulator produces clean +5.0 V for the MCU.
   * **Do not feed +5V from the USB-UART adapter to the board!** Use only the RX, TX signal lines and GND.

2. **Enter bootloader mode:**
   * Solder a thin wire from **MD0 (Pin 89)** to **GND**
     (MD1/MD2 remain at +5V — corrected 2026-10-24 per the Fujitsu PDF).
   * Solder a thin wire from **P01 (Pin 94)** to **GND**.
   * Solder a thin wire from **P00 (Pin 93)** to **+5V** (for example, to the already located MD1/MD2).
   * Connect adapter **TXD** to MCU **Pin 52 (SIN4)**.
   * Connect adapter **RXD** to MCU **Pin 54 (SOT4)**.
   * Connect adapter **GND** to board **GND (Pin 16)**.

3. **Reset:**
   * Briefly touch the wire from **RST (Pin 90)** to GND (or power on the cluster with MD0 already grounded).
   * The MCU starts its internal ROM bootloader and waits for sync at 9600 / 19200 / 38400 / 57600 baud.

4. **Run the software:**
   * Run the Python dump script on the PC.
   * The script sends the sync command, uploads a mini read agent into MCU RAM, and reads out the entire Flash (512 KB / 768 KB) to a binary `.bin` file.

5. **Return to normal mode:**
   * Unsolder the jumpers from **MD2** and **P01** (MD2 pulls back up to +5V via an internal or external resistor; P01 has no effect in normal mode and can be left unsoldered).
   * Restart the cluster (Reset or power cycle). The cluster boots in normal BMW operating mode.

---

## 5. Safe Pin Identification Before Soldering

LQFP-120 has a 0.5 mm pitch — it is easy to be off by one pin "by eye" from a
photo, and the cost of a mistake varies: accidentally brushing an adjacent GPIO
is nearly harmless, whereas accidentally grounding VCC (Pin 15/105) instead of
MD2 or confusing RST with another pin can leave the board stuck non-functional.

**The package does have a physical "Pin 1" mark.** In the "PACKAGE DIMENSION"
section of the same datasheet (`FPT-120P-M21` drawing), **"INDEX"** is clearly
labeled next to "LEAD No. 1" — meaning one of the four corner marks on the
package (perhaps not all four are identical, as they first appeared in a photo
of a specific unit) really is the orientation marker. **However, from a single
photo you cannot be 100% sure** that the visible dot is that mark rather than
another molding feature, or that the chip is physically soldered in the same
orientation as the datasheet drawing (even though the marking text reads left
to right "as usual"). Therefore, below is a way to confirm pin numbers
independently of visual corner recognition.

**Reliable method — continuity test from known connector pins:**

1. Power off the board.
2. With a multimeter in continuity (beeper) mode, touch one probe to
   **Pin 18 of connector X11175 (GND, Kl.31)** — it is known for certain, as it
   is vehicle chassis ground.
3. With the other probe, touch the candidate **VSS (Pin 16, 47, or 106)** pins
   one by one — exactly one region of a few adjacent pins should buzz (0 Ω).
4. For the **SIN4/SOT4 (Pin 52/54)** cluster: on that same bottom edge of the
   package, iProg shows another labeled **VSS** nearby (near Pin 46-47) — a
   convenient short landmark right at the target so you do not have to count
   from Pin 16 all the way around the perimeter.
5. For the **MD2/MD1/MD0/RST (Pin 87–90)** cluster, the datasheet shows
   **DVSS (Pin 86)** right next to it — a separate "power" ground for the PWM
   output buffers (Pin 57–84). On most simple boards it is tied to the same GND
   net as the main VSS, but verify this first with a continuity test to
   VSS/connector — if it buzzes, that gives you a second short landmark right
   next to the target cluster; if not (separate ground domain), count from an
   already verified VSS/VCC cluster using the `datasheet` diagram rather than
   a board photo.
6. Immediately after each new solder joint, test it for shorts against adjacent
   pins (0.5 mm pitch is easy to solder, and a solder bridge between two
   neighboring legs is the most common cause of "nothing happens" or "the board
   doesn't respond to anything at all").

**Practical tips for soldering 0.5 mm pitch:**
* thin wire (30–32 AWG, tinned/wire-wrap), not ordinary hookup wire —
  otherwise the wire itself bridges neighboring pins;
* the finest possible soldering iron tip (conical, not chisel), with plenty of
  liquid/gel flux;
* right after soldering, strain-relieve the wire with a drop of hot glue or a
  strip of Kapton tape so you do not lift a pin by accidental tension;
* if available, work under a magnifier or microscope.

---

## 6. If Sync Fails (Troubleshooting)

Order of operations is critical: Boot ROM samples the mode select levels **at
the moment of reset**, not continuously. A classic mistake is pulling MD0 to
GND after the chip has already booted into normal mode — nothing will happen
until the next reset.

Correct sequence:

1. Solder **TXD/RXD/GND**, but **do not tie MD0 to GND yet**.
2. Start `fujitsu_flasher.py` — it should wait for sync (sending `0x00` and
   listening for a reply).
3. Tie **MD0 (Pin 89) to GND** (MD1/MD2 remain at +5V).
4. Only now pulse **RST (Pin 90) to GND** (or power on the board if it was off)
   — that is the exact instant the chip reads MD0/MD1/MD2 and either enters
   Boot ROM or boots normally.

If sync still fails after that:

* **First, check `P00`/`P01` (Pin 93/94) and verify TXD/RXD are soldered to
  `SIN4`/`SOT4` (Pin 52/54), not `SIN0`/`SOT0` (Pin 7/5).**
  This is the most common cause of complete silence, discovered on 2026-10-11
  after hours of live debugging — see the callout at the top of the document.
  All the other items below (TXD/RXD, logic level, GND, MD2/RST) were checked
  repeatedly and were NOT the cause in that case, but remain here as a general
  checklist.
* **Swap TXD/RXD.** On some cheap adapters the labels are ambiguous — a very
  common cause of "silence".
* **Check the voltage jumper — it must be 5V**, not 3.3V (this MCU's I/O is
  5-volt).
* **Check GND quality:** it must be a short, low-resistance wire straight to
  Pin 16/47/106, not "through a neighboring board" or a long thin strand — at
  higher baud rates (auto-baud steps up to 38400/57600) a noisy ground breaks
  sync.
* **Check fresh solder joints for continuity/shorts** against adjacent pins
  (see § 5) — especially around MD2/RST, where being off by one pin produces
  "no reaction at all" instead of a clear error.
* **Try a lower starting baud rate** (`--baud 9600`, which is already the
  default) and several RST pulses in a row — Boot ROM occasionally requires
  precise timing of the first `0x00` byte relative to the reset edge.

---

## 7. Sources

Pin numbers and functions (VSS/VCC/MD0-2/RST, package numbering) come from the
official Fujitsu/Spansion datasheet **DS07-13723-8Ea, "MB90390 Series"**,
sections "PIN ASSIGNMENTS" (table "MB90394HA/MB90F394HA/MB90F395HA", TOP VIEW)
and "PIN DESCRIPTION". The datasheet file is proprietary to Fujitsu and is not
included in this repository (see `docs/vendor/` in `.gitignore`); only the pin
numbers and their documented functions are cited as facts.

**Boot ROM pins specifically (`SIN4`/`SOT4`/`P00`/`P01`)** come from the
separate document **Fujitsu "FLASH MCU Programmer for F2MC-16LX"
Specifications** (table "Serial data I/O pins and start pins for each type of
microcontroller", row `MB90F395H`), found on 2026-10-11 via the public archive
bitsavers.mirrorservice.org. Independently confirmed by a second source — the
pinout database of the **iProg** programming tool (screenshot of row
`MB90394HA/MB90F394H/MB90F394HA/MB90F395H/MB90F395HA`, provided by the project
owner), matching on pin numbers `SIN4=52`, `SOT4=54`.
