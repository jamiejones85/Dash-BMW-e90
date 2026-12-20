# Research on BMW PL2 Family Instrument Clusters (E8x / E9x / E84 / E89)
## Technical Reference: Hardware, Firmware, Reverse Engineering, and 8HP Swap

This document contains the systematized research findings for BMW **KMBI_PL2** family instrument clusters.

> [!IMPORTANT]
> **Verification Check (audit 2026-10-24, `docs/research/AUDIT_2026-10.md`).**
> Most statements below are confirmed by firmware images/SGBD/DBC. However, not everything
> presented here as a "fact" is verifiable: in particular, **§9.2** (RPM thresholds and
> the semantics of `0xFF2843`) and **§13** (subroutine names `0xFC06A0`, `0xFCAC65`,
> `0xFC1D50`, `0xFDC1CD`) are **NOT confirmed by disassembly** (`0xFC06A0`/
> `0xFC1D50`/`0xFCAC65` have zero calls in the image, and the RPM thresholds are
> absent from the image). The §3 interpretation "box/frame = transmission type" was **refuted** by the
> owner. Treat §9.2/§13 as hypotheses until verified against the image.

---

## 1. Hardware Architecture and Circuit Design (Hardware)

### 1.1. Microcontroller (MCU)
* **Model:** **Fujitsu / Spansion MB90F395HA** (F2MC-16LX family, MB90390 series).
* **Specifications:** 16-bit core, built-in Flash memory **512 KB** (address space `0xF80000` - `0xFFFFFF`), RAM **30 KB**, clock frequency 24 MHz, QFP-120 package.
* **Unification fact:** High clusters (**HKOML2**) and DKG clusters (**DKOML2**) use the **exact same physical silicon chip**. Only the production batches and package markings differ.
* *(Source: physical inspection of chips with dial faces removed, Fujitsu datasheet CM44-00201-3E).*

### 1.2. EEPROM Memory
* **IC models:** STMicroelectronics **M35080 / 080D0WQ / 160D0WT** (SOIC-8).
* **Purpose:** Storage of the VIN, mileage, CBS service history, and coding data blocks (NCS Expert).
* **Fact:** Program logic, fonts, character generator, and graphics rendering algorithms are stored **exclusively in the internal Flash memory of the Fujitsu processor**, not in EEPROM.

### 1.3. Instrument Cluster Manufacturers
* **Siemens VDO (Continental):** Manufacturer of High (**HKOML2**) and DKG (**DKOML2**) clusters. Also produced part of the LCI/facelift Low clusters (**BKOML2**) at its factory in Spain (`SPAIN-1`, `SPAIN-2`).
* **Johnson Controls:** Primary supplier of base Low clusters (**KOMB87 / BKOML2**).
* *(Source: factory cluster labels, BMW Lieferant supplier catalog codes).*

---

## 2. Classification of PL2 Platform Clusters in the BMW SP-Daten Database

In the official BMW SP-Daten firmware package (E89), all PL2 platform instrument clusters are strictly divided into four types (families):

| SP-Daten Type | Freikennung | LCD Resolution | Purpose and Models |
|---|---|---|---|
| **KOMBL2** | `HD` | coarse raster (LOW) | Early pre-LCI Low (2005-2007, part numbers 69xxxxx). Short 37-byte symbol table, no manual-mode arrows `<>`, software ceiling - C05/C06. |
| **BKOML2** | `RP` | coarse raster (LOW) | LCI Low (2007-2015). Base cluster for 4-cylinder engines (E90/E91, X1 E84). Full 61-byte symbol table, coding indices C07-C09. |
| **HKOML2** | `RQ` | fine raster (HIGH) | High for 6-cylinder engines (2005-2015). Chrome rings, circular cruise-control scale ring. Coding indices C05-C09. Gear letter strictly without a frame. |
| **DKOML2** | `VF` | fine raster (HIGH) | High for the 7-speed DKG dual-clutch transmission (options 2TC, 2MK) for E92/E93 335i DKG and E89 Z4 35i/35is DKG. MCU package marking: `PL2-DKG E89`. Gear letter inside a frame. |

