# BMW E90 Instrument Cluster Bench Emulator

Arduino (Nano / Uno) sketch with an **MCP2515** module for powering up and controlling a BMW E90 instrument cluster (DKOML2 / HKOML2) on a workbench.

---

## 1. Wiring Diagram

### Power Supply
* **Arduino:** powered from the computer over **USB** (+5 V).
* **Instrument cluster:** powered from a separate **12 V** power supply (1.5–2 A).

> [!IMPORTANT]
> **DO NOT connect the positive rails (+5 V USB and +12 V) together!**
> **Grounds (GND) MUST be connected together** with a single wire: connect the Arduino `GND` pin to the negative terminal of the 12 V power supply (or pin 18 of the cluster connector). This establishes a common ground reference for the CAN transceiver.

### Instrument Cluster Connector (18-pin black connector X11175)
| Cluster Pin | Function | Connect To |
|---|---|---|
| **Pin 9** | `+12V Kl.30` | Power supply `+12V` |
| **Pin 18** | `GND Kl.31` | Power supply `GND (negative)` and Arduino `GND` |
| **Pin 6** | `K-CAN High` | MCP2515 `CANH` terminal |
| **Pin 7** | `K-CAN Low` | MCP2515 `CANL` terminal |

### Arduino Nano ──► MCP2515 Wiring
| Arduino Nano | MCP2515 Module |
|---|---|
| `5V` | `VCC` |
| `GND` | `GND` |
| `D10` | `CS` |
| `D11` | `MOSI (SI)` |
| `D12` | `MISO (SO)` |
| `D13` | `SCK` |

* **Jumper J1 on the MCP2515 board:** must be **closed** (120 Ω terminator enabled).

---

## 2. Serial Monitor Controls

Open the Serial Monitor in the Arduino IDE at **115200 baud**:
* `w` / `s` — smoothly raise / lower the tachometer needle (`+/- 500 RPM`)
* `p`, `r`, `n`, `d`, `m` — switch the automatic transmission selector (`[P]`, `[R]`, `[N]`, `[D]`, `[M]`)
* `1` .. `8` — select the gear number in manual mode (`M1` .. `M8`)
* `a` — cycle ACC bar stages (0 $\to$ 1 $\to$ 2 $\to$ 3 $\to$ 4 $\to$ strobe)
* `t` — toggle the demo auto-sweep (needle smoothly sweeps 0–7000 RPM with automatic shift-light activation on the ACC bars)
