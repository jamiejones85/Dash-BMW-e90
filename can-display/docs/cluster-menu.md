# Hidden Cluster Menu

Factory service menu of the KOMBI. Opened by holding the trip odometer reset
button with the ignition on; most sections require unlocking via item `19.00`,
while the indicator test `02.00` is available without unlocking.

**Status: most items verified by the owner on this car** (E90 318i 2011,
N46B20, ZF 6HP19). Numbering may differ across trims/configurations.

---

## Why This Matters for the Project

The menu shows **part of the same set as our device**, without a single wire.
This changes the answer to "why build the gadget at all".

| Item | Parameter | Do we have it |
|---|---|---|
| `07.00 KTMP-MOM` | coolant temperature | screen 2 |
| `06.00 TANK L R S` | fuel: left, right, sum | **no**, could not obtain |
| `06.02 TANK-OHM L R` | tank sensor resistances | no |
| `09.00 UB` | system voltage | screen 3 |
| `07.01 ATMP-MOM` | ambient temperature | no |
| `07.03 N-MOT-MOM` | RPM | removed intentionally |

### What Is Missing from the Menu

**ATF temperature and intake air temperature.** Not in any item. That is
precisely what the device provides and the car does not.

Plus constant visibility: the menu has to be opened and cycled through, whereas
the screen sits in front of your eyes and beeps on overheat. Still, the list
where the device is genuinely unique is two parameters, not seven. Worth being
honest about.

---

## ★ Tank Calibration

We held off on reading `STATUS_TANKINHALT` from the cluster partly because
**the response scaling is unknown**: in the SGBD, the results simply say
"Zahlenwert", and the unit is returned as a separate string at runtime (see
[diag-jobs.md](diag-jobs.md)).

The menu removes that uncertainty. Items `06.00` and `06.02` show the exact
same sensors in liters and ohms.

Procedure:

1. Open `06.00`, write down the liters for the left and right sensors.
2. Immediately send `21 0A` to the cluster and record the **raw response**.
3. Repeat at a noticeably different fuel level — two or three pairs will give
   both the multiplier and the offset.

One measurement suffices for the multiplier if the offset is zero; two
measurements solve the system completely. So the blocking unknown is
eliminated in a single trip to the car — provided you can reach the KOMBI over
the bus, which is a separate question (the cluster sits on K-CAN).

---

## Other Useful Items

`02.00 KI TEST` — needle and indicator sweep, **available without unlocking**.
This is the exact feature that the commercial device from the manual markets as
its own capability; in reality, nothing is needed for it.

`15.xx PORT xxh` — controller port values in bits. A ready-made window into
hardware state for reverse-engineering the cluster firmware.

`14.xx FSPxx` — fault memory entries, without a diagnostic scanner.

`20.00 KORR-VERBR` — fuel consumption correction factor. **This is write, not
read**: items `20.01`–`20.03` edit the value digit by digit.

---

## Full List

| Item | Label | What it is |
|---|---|---|
| 01.00 | FGSTNR | cluster VIN |
| 01.01 | K-ZAHL W/T | mileage calibration |
| 01.02 | BMWTNR | cluster part/serial number |
| 01.03 | COD DIA | diagnostic code |
| 01.04 | KI HSTLDATUM | manufacture date |
| 01.05 | HW AEI | hardware version |
| 01.06 | SW | firmware version |
| 01.07 | KODIERDATEN | coding data |
| 01.08 | CAN | bus version |
| **02.00** | **KI TEST** | **indicator test, no unlock required** |
| 03.00 | UNBELEGT | unused |
| 04.00 | VERB-MOM | instantaneous consumption, L/100 km |
| 04.01 | VERB-MOM | instantaneous consumption, L/h |
| 04.02–04.05 | D-VERB1/2 | average consumption and trip distance |
| 05.00 | RW-VERB | average consumption for range |
| 05.01 | RW-MOM | estimated range |
| **06.00** | **TANK L R S** | **fuel: left, right, sum** |
| 06.01 | TANK-ANZ PH | total amount in tank |
| **06.02** | **TANK-OHM L R** | **sensor resistances, Ohm** |
| **07.00** | **KTMP-MOM** | **coolant temperature** |
| 07.01 | ATMP-MOM | ambient temperature |
| 07.02 | ATMP ADC | raw ambient sensor value |
| 07.03 | N-MOT-MOM | engine RPM |
| 07.04 | N-VWF-MOM | warm-up rev limiter, M-series |
| 08.00 | V-EFF | true wheel speed |
| 08.01 | V-ANZ | displayed speed |
| 08.02 | V-SZ | cruise control set speed |
| 08.03–08.06 | DGESCH1/2 | trip distance and time |
| **09.00** | **UB** | **system voltage** |
| 10.00 | KM / WOCHE | weekly mileage |
| 10.01–10.04 | CBS | service counters |
| 11.00–11.03 | EINH | formats: time, distance, temperature, consumption |
| 12.00 | V-ANKUNFT | speed for arrival estimate |
| 12.01 | ANK-ZEIT | time to arrival |
| 13.00 | AUDIO | service chime test |
| 14.00 | FS-EINTRAEGE | fault count in memory |
| 14.xx | FSPxx | fault memory entry |
| **15.xx** | **PORT xxh** | **port value in bits** |
| 16.00 | DIMMRAD-CAN | current backlight brightness over bus |
| 16.01 | PHOTO-ADC | light sensor |
| 16.02–16.03 | DIMM-PWM | backlight PWM |
| 17.00 | DISP-HEIZ | display heater |
| 17.01 | NTC1 NTC2 | thermistors |
| 17.03 | KONTR-PWM | contrast PWM |
| 18.00 | CC-TEST? | Check Control test |
| 19.00 | UNLOCK | menu unlock, invoking again locks it |
| **20.00** | **KORR-VERBR** | **consumption correction factor — write** |
| 20.01–20.03 | KORR | factor digits |
| 21.00 | RESET? | data reset |