*(Source of ZB-NR/Freikennung/descriptions: files HKOML2.DAT, DKOML2.DAT,
BKOML2.DAT, KOMBL2.DAT in SP-Daten E89 v69.0 — these are
Zusbauvorschrift tables, ZB-NR→HW-NR, verified byte-for-byte.*
**The "LCD Resolution" column is NOT confirmed by this source** — the
`.DAT` files themselves do not contain a single field about screen/pitch/resolution,
despite the previous footnote. The qualitative difference "LOW — coarser,
HIGH — finer" is independently confirmed by the article
[`docs/article/drive2_gear_box_article.html`](article/drive2_gear_box_article.html)
("pixels noticeably finer" on High) and the general cluster classification, but the
**specific numbers 0.32 mm / 0.5 mm are not verified by any source
in this repository** and must be considered an unconfirmed estimate
(possibly a conjecture from an earlier session) until found in the LCD module
datasheet or measured physically.)*

**Update 2026-10-08 — what disassembly managed to confirm:**
the graphics engine of the DKOML2 firmware operates at **4 bits per pixel**
(16 brightness levels — function `0xFEE3F9` unconditionally returns the constant
`4`), and the low-level blitter (`0xFED9D3`) clips the width of the filled
area to the constant **80 bytes/row = 160 addressable 4-bit pixels**.
This is an **upper addressing bound**, not necessarily the visible screen width —
the height was not found by the same method, and the outermost
"clip-rect = full screen" call (in the LCD controller initialization code) has not yet
been localized. Full breakdown with addresses and call chain:
[`docs/research/ANALYSIS_NOTES.md`](research/ANALYSIS_NOTES.md), section
"2026-10-08: graphics engine reconnaissance".

---

## 3. Reverse Engineering the Gear Selector Frame `[P] [R] [N] [D]`

### 3.1. Why This Is Not Coding
* A complete byte-for-byte comparison of NETTODAT configuration dumps between DKOML2 (with frame) and HKOML2 (without frame) clusters showed that the parameters `SPA_IST_GANG_ENABLE` and `GETRIEBE_ART` are bit-for-bit identical.
* Out of 310 coding parameters, 16 differed between the clusters (mileage, service intervals, sensor calibrations), none of which relate to display rendering.
* It is impossible to enable the frame on HKOML2 via coding in NCS Expert.

### 3.2. Algorithm and Attribute Table in Microcode
Disassembly of the F2MC-16LX firmware revealed:
1. In the data area before the gear symbol table, there is a 4-byte style attribute field:
   * **DKOML2:** **`01 02 01 01`** (present in all versions, 4/4).
   * **BKOML2 (late):** **`01 02 00 00`** (present in 4 of 7 versions).
   * **HKOML2:** **`00 00 00 FF`** (zeroed out in all 9/9 versions, lookup code removed).
2. **Attribute values:**
   * `00` = frame disabled (plain character).
   * `01` = solid permanent frame around the character.
   * `02` = blinking frame (period of 50 CPU timer ticks).
3. **CAN packet processing:**
   * The cluster receives powertrain bus message **`0x1D2`**.
   * Function `0xFAF7FF` extracts the lower bits of byte 1: **`B1 & 0x03`** and stores the value (0..3) in `RAM[0x0CFD]`.
   * The value 0..3 is used as an index into the attribute table: `attr = Table[index]`.
   * On DKOML2, for any index value, the attribute is `01` or `02` — the frame is always displayed, regardless of the transmission type installed in the vehicle (even with a manual gearbox or ZF 6HP torque-converter automatic).
   * On HKOML2, the line-drawing subroutines (`0xFDBE94` and `0xFDBED7`) are never called due to the absence of the handling code.
* *(Source: disassembly of binary `.0pa` dumps with a dedicated F2MC-16LX parser).*

---

## 4. Specifics of Analog Gauges Under the Tachometer (Econometers and Oil Temperature)

### 4.1. Fuel Consumption Scale Markings by Market
Bavarian engineers preserved **identical physical needle behavior for all markets worldwide**:
* **Needle deflects right:** high fuel consumption / full throttle.
* **Needle drops left:** coasting / maximum economy / engine braking.

