# What Can Be Displayed on the Cluster Screen

The cluster displays only what it **measures itself** or what **arrives over the
bus**. Everything else (transmission oil temperature, boost pressure) requires an external
source, and custom firmware cannot help there.

Sources for this list:

- **DBC-mega-merge** (`bmw_e9x_e8x1_merged.dbc`) — messages and signals
  whose receiver is listed as `Kombi`. Receiver tags in the DBC are
  community-compiled and incomplete: for example, `0x0AA` (RPM) is not
  addressed to the cluster there, even though the tachometer displays it. Therefore, the absence of
  `Kombi` in the receiver list is not proof that a message does not reach
  it.
- **Firmware findings** — `docs/research/ANALYSIS_NOTES.md` (RAM addresses).
- **Hidden cluster menu** — `can-display/docs/cluster-menu.md`.
- **Bus reconnaissance** — `can-display/README.md` (what sits on PT-CAN vs. K-CAN).

A definitive answer to "what reaches the cluster" would come from a K-CAN log captured from a live
car: a sniffer is available in `can-display` (`pio run -e sniffer`).

---

## 1. Found in Firmware — Ready to Display Now

| Parameter | Location | Formula | Source |
|---|---|---|---|
| Coolant temperature | RAM `0x413A` | `raw − 48 = °C`, `0xFF` — no data | CAN `0x1D0` byte 0 from DME |
| System voltage | RAM `0x0FA0` | already in mV | cluster's own ADC, channel 1 |
| Transmission gear / mode | RAM `0x09FB`, buffer `0x4140` | see log | CAN `0x1D2` from EGS |

For coolant temperature, a patch handler is ready and verified in the emulator (39 bytes, see
`docs/research/HANDOFF.md`, section on coolant temperature on the BC screen).

## 2. Measured or Computed by the Cluster Itself — Address Still Needs to Be Found

These quantities definitely exist inside the firmware: the cluster either measures them itself,
displays them natively, or broadcasts them to other modules.

| Parameter | Why It Definitely Exists |
|---|---|
| Ambient temperature | own NTC sensor on ADC, channel 5 (curve table `0xF8199A` found); cluster broadcasts `0x2CA` |
| Clock and date | cluster is the time source in the vehicle, broadcasts `0x2F8` |
| Fuel: liters, left/right tank | float sensors wired directly to the cluster; job `STATUS_TANKINHALT`, menu item `06.00`; raw data also in `0x349` |
| Range | broadcasts `0x366`/`0x330` |
| Average consumption, average speed | broadcasts `0x362` |
| Odometer, trip meter | displayed natively |
| Speed, RPM | shown by needles; sources `0x1A0`/`0x0CE`/`0x1A6` and `0x0AA` |
| Instantaneous consumption | stock trip computer; `0x1D0` contains `IJV_FU` (injection volume) |

## 3. Arrives at the Cluster Over the Bus — Unpacker Not Found

Messages are addressed to `Kombi` in the DBC. The values are most likely already sitting in
RAM, but where exactly has not yet been determined.

| Parameter | Message | Signal, Formula | Notes |
|---|---|---|---|
| Engine oil temperature | `0x1D0` | `TEMP_EOI`, byte 1, `raw − 48` | petrol only; on N47 always `0xFF` |
| Ambient (barometric) pressure | `0x1D0` | `AIP_ENG`, byte 3, `raw × 2 + 598` hPa | can be displayed as altitude above sea level |
| Target idle RPM | `0x1D0` | `RPM_IDLG_TAR`, `raw × 5` RPM | |
| Longitudinal acceleration | `0x1A0` | `LongAcc`, 12 bits × 0.025 m/s² | g-meter |
| Lateral acceleration | `0x1A0` | `LatlAcc`, 12 bits × 0.025 m/s² | g-meter |
| Yaw rate | `0x1A0` | `YawRate`, 12 bits × 0.05 °/s | |
| Wheel speeds | `0x0CE` | 4 × 16 bits × 0.0625 km/h | e.g., slip |
| Brake pressure | `0x19E` | `BrakePressure`, byte 6 | scaling undocumented |
| PDC distances | `0x1C2` | 8 sensors, cm | |
| Cruise control setpoint | `0x193` / `0x200` | km/h | |
| Oil level | `0x381` | status codes | |
| GPS coordinates | `0x34A` | latitude/longitude | only with CCC/CIC navigation |

## 4. Does Not Reach the Cluster

| Parameter | Why |
|---|---|
| Transmission oil temperature | `0x0B5` `TEMP_GRB` exists only on PT-CAN (`can-display/README.md`); the gateway does not forward it to K-CAN |
| Boost pressure | not found in any message in the DBC |
| Intake air temperature | not found in the DBC |
| Accelerator pedal position, torque | `0x0AA`/`0x0A8` are addressed to EGS/DSC; whether they reach the cluster must be checked with a K-CAN log |

---

## Open Questions Related to Display

- **Where icons and fonts are stored.** The coolant, oil, battery, and fuel icons
  are identical between stock Check-Control messages and custom firmwares —
  they most likely reside in ROM, and mods call the stock rendering routine.
  A quick search for bitmaps in "1 bit per pixel, row-major" format across the
  DKOML2 image yielded nothing (the repeated `0x66` bytes found are `RETP` instructions). The screen is
  4 bits per pixel — storage may be 4bpp, column-major, or compressed.
- **Screen resolution.** The `STEUERN_TESTBITMAP` job draws a test image on the
  screen. Its firmware handler should draw across the
  full area — a good candidate for finding the width and height in pixels.