| Market | Units | Scale Graduations | Leftmost Value (coasting) | Rightmost Value (wide-open throttle) |
|---|---|---|---|---|
| **Europe** | `l/100 km` | `0 … 10 … 20` | 0 l/100 km | 20 l/100 km |
| **USA / UK** | `MPG` (miles/gallon) | `50 … 30 … 20 … 15 … 12` | 50 MPG (~4.7 l/100 km) | 12 MPG (~19.6 l/100 km) |
| **Japan** | `km/l` (km/liter) | `22 … 12 … 8 … 6 … 5` | 22 km/l (4.5 l/100 km) | 5 km/l (20.0 l/100 km) |

*(Source: OEM E90 cluster dials, photos of Japanese-market km/l dials).*

### 4.2. Oil Temperature Gauge
* On sporty variants (**335i N54/N55** and **M3 S65**), instead of a fuel economy gauge, the analog dial shows engine oil temperature:
  * 335i: range 70 - 150 °C (normal operating center 110-120 °C).
  * M3: range up to 170 °C.

---

## 5. Coding Index C09 and 8-Gear Support (ZF 8HP)

### 5.1. Origin of C09 Software
* Production of the E90 sedan ended in 2011 with 6-speed ZF 6HP automatics and the 7-speed DKG dual-clutch transmission.
* Sister-platform models **BMW X1 (E84 LCI)** and **BMW Z4 (E89 LCI)** were produced until **2015-2016**.
* From mid-2011 on the E84/E89 facelift with N20 and N47 engines, BMW transitioned to the 8-speed automatic **ZF 8HP45 / 8HP70** while retaining the `KMBI_PL2` cluster architecture.
* To display 8 gears, the character generator and CAN decoder of the cluster were updated to support `D1..D8`, `S1..S8`, `M1..M8`. This software is captured in coding index **`KMBI_PL2.C09`**.
* **Fact:** Index C09 is the final ceiling for the PL2 platform. Indices C0A and C0B do not exist for `KMBI_PL2`.
* *(Source: SP-Daten E89 v69.0, NCS Expert parameter description files).*

### 5.2. Hardware Board Generations (Why C09 Does Not Flash onto All Clusters)
Software-to-hardware binding in WinKFP is controlled by the `Zusbauvorschrift` file (`HKOML2.DAT` / `BKOML2.DAT`). When flashing is attempted, the `PhysHwNrLesen` job runs:
* **Generation 0101 (HW 20-27, produced 2005-2011):**
  * Header discriminator at address `0xF80042` equals **`0x08`**.
  * Hardware numbers: **HW 9242395** (Low), **HW 9242396** (High), HW 9147949, HW 9168320, etc.
  * Factory software ceiling: **C08**.
  * Attempting to flash C09 in Expert Mode is blocked with error **`COAPI-2041: Wrong Hardware number`** (physical board number mismatch).
* **Generation 0102 (produced late 2011-2015):**
  * Header discriminator at address `0xF80042` equals **`0x09`**.
  * Hardware numbers: **HW 9280355**, **HW 9283868/9283869**, **HW 9316168/9316169**, **HW 4256458**.
  * Full compatibility with **C09** and native 8-gear support.
* *(Source: byte-level parsing of `.0pa` images via `parse_ihex` script, file HKOML2.HIS).*

---

## 6. Reference Tables for Cluster Compatibility with 8 Gears

### 6.1. High Clusters (HKOML2) Supporting C09 and 8 Gears

| Hardware Board (HW-NR) | Sticker Numbers (ZB-NR / catalog part number 62 10 X XXX XXX) | Applicability and Notes |
|---|---|---|
| **HW 9280355** | `9280339`, `9280340`, `9280341`, `9280342` | Transitional LCI (2011) |
| **HW 9283869** | `9283824`, `9283825`, `9283843`, `9283844`, `9283846`, `9283847` | Late LCI (late 2011 - 2012) |
| **HW 9316169** | `9316129` - `9316135`, `9316138`, **`9316139`**, `9316140` - `9316154`, `9316157`, `9316172` | High-volume E90 LCI / E84 / E89 revision (2012-2014) |
| **HW 4256458** | `4256409` - `4256440` (all numbers in series: `4256410`, `4256414`, `4256430`, etc.) | Final X1 E84 LCI clusters (2013-2015) factory-configured for 8HP |

### 6.2. Low Clusters (BKOML2) Supporting C09 and 8 Gears

| Hardware Board (HW-NR) | Sticker Numbers (ZB-NR) | Applicability and Notes |
|---|---|---|
| **HW 9283868** | `9283807` (petrol), `9283808` (diesel), `9283821` | Base E90 LCI clusters (late 2011) |
| **HW 9316168** | `9316119` (petrol), `9316120` (diesel), `9316127` (diesel), `9316131` | Base E90 LCI / X1 E84 clusters (2012-2013) |
| **HW 4256458** *(Low)* | `4256410` (petrol), `4256414` (diesel), `4256430`, `4256434` | Base X1 E84 LCI clusters (2013-2015) with native 8HP support |

---

## 7. Flashing via OBD-II vs. In-Circuit Programmer

### 7.1. When OBD-II Is Sufficient (K+DCAN Cable + WinKFP)
* Flashing official factory BMW software (for example, updating a compatible `0102` generation board to C09 software).
* Factory `.0pa` / `.0ba` files contain valid checksums and a BMW digital signature.
* The cluster bootloader successfully passes the **`FLASH_SIGNATUR_PRUEFEN`** step (script `080100HKOML2.ipo`), and flashing completes normally in 2-3 minutes.

### 7.2. When a Bench Programmer Is Required
* Flashing modified/custom dumps (for example, a manual patch of DKOML2 firmware for 8 gears or hybrid fonts).
* If even a single byte in Flash memory is changed, the `FLASH_SIGNATUR_PRUEFEN` digital signature check fails and the standard bootloader blocks startup.
* **Programming method:** The cluster is disassembled, and CPU pins `MD0`, `MD1`, `MD2` are placed into the direct Flash programming service mode. The programmer (VVDI Prog, Orange5, UPA-USB, or the official Fujitsu Flash Programmer) is connected to the service lines `SIN0`, `SOT0`, `RST` of the MB90F395HA microcontroller.

---

## 8. Specifics of Retrofitting an X1 E84 Cluster into E90 / E92 Chassis

1. **Inoperative tachometer and fuel economy needles when installed "as-is":**
   * **Cause:** The X1 E84 cluster memory contains pulse multipliers and engine protocols for the donor vehicle (N20/N47). When installed, for example, in an E92 with a naturally aspirated 4-cylinder N46 engine (156 hp), the cluster does not recognize the data format from the MEV9 engine control unit.
   * **Solution:** Code the **KOMBI** module in NCS Expert according to the vehicle's factory VO/FA using the **`SG_CODIEREN`** operation with an empty `FSW_PSW.MAN` file. The cluster reads the coupe's vehicle order (N46 engine, 4 cylinders) and automatically sets the correct parameters:
     * `ZYLINDER_ZAHL = 4_zylinder`
     * `DZM_UMRECHNUNG` (tachometer pulse divider)
     * `KVA_FAKTOR` / `KVA_MOTOR` (fuel consumption gauge calibration).
   * After coding, the needles work normally.

2. **Mileage display and tamper dot:**
   * Mileage is pulled into the cluster automatically from the CAS module, taking whichever value is higher.
   * If the short VIN in the protected cells of the 35080/160D0WT EEPROM does not match the VIN in the CAS module, the **red tamper dot** lights up on the display.
   * For proper pairing, the first two rows of the EEPROM must be zeroed before installation in the vehicle.

---

## 9. ACC Section Architecture and Progressive Shift-Light (DKOML2 9283870A)

### 9.1. Vehicle and Lane-Marking Telltale Indicators
* **Indicator dispatcher:** call `CALLP [0xFD47ED]` (`set_telltale(id, state)`).
* **Telltale IDs:**
  * **`ID = 0x24`**: ACC vehicle silhouette (yellow icon of a car ahead).
  * **`ID = 0x25`**: lane markings (side lines of the driving corridor).
* **State values:** `0` = off, `1` = on, `2` = blinking.
* *(Source: disassembly of firmware 9283870A.0pa, addresses 0xFC0F38, 0xFC0F79).*

### 9.2. Horizontal Distance Bar Scale
> ⚠️ **Unconfirmed (audit 2026-10-24):** `0xFF2843` is a real function
> (33 calls in `9283870A`), but what it does has **not been verified**; the RPM thresholds
> below do **not exist** as constants in the image. This is a hypothesis, not a fact.
* **Bar drawing driver:** subroutine `CALLP [0xFF2843]`.
* **Stack parameters:** `(BAR_LEVEL, MAX_BARS)`:
  * `BAR_LEVEL` (`0..4`): number of active bars from bottom to top.
  * `MAX_BARS`: scale limit (`4` is always passed).
* **Progressive shift-light threshold algorithm:**
  * `< 5000 RPM`: passes `(0, 4)` (bars off).
  * `5000 – 5499 RPM`: passes `(1, 4)` (bottom 1st bar lit).
  * `5500 – 5999 RPM`: passes `(2, 4)` (1st and 2nd bars lit).
  * `6000 – 6199 RPM`: passes `(3, 4)` (3 bars lit + vehicle icon ID 0x24).
  * `≥ 6200 RPM`: strobe effect (alternating `(4, 4)` and `(0, 4)` at ~8-10 Hz).
* *(Source: disassembly of 9283870A.0pa at address 0xFC0FF9 and stack trace).*

---

## 10. Selector Logic and Gears D1..D8 (9283870A)

### 10.1. Symbol Addressing and Limit
* **`0xF83DE2`**: 4 bytes of DKOML2 frame style: `01 02 01 01`.
* **`0xF83DE6`**: gear glyphs: `' '` (0), `'1'..'7'` (1..7), `' '` (8).
* **Patch for 8th gear:**
  * Byte `0xF83DEE`: replace space `0x20` with character `'8'` (`0x38`).
  * Byte `0xFB9958`: replace opcode `D7` (`MOVN A, #7`) with `D8` (`MOVN A, #8`).
* **Display buffers in RAM:**
  * `RAM [0x0B2A]`: first mode character (`'D'`, `'M'`, `'S'`).
  * `RAM [0x0B2B]`: second character (gear digit `1`..`8`).

---

## 11. Coding Descriptor Memory Map (Table 0xF83912)

Descriptors of data blocks copied from EEPROM into CPU RAM (36 entries of 12 bytes each):
* **Block #1 (Steuerung_Anzeige):** `RAM 0x11D6`, length 18 bytes.
* **Block #2 (Check-Control):** `RAM 0x4871`, length 64 bytes.
* **Block #4 (Ausstattung_1):** `RAM 0x07EE`, length 2 bytes (`0x07EF`: bit 3 MOTORSPORT, bits 6-7 GETRIEBE_ART).
* **Block #8 (ACC Data):** `RAM 0x0CD8`, length 6 bytes (`0x0CD8..0x0CDD` ACC flags and statuses).
* **Block #9 (Aussentemperatur):** `RAM 0x2853`, length 20 bytes.
* **Free pocket for custom code (Pocket H2):** `0xFB9FF0 – 0xFBBFFF` (8,208 bytes).
*(Source: automated descriptor table parser for 9283870A.0pa).*

---

## 12. Custom Firmware Architecture (Bimmerbit Example) and Injection Points

Based on analysis of 15 photos of a commercial implementation (Bimmerbit for E90 PL2), the following architectural principles were identified:

### 12.1. Dual Sector Paging (Independent Screen Control)
* **Upper LCD sector:**
  * The BC mode-switching state machine is intercepted (BC button on the left steering-column stalk).
  * Custom display modes are added to the standard screen list (clock, consumption, range):
    * Large coolant temperature: radiator icon + number (`XX`) + `°C` symbol.
    * Large oil temperature: oil-can icon + number (`XX`) + `°C` symbol.
    * Exact remaining fuel: jerrycan icon + number (`XX`) + `Ltr` symbol.
    * Digital speed: large font `XX km/h`.
* **Lower LCD sector:**
  * Has two rendering modes:
    1. Classic: single large gear square (`P`, `D`, `D1`..`D8`, `M1`..`M8`, `S1`..`S8`).
    2. Combined: compact gear on the left + coolant temperature (`XX °C`) on the right.
* **Protection of factory systems:**
  * Factory system menus (oil level check `Oil OK` with dipstick graphic, CBS service intervals, Check Control errors) retain the highest interrupt priority and operate normally.

### 12.2. Custom Settings Menu (EEPROM Integration)
* In the cluster settings menu (where clock, units `km/mls`, and rain-sensor sensitivity are configured), an additional entry is added:
  * Icon: speedometer scale in the upper sector.
  * Text in the lower sector: `SWEEP` with selectable options:
    * `OFF`: calibration/sweep disabled.
    * `DUO`: needle sweep of speedometer and tachometer on ignition-on.
    * `ALL`: needle sweep of all 4 gauges (speedometer, tachometer, fuel, econometer/oil temp).
  * The selected state is saved into a free EEPROM cell of the instrument cluster.

### 12.3. Welcome Splash Screen
* Upon receiving CAN packet `0x130` (transition to ignition Kl.15), the factory function for drawing a graphics buffer (1-bit bitmap) is called for 2 seconds to display a logo (BMW + `325xi` / `M-Power`), after which control returns to the standard screen dispatcher.

---

## 13. Exact Addresses of Needle Sweep Procedures and BC Menu Dispatcher (9283870A.0pa)

During in-depth reverse engineering of `9283870A.0pa`, the key subroutines were localized:

> ⚠️ **Unconfirmed (audit 2026-10-24):** the names/purposes of `0xFC06A0`
> (stepper), `0xFCAC65` (sweep), `0xFC1D50` (render_lcd_text), and `0xFDC1CD`
> (bc_dispatcher) are **not confirmed** by disassembly: `0xFC06A0`/`0xFC1D50`/
> `0xFCAC65` have zero `CALLP` calls in the image, and `0xFCAC65`
> disassembles from the middle of an instruction. Treat as hypotheses.

### 13.1. Stepper Motor Positioning Driver (Needle Driver)
* **`0xFC06A0` (`stepper_set_target(motor_id, target_pos)`):**
  * Main subroutine controlling the cluster's stepper motors.
  * Stack parameters: `[motor_id]` (`0x10`..`0x15` for speedometer, tachometer, fuel level, econometer/oil) and target position `[target_pos]`.
* **`0xFCAC65` (`trigger_full_cluster_sweep()`):**
  * Factory full cluster test function (Test 02 "KI TEST").
  * Sequentially sets maximum values, then returns needles to their stops via a chain of calls to `0xFC06A0`.
* **Hook point for automatic sweep (Sweep upon Wakeup):**
  * Entry into the Kl.15 ignition initialization procedure: `CALL 0xAC65` from handler `0xFC2FCA`.

### 13.2. BC Menu and Settings State Machine
* **`0xFDC1CD` (`bc_menu_dispatcher()`):**
  * Main dispatcher handling BC button presses and display mode switching.
  * Manages cycling through BC pages and unit setting items (`km`, `mls`, `l/100km`, `°C` at addresses `0xFF99B2`..`0xFF99C0`).
* **Upper and lower display string table:**
  * String offset index table: `0xFF99C0`..`0xFF9A40`.
  * Text pool: `0xFF9A50`..`0xFF9B86` (including `"Ltr"`, `"Oil"`, `"CHECK"`, `"OK"`, `"RESET"`).
* **LCD text line formatting subroutine:**
  * **`0xFC1D50` (`render_lcd_text_line(format_id, value, unit_id)`):**
    * Formats and places the finished string into the LCD controller's video memory.

---

## 14. Strategic Vision: Universal BMW Kombi Custom Studio Platform

The project backlog includes the concept of open-source, cross-platform software for working with E-series BMW instrument clusters:
1. **Supported platforms:**
   * **E8x / E9x:** KOMBI PL2 (Fujitsu MB90F39x).
   * **E6x:** KOMB60 / M5 / M6.
   * **E7x:** KOMB70 (X5 E70 / X6 E71).
2. **One-click workflow:**
   * Select vehicle generation and chassis.
   * Read current state via OBD-II or bench programmer.
   * Automatically select the latest stock factory firmware from the SP-Daten database.
   * Overlay selected modules (8HP Gears, Shift-Light, Telemetry, Needle Sweep, Welcome Splash).
   * Build the custom image and flash it directly to the unit with an "Upload" button.
