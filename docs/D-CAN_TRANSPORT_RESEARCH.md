# D-CAN Transport for KOMBI (E9x, KOMB87): Technical Report

Date: 2026-10-05. Method: reading source code (EdiabasLib C#, ediabasx TypeScript), official
EDIABAS documentation (API Function Primer, BEST/2 user guide), primary vendor documents,
and local project artifacts (`прошивки приборок/10flash.prg`, `080100HKOML2.ipo`,
`BimmerDaten`). Everything not confirmed by a source is marked explicitly.

**Key finding that changes the architecture:** in a K+DCAN cable, the D-CAN/ISO-TP transport is
implemented **in the cable's own firmware**, not on the host. The PC host (Windows/macOS/Linux) sees
an ordinary COM port and, in D-CAN mode, sends **the exact same BMW-FAST telegram over it as on
the K-line**, just at 115200 8N1. This is confirmed by EdiabasLib's code: for concept
`0x0110` (D-CAN) it sets `baudRate = 115200`, `parity = None`, `ParTransmitFunc = TransBmwFast`,
and writes the telegram bytes straight to `SerialPort` — no CAN IDs, ISO-TP, or EDIC headers are
transmitted
([EdInterfaceObd.cs:828-845](https://github.com/uholeschak/ediabaslib/blob/master/EdiabasLib/EdiabasLib/EdInterfaceObd.cs#L828)).

Important clarification regarding the wording in the task: the class `EdInterfaceDcan` **does not
exist** in EdiabasLib. D-CAN is a "concept" inside `EdInterfaceObd.cs`; for "smart" adapters with
their own firmware, EdiabasLib CAN communication is assembled in `EdCustomAdapterCommon.CreateCanTelegram`
and in the TS port `kdcan/telegram.ts`.

---

## 1. Byte-Level Format of Host ↔ Cable Exchange

### 1.1. Two Different Classes of Cables — They Must Be Distinguished (Confirmed by Code)

| | "Smart" K+DCAN (UART bridge + MCU) | "Dumb" FTDI passthrough |
|---|---|---|
| Detection | host probes the cable, gets `adapterType >= 0x0002` | probe does not respond |
| UART | **always 115200 8N1** (command channel) | at the K-line baud rate (9600/10400) |
| What host sends | wrapper telegram with K-line/CAN parameters inside | "raw" BMW-FAST telegram |

Source: `SerialInterface.ts` — the `isKDCanAdapter` branch keeps the port at
`{ baudRate: 115200, dataBits: 8, parity: "none", stopBits: 1 }` and wraps each transmission in an
adapter telegram; the `else` branch (code comment: *"Dumb FTDI passthrough: drive the UART at
the K-line baud directly"*) configures the port to the baud rate from CommParameter and asserts DTR
to switch direction on the half-duplex K-line
([SerialInterface.ts:677-720](https://github.com/emdzej/ediabasx/blob/main/packages/interface-serial/src/SerialInterface.ts#L677)).
Header comment in `adapterTransport.ts`: *"the PC always talks to the cable at 115200 8N1, and
each K-line transmission is wrapped by createAdapterTelegram(...)"*
([adapterTransport.ts:1-18](https://github.com/emdzej/ediabasx/blob/main/packages/interface-serial/src/kdcan/adapterTransport.ts#L1)).

### 1.2. BMW-FAST Telegram (What Actually Goes to the Cable in D-CAN Mode)

The format is ISO 14230-like with addressing information; the checksum is an **8-bit SUM**
(not XOR!):

```
short form (data <= 0x3F bytes):
  [0x80 | len] [TGT] [SRC] [data ...] [sum8]

long form (data > 0x3F bytes):
  [0x80] [TGT] [SRC] [len_lo] [data ...] [sum8]
  (if len >= 0x100: [0x80] [TGT] [SRC] [0x00] [len_hi] [len_lo] [data...] [sum8])
```

* `TGT` — ECU diagnostic address (in SGBD there is a placeholder `$FF`; EDIABAS substitutes the value).
* `SRC` — tester address; for BMW-FAST this is **`0xF1`** (confirmed: in `SerialInterface.ts`
  `testerAddress ?? 0xf1`, `ecuAddress ?? 0x12`).
* `sum8` — `CalcChecksumBmwFast` = sum of all preceding bytes modulo 256
  ([EdInterfaceBase.cs:933-941](https://github.com/uholeschak/ediabaslib/blob/master/EdiabasLib/EdiabasLib/EdInterfaceBase.cs#L933),
  [checksum.ts](https://github.com/emdzej/ediabasx/blob/main/packages/interface-serial/src/kdcan/checksum.ts)).
* Response length parsing — `TelLengthBmwFast` / `getBmwFastDataWindow`
  ([EdInterfaceBase.cs:881-931](https://github.com/uholeschak/ediabaslib/blob/master/EdiabasLib/EdiabasLib/EdInterfaceBase.cs#L881)).

Ready-to-use telegram builder (ports to Python 1:1) —
[kwp2000.ts:189-221](https://github.com/emdzej/ediabasx/blob/main/packages/interface-serial/src/kdcan/kwp2000.ts#L189).

Example: reading fuel level from KOMBI (`STATUS_TANKINHALT` → `$21 $0A`), SGBD telegram `82 FF F1 21 0A`.
With substituted ECU address `A` and checksum:

```
82 A F1 21 0A sum     where sum = (0x82+A+0xF1+0x21+0x0A) & 0xFF
```

This is independently confirmed by local parsing of SP-Daten within the project itself
(`bmw-e90-can-display/docs/diag-jobs.md`, `.prg` parsing via `BimmerDaten/decoderPrg.py`).

### 1.3. "Smart" Adapter Wrapper: K-Line Parameters (telType 0x00 / 0x02)

Header `00 <telType> ...`; `telType` depends on the adapter firmware version
(`< 0x0008` → `0x00`, otherwise `0x02`):

```
telType 0x00 (9-byte header):
  [0]=0x00 [1]=0x00 [2..3]=baud/2 (big endian) [4]=flags1
  [5]=interByteTime [6..7]=len (big endian) [8..]=data  [last]=sum8
telType 0x02 (11-byte header):
  [0]=0x00 [1]=0x02 [2..3]=baud/2 [4]=flags1
  [5]=flags2 [6]=interByteTime [7]=KWP1281 timeout(60)
  [8..9]=len (big endian) [10..]=data [last]=sum8
```

`flags1` (`KLINEF1_*` constants): `0x07` parity mask (`0=none,1=even,2=odd,3=mark,4=space`),
`0x08` use L-line, `0x10` send pulse, `0x20` **no echo**, `0x40` fast init,
`0x80` use K-line. `flags2`: `0x01` KWP1281-detect.

Source:
[telegram.ts:85-169](https://github.com/emdzej/ediabasx/blob/main/packages/interface-serial/src/kdcan/telegram.ts#L85)
and its C# primary source
[EdCustomAdapterCommon.cs](https://github.com/uholeschak/ediabaslib/blob/master/EdiabasLib/EdiabasLib/EdCustomAdapterCommon.cs).

### 1.4. "Smart" Adapter Wrapper: CAN Telegram (telType 0x01 / 0x03)

This is the format for adapters with an explicit CAN API (Deep OBD / ESP32 / ELM327 replacement):

```
[0]=0x00 [1]=telType(0x01 if ver<0x0009, else 0x03)
[2]=protocol (0x00 BMW, 0x01 TP20, 0x02 ISO-TP)
[3]=baud index (0x01 = 500 kbit/s, 0x09 = 100 kbit/s)
[4]=flags (0x01 NO_ECHO, 0x02 CAN_ERROR, 0x04 CONNECT_CHECK, 0x08 DISCONNECT)
TP20:  [5]=0x0f [6]=0x0a [7]=100 (1000/10)
ISOTP: [5]=0x00 [6]=0x00 [7..8]=canTxId [9..10]=canRxId
telType 0x01: [8..9]=len  [10..]=data   [last]=sum8
telType 0x03: [11..12]=len [13..]=data  [last]=sum8
```

Source:
[telegram.ts:265-345](https://github.com/emdzej/ediabasx/blob/main/packages/interface-serial/src/kdcan/telegram.ts#L265).

### 1.5. Adapter Probe/Initialization Commands (What Actually Goes to the Cable)

Probing uses **BMW-FAST telegrams addressed to a "virtual ECU" at `0xF1`**; the cable responds
first with an **echo of its own transmission**, then with the payload and checksum:

| Command (hex) | Response | What It Returns |
|---|---|---|
| `82 F1 F1 FE FE sum` | 6 B | `resp[4]` = ignition status |
| `84 F1 F1 06 (mode^0x55) (0xFF^0x55) (0x80^0x55) sum` | 8 B | escape/conf: read/write, `mode` XOR 0x55 |
| `82 F1 F1 FD FD sum` | 9 B | `resp[4..5]` = adapterType (BE), `resp[6..7]` = adapterVersion (BE) |
| `82 F1 F1 FB FB sum` | 13 B | `resp[4..11]` = serial number (8 bytes) |
| `82 F1 F1 FC FC sum` | 6 B | `resp[4]` = adapter voltage ×0.1 V |

Source:
[adapterInfo.ts:85-244](https://github.com/emdzej/ediabasx/blob/main/packages/interface-serial/src/kdcan/adapterInfo.ts#L85).
`adapterType >= 0x0002` = "smart" adapter; CAN telegrams are supported starting at `adapterVersion >= 0x0008`
(ISO-TP — starting at `>= 0x0009`).

### 1.6. Initialization into D-CAN Mode

There is no separate "magic" sequence to enter D-CAN. In practice:

1. Open the port at **115200 8N1**, `parity=None`, `stopBits=1`, `dataBits=8`
   ([dcan.ts:29-41](https://github.com/emdzej/ediabasx/blob/main/packages/interface-serial/src/kdcan/dcan.ts#L29)).
2. Raise `DTR` and `RTS` (in TS: `setDtr(true)`/`setRts(true)`); for a "smart" adapter, direction
   lines are encoded in telegram flags rather than the actual DTR pin.
3. Send a BMW-FAST telegram with `TGT` = ECU address. The cable builds the CAN frames itself.
4. For K-line in "smart" mode — first write baud/parity/flags via an adapter telegram;
   fast-init is signaled by the `KLINEF1_FAST_INIT (0x40)` flag or a pulse telegram.

For F-series: if pin 8 is left connected in the cable, it conflicts with Ethernet activation — the
vendor recommends desoldering it (see §1.8).

### 1.7. Echo, DLC, Sequence Numbers

* **Echo**: on a "smart" adapter, an echo of the sent transmission is returned before the response;
  the host must read it and verify it byte-for-byte (`HasAdapterEcho`; in `TransKwp2000` — echo
  verification raises `EDIABAS_IFH_0003` on mismatch). The `KLINEF1_NO_ECHO (0x20)` / `CANF_NO_ECHO (0x01)`
  flag lets you ask the adapter not to send the echo
  ([EdInterfaceObd.cs](https://github.com/uholeschak/ediabaslib/blob/master/EdiabasLib/EdiabasLib/EdInterfaceObd.cs)).
* **DLC**: CAN frames are always 8 bytes; trailing bytes are padded with `0x00` (see construction of `canSendBuffer`).
* **Sequence numbers**: consecutive-frame PCI `0x2N`, where `N` increments 1…15 wrapping to 0;
  the C# code has a separate `blockCount` counter and handles `BlockSize`/`SeparationTime` from the
  flow-control frame
  ([EdElmInterface.cs:595-705](https://github.com/uholeschak/ediabaslib/blob/master/EdiabasLib/EdiabasLib/EdElmInterface.cs#L595)).

### 1.8. Cable Hardware

* USB-UART bridges found in K+DCAN cables: **FT232RL/FT232RQ `0403:6001`** (recommended),
  **CH340/CH341 `1A86:7523`**, **CP2102 `10C4:EA60`** — chipset table in the README of the
  QFLASH21 project ([QFLASH21 README](https://github.com/batko15/QFLASH21)).
* Teardown of a "classic" cable: FT232RL + L7805 voltage regulator (and, apparently, an MCU) — the
  teardown photos only show FT232 and L7805; **the exact MCU model is not reliably confirmed**
  ([auto-diagnosis.org](http://www.auto-diagnosis.org/warning-for-bad-kdcan-cable/)).
  A Russian-language source claims it is "built on Atmega162 and FTDI chips", but that is not a
  primary source — **unconfirmed**.
* The vendor (Jephis Technology / one-stop-electronics) states: you must change the **FTDI latency
  timer from 16 ms to 1 ms**, otherwise communication times out; pin 8 is removed for F-series;
  pin 7 is the primary K-line, pin 8 is the secondary K-line
  ([APN_Connection_Stability.pdf](https://www.one-stop-electronics.com/wp-content/uploads/2023/05/APN_Connection_Stability.pdf)).
* BMW OBD-II connector pinout: `4` — chassis ground, `5` — signal ground, `6` — CAN-H,
  `14` — CAN-L, `7` — K-line (primary), `8` — K-line (secondary; on F-series — Ethernet
  activation), `16` — +12 V. The switch on the cable selects where K-line goes: pin 7 or pin 8;
  it does not affect D-CAN (CAN is always on 6/14) — [UOBDII](http://blog.uobdii.com/kdcan-cable-with-switch-pin-78-good-or-not/).
* For FT232, there is a dedicated thread on EEPROM settings for K+D CAN cables
  ([e46fanatics](https://www.e46fanatics.com/threads/ft232-eeprom-settings-k-d-can-cables.1097604/)).

---

## 2. Ready-Made Host-Side Implementations

### 2.1. EdiabasLib (Reference Implementation)

* URL: <https://github.com/uholeschak/ediabaslib> · language **C# / .NET** · license **GPL-3.0**
  (important: GPL-3 propagates to derivative works — this is a blocker for a closed-source product).
* Files to read:
  * [EdInterfaceObd.cs](https://github.com/uholeschak/ediabaslib/blob/master/EdiabasLib/EdiabasLib/EdInterfaceObd.cs) —
    the entire core: protocol concepts (`case 0x010C/0x010F/0x0110`), `TransKwp2000`, `TransDs2`,
    `TransKwp2000S`, echo, timings `ParTimeoutStd/ParRegenTime/ParTimeoutTelEnd/ParInterbyteTime`,
    `ParTimeoutNr78/ParRetryNr78`, `ParTesterPresentTime/ParTesterPresentTel`,
    EDIC parameters (`ParEdicTesterCanId`, `ParEdicEcuCanId`, sets `0x0001/0x0002/0x0004/0x0091`).
  * [EdInterfaceEdic.cs](https://github.com/uholeschak/ediabaslib/blob/master/EdiabasLib/EdiabasLib/EdInterfaceEdic.cs) —
    subclass of `EdInterfaceObd` (`Interface = EDIC`, property `EdicComPort`).
  * [EdCustomAdapterCommon.cs](https://github.com/uholeschak/ediabaslib/blob/master/EdiabasLib/EdiabasLib/EdCustomAdapterCommon.cs) —
    `CreateCanTelegram`, `CalcChecksumBmwFast`, `InterfaceSetCanIds`, constants `CAN_PROT_BMW/TP20/ISOTP`.
  * [EdElmInterface.cs](https://github.com/uholeschak/ediabaslib/blob/master/EdiabasLib/EdiabasLib/EdElmInterface.cs) —
    the clearest "direct" D-CAN implementation via ELM327: `ATSH6F1`, `ATFCSH6F1`,
    `ATFCSD30<addr>0000`, `ATCEA<addr>`, `ATFCSM1`, `ATMA`, and parsing responses by ID.
  * [EdInterfaceBase.cs](https://github.com/uholeschak/ediabaslib/blob/master/EdiabasLib/EdiabasLib/EdInterfaceBase.cs) —
    `TelLengthBmwFast`, `DataLengthBmwFast`, `CalcChecksumBmwFast`.
  * `EdiabasNet.cs` — BEST/2 interpreter (executes SGBD), `apiNET`/`Api32` — compatible
    `api32.dll`.
* Configuration: [docs/EdiabasLib.config_file.md](https://github.com/uholeschak/ediabaslib/blob/master/docs/EdiabasLib.config_file.md)
  — `Interface = STD:OBD | ADS | ENET | RPLUS | EDIC`, `ObdComPort`, `ApiTrace`, `IfhTrace`,
  `TracePath`, `EcuPath`, `RetryComm`; for Android FTDI — `FTDI:<serial>`.
* Adapter support: [docs/AdapterTypes.md](https://github.com/uholeschak/ediabaslib/blob/master/docs/AdapterTypes.md)
  — "FTDI USB: BMW-DS2 Yes, BMW-FAST Yes, BMW-FAST-ENET **D-CAN**"; includes a separate warning
  about counterfeit FT232R chips.
* Key technical limitation for us: in EdiabasLib, `EdFtdiInterface` (D2XX/bitbang) is compiled
  **only under `#if ANDROID`**; on PC the cable is used as an ordinary COM port
  ([EdInterfaceObd.cs:1493-1522](https://github.com/uholeschak/ediabaslib/blob/master/EdiabasLib/EdiabasLib/EdInterfaceObd.cs#L1493)).
* Reuse from Python: **directly — no**. Options: a .NET sidecar process + JSON-RPC;
  `pythonnet`; or `api32.dll` emulation from EdiabasLib (in which case the host side is native `api32`).

### 2.2. emdzej/ediabasx (Most Convenient Source for a Python Port)

* URL: <https://github.com/emdzej/ediabasx> · language **TypeScript/C11** · license: **NOASSERTION**
  (the repository has a `LICENSE` file, but SPDX is undetermined — must be checked before reuse).
* Valuable contents:
  * `packages/interface-serial/src/kdcan/*` — **complete, clean implementation**: `constants.ts`
    (all flags), `checksum.ts`, `telegram.ts` (all three telegram types), `adapterInfo.ts` (cable
    probing), `adapterTransport.ts` (wrapper), `kwp2000.ts` (BMW-FAST + timers + NR78),
    `fastInit.ts`, `slowInit.ts`, `ds2.ts`, `dcan.ts`, `lineControl.ts`.
  * `packages/protocol-kwp`, `packages/protocol-uds` (ISO-TP segmentation: `segmentIsoTpPayload`,
    `parseIsoTpFrame`).
  * `packages/interpreter` — BEST/2 VM (port of `EdiabasNet`), `packages/best-parser`,
    `packages/best-decompiler`.
  * `reference/` — **decompiled headers of BMW DLLs** (`api32.dll.c/h`, `OBD32.dll.c/h`,
    `ebas32.dll.c/h`, `XStd32`, `XEnet32`, `XNul32`) — primary material on the transport.
  * `docs/interfaces/obd32-protocols.md`, `obd32-analysis.md`, `xstd32-analysis.md` — breakdown of
    OBD32 protocols (K-line: DS2/KWP2000/ISO9141), useful as a reference for timings and concepts.
  * `packages/ediabas/src/config-schema.ts` — practical config schema:
    `protocol: 'kline'|'dcan'|'isotp'|'tp20'`, `testerAddress`, **`ecuAddress`**,
    `testerCanId`, `ecuCanId`, `baudRate` (default 9600), `parity`.
* Reuse from Python: no Python code, but it is **the best specification for a port**; moreover,
  ediabasx can run a JSON-RPC server (`ediabasx serve`) and gateway — it can be called from Python
  as an external process.

### 2.3. pydiabas (Python + EDIABAS)

* URL: <https://github.com/BembelBytes/pydiabas> · PyPI: `pip install pydiabas` · **Python, MIT**.
* What it does: `ctypes` wrapper around `api32.dll` (`WinDLL(find_library("api32"))`), exports
  `apiInit/apiInitExt/apiEnd/apiJob/apiJobData/apiJobExt/apiResultBinary/apiResultText/...`
  (the code uses double-underscore names: `_api32.__apiInit`, `_api32.__apiJob` —
  that is how the actual exports are declared in `api.h`).
  Files: [`src/pydiabas/ediabas/api32.py`](https://github.com/BembelBytes/pydiabas/blob/main/src/pydiabas/ediabas/api32.py),
  [`statics.py`](https://github.com/BembelBytes/pydiabas/blob/main/src/pydiabas/ediabas/statics.py)
  (types `API_BINARY = c_ubyte`, `API_MAX_PARA = 1024`, `API_MAX_PARAEXT = 65536`, error codes
  `EDIABAS_ERROR.IFH_00xx`).
* **Critical**: requires **32-bit Python** (`api32.dll` addressing) and Windows + installed
  EDIABAS ≥ 7.0. The author tested on Python 3.12/3.14 **32-bit**. This is a ready-made candidate
  for option (c).

### 2.4. garagediag (Python, K+DCAN over Serial)

* URL: <https://github.com/tooming/garagediag> · **Python**, license present in repo (LICENSE file).
* `ds2_diag.py`: DS2 on K-line **9600 8E1** (even parity!), frame `[ecu_addr, total_len, data...,
  XOR]`, XOR checksum, retry, timeouts.
* `kline_obd.py`: reference for "raw" access via `termios`/`fcntl` + `IOSSIOSPEED`, fast-init via
  `TIOCSBRK`/`TIOCCBRK` (25 ms low, 25 ms high), telegram `C1 33 F1 81` + sum, echo stripping
  (`if resp.startswith(msg): resp = resp[len(msg):]`).
* `isotp.py`: **clean ISO-TP implementation in Python** (SF/FF/CF/FC, extended addressing, waiting for
  flow-control, `bs`/`stmin`, up to 4095 bytes) — directly reusable if building the CAN layer yourself.
* K-line only; D-CAN is not implemented.

### 2.5. Others (Brief)

| Project | Language / License | What It Implements | From Python |
|---|---|---|---|
| [kmalinich/node-bmw-client](https://github.com/kmalinich/node-bmw-client) | JS, MIT | E38…E9x, DS2/ibus/D-CAN via serial wrappers, 187★ | reference only |
| [ilicmiljan/open-can-controller](https://github.com/ilicmiljan/open-can-controller) | C, GPL | open CAN controller **for E9X instrument clusters** (firmware + PCB) | reference / hardware |
| [batko15/QFLASH21](https://github.com/batko15/QFLASH21) | TS + Android/Java, — | **actual BMW flashing** (DDE4/EDC15) over K-line/KWP2000 from browser; cable chipset table; 5-baud init, echo, 0x78-pending | reference |
| [jakka351/OpenJ2534](https://github.com/jakka351/OpenJ2534) | C/misc | J2534 PassThru resources (DLL, examples) | via ctypes — possible, but BMW D-CAN needs a BMW-specific PassThru driver |
| ediabasx `packages/interface-j2534` | TS | PassThru via **Tactrix OpenPort 2.0** | reference |
| [pylessard/python-can-isotp](https://github.com/pylessard/python-can-isotp) | Python, **MIT** | ISO-TP (ISO 15765-2) over an arbitrary bus (`can-isotp`, v2.0.7) | **requires a CAN interface**; K+DCAN ≠ SocketCAN |
| [pylessard/python-udsoncan](https://github.com/pylessard/python-udsoncan) | Python, **MIT** | UDS (ISO 14229), v1.26.1 | requires `can-isotp` → CAN bus |
| [python-can](https://pypi.org/project/python-can/) | Python | CAN drivers (socketcan, pcan, vector…) | **K+DCAN not supported** |
| `pyserial` 3.5 | Python, BSD | serial | needed |
| `bimmer_connected` | Python | BMW ConnectedDrive cloud (F/G, EV) | **unrelated** to D-CAN/KWP2000 |
| BimmerCode/BimmerLink, xHP | closed-source | internally — ELM327-like / custom transport | not reusable |
| Deep OBD ([uholeschak](https://github.com/uholeschak/ediabaslib)) | Java, GPL-3.0 | Android app built on EdiabasLib + custom adapter firmware | reference |

**Not found:** not a single PyPI package that implements the host side of BMW D-CAN/K+DCAN directly.
`pydiabas` is the only genuinely usable "Python + BMW D-CAN" package, and it works **not via
serial, but via `api32.dll`** (i.e., it is not its own transport, but a wrapper over EDIABAS).

---

## 3. D-CAN / K-CAN / PT-CAN

### 3.1. Speeds and Buses

* **D-CAN** (diagnostic CAN on pins 6/14 of the OBD-II connector) — **500 kbit/s**, ISO 11898-2.
* **PT-CAN** (powertrain) — **500 kbit/s**.
* **K-CAN** (body, instrument cluster, comfort) — **100 kbit/s**, low-speed/fault-tolerant.
* UART to the cable in D-CAN mode — **115200 8N1**; 500 kbit/s is the CAN bus itself, not serial.

The KOMBI cluster in E9x sits on **K-CAN**; diagnostic requests from the OBD port reach it
through the central gateway (CAS/JBE). This matches exactly what is already documented in local
`bmw-e90-can-display/docs/diag-jobs.md`. The exact gateway routing scheme is not confirmed by
primary documents, but the practical consequence is confirmed by the entire ecosystem
(INPA/Tool32/NCS Expert read KOMBI over OBD).

### 3.2. CAN IDs (Confirmed by EdiabasLib Code)

Formula: **ID = 0x600 | <source address>**.

* Tester request: `sourceAddr = 0xF1` → **request ID `0x6F1`** always, regardless of which
  ECU is being addressed.
  Code: `int canHeader = 0x600 | sourceAddr;` → `ATSH6F1`
  ([EdElmInterface.cs:505-508](https://github.com/uholeschak/ediabaslib/blob/master/EdiabasLib/EdiabasLib/EdElmInterface.cs#L505)).
* ECU response: **ID = `0x600 | ecu_address`**, and its low byte equals the ECU address. Check in
  the flow-control frame receiver:
  `((canRecData[0] & 0xFF00) == 0x0600) && ((canRecData[0] & 0xFF) == targetAddr)`
  ([EdElmInterface.cs:628-632](https://github.com/uholeschak/ediabaslib/blob/master/EdiabasLib/EdiabasLib/EdElmInterface.cs#L628)).
  Example: ECU address `0x12` (DME/DDE) → request `0x6F1`, response `0x612`.
* **The ECU address is transmitted inside the frame** — this is ISO-TP **extended addressing**: the
  first payload byte = destination address, the second = PCI.
  ```
  request:  ID 0x6F1   | [TGT] [0x0N] [KWP2000 payload ...] [00..]   (DLC=8)
  response: ID 0x600|A | [0xF1] [0x0N] [payload ...]                 (DLC=8)
  ```
  This is exactly how the C# code constructs frames: `canSendBuffer[0] = targetAddr; canSendBuffer[1] = 0x00|len;`
  ([EdElmInterface.cs:585-593](https://github.com/uholeschak/ediabaslib/blob/master/EdiabasLib/EdiabasLib/EdElmInterface.cs#L585)).
* PCI: `0x0N` single frame, `0x1N` first frame (12-bit length), `0x2N` consecutive,
  `0x3N` flow control (`0x30` CTS / `0x31` wait / `0x32` overflow).
* Regarding `0x6F0`/`0x7DF` (functional broadcast): no functional ID for BMW D-CAN was **found**
  in EdiabasLib's code — only `0x6F1` with the destination address in the payload is used.
  `0x7DF` is the generic OBD-II functional ID and is unrelated to BMW-specific KOMB87 jobs.
  It is **unconfirmed** whether KOMB87 responds to `0x7DF`.

### 3.3. How D-CAN Differs from K-line/DS2

| | DS2 (K-line) | KWP2000/BMW-FAST (K-line) | D-CAN |
|---|---|---|---|
| Physical layer | K-line, 1 wire | K-line | CAN-H/L, twisted pair |
| Speed | 9600 8E1 | 10400 (or 9600) 8N1 | 500 kbit/s |
| Frame | `[addr][len][data...][XOR]` | `[0x80|len][TGT][SRC][data...][sum8]` | ISO-TP over CAN, ID 0x6F1 / 0x600\|A |
| Checksum | XOR | 8-bit sum | none (CAN CRC) |
| Init | 5-baud wake address | fast init (25 ms low) / 5-baud | none, bus is continuously active |

### 3.4. How the Host Selects the Protocol

* The "concept" comes from the SGBD: tables **`KONZEPT_TABELLE`** / **`SG_DiagnoseKonzept`**.
  Verified against the local `d60m47a0_dcan.prg` from EdiabasLib — it contains the strings
  `KONZEPT_TABELLE`, `SG_DiagnoseKonzept`, `KONZEPT_TEXT`, `INTERFACE_TYP`, as well as the ECU
  address table `ECU_ADR_WERT`, `ECU_ADR_HEX`, `ECU_ADR_TEXT` with values `DME/DDE`, `Kombi`,
  `DME/DDE_slave`, `nicht erlaubt`.
* Numeric concepts in EdiabasLib code:

  | Concept | Hex | What It Is | Serial Speed |
  |---|---|---|---|
  | BMW-FAST | `0x010C` / `0x010F` | KWP2000 on K-line (fast init) | from `CommParameter[1]` (9600/10400), parity None |
  | **D-CAN** | **`0x0110`** | CAN diagnostics | **fixed 115200**, parity None, `TransBmwFast` |
  | ISO 9141/OBD | `0x0101`? | DS2/ISO | Even parity |

  ([EdInterfaceObd.cs:788-845](https://github.com/uholeschak/ediabaslib/blob/master/EdiabasLib/EdiabasLib/EdInterfaceObd.cs#L788)).
  `0x0110` requires `CommParameter.Length >= 30`; timeouts are taken from
  `CommParameter[7..10]` (`ParTimeoutStd`, `ParRegenTime`, `ParTimeoutNr78`, `ParRetryNr78`),
  `ParTimeoutTelEnd = 10`.
* SGBD protocol selection jobs (confirmed locally): **`DIAGNOSEPROTOKOLL_LESEN`** →
  results `DIAG_PROT_ANZAHL`, `DIAG_PROT_NR`; **`DIAGNOSEPROTOKOLL_SETZEN`** (argument
  `DIAG_PROT`). In the INPA flash script they are called as `GET_DIAG_PROT` / `SET_DIAG_PROT`
  (functions `GetDiagProt()` / `SetDiagProt()`).
* In the EDIABAS API, the same thing is accessible via `apiSetConfig("Interface", ...)` and SGBD
  jobs; in `EdInterfaceObd.TransmitData`, the following `CommAnswerLenProtected[1]` commands were
  observed: `0x0001` (param set 1), `0x0002` (wake address), `0x0004` (**EDIC CAN**: wake/tester/ECU
  addresses + `KeyBytes = DA 8F <wake> 54 50`), `0x0091` (**EDIC ISO-TP**: `canTxId`/`canRxId`,
  P2/P2ext), `0x0010` start comm, `0x0011` stop comm, `0x0082` normal comm, `0x0084` stop frequent
  ([EdInterfaceObd.cs:1700-1849](https://github.com/uholeschak/ediabaslib/blob/master/EdiabasLib/EdiabasLib/EdInterfaceObd.cs#L1700)).

---
## 4. Practice: Is It Realistic to Build This in Python

### 4.1. Yes, Realistic — But the Scope Depends on the Cable

* **If the cable is "smart" (it has an MCU):** you do **not need** your own D-CAN/ISO-TP at all. Python
  needs to do exactly two things: (1) serial 115200 8N1 and (2) assembling/parsing a BMW-FAST telegram with a checksum.
  That is roughly 300–400 lines. That is exactly how EdiabasLib works on PC.
* **If the cable runs "smart" EdiabasLib firmware (Deep OBD/ESP32):** you need the CAN path via
  adapter-telegram (telType `0x03`, ISO-TP, `canTxId=0x6F1`, `canRxId=0x600|A`) — which means
  you need ISO-TP in Python (`garagediag/isotp.py` is a ready-made skeleton).
* **If it is just a plain CAN interface** (SocketCAN/PCAN/Tactrix J2534) — then `python-can` +
  `can-isotp` + a thin custom BMW addressing layer.

### 4.2. Pitfalls (All Confirmed by Code)

1. **TesterPresent (`0x3E`)**: mandatory, otherwise the ECU exits the diagnostic session. In
   EDIABAS/EdiabasLib it is parameterized by the SGBD: `ParTesterPresentTime` (interval, ms) and
   `ParTesterPresentTel`/`ParTesterPresentTelLen` (the telegram bytes themselves, usually `3E`/`3E 80`).
   For D-CAN via EDIC set 4, the interval is taken from `CommParameter[60..61]` and the telegram from
   `CommParameter[49..]`; for ISO-TP set `0x0091`, the interval is `[72..73]` and the telegram is `[77..]`
   ([EdInterfaceObd.cs:1724-1736, 1809-1821](https://github.com/uholeschak/ediabaslib/blob/master/EdiabasLib/EdiabasLib/EdInterfaceObd.cs#L1724)).
   The background thread `StartCommThread()` sends it automatically. In the INPA flash script this corresponds to
   calls to `TesterPresentHandling()` / `StopTesterPresentHandling()` — meaning **during flashing,
   tester-present is managed explicitly**.
2. **Timings**: `P1` (inter-byte/telegram-end), `P2` (response, default in SGBD), `P2*` on
   `0x78`, `P3` (regen time between requests), `W1..W5` during initialization. In the TS implementation
   the default values are: `w1=300, w2=20, w3=20, w4=50, w5=300, p1=10, p2=1200, p3=20, p4=0,
   timeoutNr78=5000, retryNr78=2`
   ([kwp2000.ts:5-19](https://github.com/emdzej/ediabasx/blob/main/packages/interface-serial/src/kdcan/kwp2000.ts#L5)).
3. **NR78 (0x78 = "response pending")**: response `7F <svc> 78` extends the wait timeout up to
   `ParTimeoutNr78`; you must NOT treat this as the final response and must retry reading (same logic in
   C#: `ParTimeoutNr78`/`ParRetryNr78`). This is critical for flashing — flash erase returns
   `0x78` and `RoutineNotComplete`.
4. **Echo**: on a "smart" cable, read and verify the echo, otherwise the entire response parsing shifts out of sync.
   On a "dumb" cable, echo on the K-line wire is stripped by comparing against what was sent.
5. **Line direction (DTR)**: half-duplex K-line requires DTR during transmission
   (`ParSendSetDtr`); for a "smart" cable, the opposite — DTR is not needed, direction is inside the
   telegram (`ParSendSetDtr = !HasAdapterEcho`).
6. **FTDI latency timer = 1 ms** — otherwise timeouts occur.
7. **Thread safety**: both response reception and tester-present live in a separate thread; in Python —
   `threading` + `serial` with careful locking.
8. **Do not confuse checksums**: BMW-FAST/adapter — additive sum; DS2/KWP1281 — XOR (`CalcChecksumXor`).

### 4.3. PyPI and EDIABAS as a Backend

* PyPI: there is **no** ready-made BMW D-CAN transport (see §2.5). `can-isotp`/`udsoncan` require a CAN bus;
  K+DCAN is not supported in `python-can`. `pyserial` + custom telegram is the working path.
* EDIABAS as a backend — **the most reliable path for flashing**, officially documented:
  * `APIBOOL apiInit(void)`, `APIBOOL apiInitExt(const char *ifh, const char *deviceUnit,
    const char *deviceApplication, const char *reserved)` — `ifh` = interface handler
    (for example `STD:OBD`, `EDIC`, `ENET`).
  * `void apiJob(char *ecu, char *job, char *para, char *result)` — **asynchronous**: `ecu` is the
    `.prg` name, otherwise `.grp`; parameters separated by `;`; poll `apiState()` until READY, then call
    `apiResult*()`.
  * `void apiJobData(char *ecu, char *job, unsigned char *parabuf, int *paralen, char *result)` —
    for binary parameters (needed for writing flash).
  * `apiSetConfig(const char *config, const char *value)` / `apiGetConfig`, `apiErrorCode`,
    `apiErrorText`, `apiResultText`, `apiResultBinary`, `apiResultNumber/Name/Format`, `apiResultsNew/Scope/Delete`,
    `apiBreak`, `apiEnd`.
  * Types/limits: `API_BINARY = unsigned char`, `API_MAX_PARA = 1024`, `API_MAX_PARAEXT = 65536`,
    `API_MAX_BINARYEXT = 65536`.
  * Source: **EDIABAS API Function Primer** — [apiref.pdf](http://obdrus.ru/f/apiref.pdf)
    (mirror of the official document), and [BEST/2 user guide](http://obdrus.ru/d/787731/d/bestuser.pdf)
    (description of `.prg`/`.grp`, `INITIALISIERUNG`, `EcuPath` in `EDIABAS.INI`).
  * Ready-made Python wrapper — `pydiabas` (MIT), **32-bit Python**, Windows.
  * Tool32: a command-line batch mode is documentedly **not found**; there is a "Testrun" on `.tst` files,
    which must reside in the ECU directory
    ([Tool32 news](https://git.0x45.cz/em/bmw-advanced-tools/raw/commit/f743fd5cb15e787da7404f2a0b2d1797af79f8ad/app/EDIABAS/Bin/Tool32_News_EN.pdf)),
    and a Standard Tools mirror repository —
    [git.0x45.cz/em/bmw-advanced-tools](https://git.0x45.cz/em/bmw-advanced-tools). Conclusion: shelling out
    to Tool32 is unreliable; you should use `api32.dll` (option c) or a .NET sidecar (option b).

---

## 5. Flashing Over D-CAN

### 5.1. What Has Been Established for Certain (Local Primary Artifacts)

The project already contains `прошивки приборок/10flash.prg` (header `@EDIABAS OBJECT`, SGBD named
**`FLASH`**, built from `FLASH.B2V`) and `080100HKOML2.ipo` — an INPA script for flashing the HKOML2 instrument cluster.
From it, the **complete call sequence** can be extracted:

```
JOB_ERMITTELN, INFO, SG_IDENT_LESEN, SG_AIF_LESEN, SG_AIF_SCHREIBEN, SG_STATUS_LESEN,
SG_PROGRAMMIEREN, FEHLER_LOESCHEN, DATEN_REFERENZ, HW_REFERENZ, ZIF_BACKUP, U_PROG_LESEN,
GET_DIAG_PROT, SET_DIAG_PROT, SET_ECU_ADDRESS, SG_INNENTEMP_LESEN, SG_PHYS_HWNR_LESEN
```

Inside `SG_PROGRAMMIEREN` (from `.ipo` strings — the actual flash flow):

1. `FLASH_PARAMETER_LESEN` → `SG_ADRESSE`, `FLASH_ZEITEN`, block parameters;
   `FLASH_PARAMETER_SETZEN` (ECU address and parameters);
2. `FLASH_ZEITEN_LESEN` → `FLASH_LOESCHZEIT`, `FLASH_SIGNATURTESTZEIT`, `FLASH_RESETZEIT`,
   `FLASH_AUTHENTISIERZEIT`;
3. `FLASH_BLOCKLAENGE_LESEN` → `FLASH_BLOCKLAENGE_GESAMT`, `FLASH_BLOCKLAENGE_DATEN`;
4. `FLASH_PROGRAMMIER_STATUS_LESEN` → `FLASH_PROGRAMMIER_STATUS` (before programming, after
   programming, after signature, after RESET; messages: *"Programmierstatus nicht plausibel"*,
   *"SG meldet Programmierung NOK. Abbruch!!"*, *"Programmierung erfolgreich beendet"*);
5. `FLASH_LOESCHEN` (erase; handling of `RoutineNotComplete`, *"Ueberschreitung der
   FlashLoeschzeit"*);
6. `AUTHENTISIERUNG_ZUFALLSZAHL_LESEN` (challenge) → `AUTHENTISIERUNG_START`
   (**`Symetrisch`** and **`Asymetrisch`** variants!) → `AuthentisierungZeit`;
7. `FLASH_SCHREIBEN_ADRESSE`, then `FLASH_SCHREIBEN` / `FLASH_SCHREIBEN_XXL` /
   `FLASH_SCHREIBEN_STATUS` / `FLASH_SCHREIBEN_ENDE` (`DatenDownload` / `DownloadEnde`);
8. `FLASH_SIGNATUR_PRUEFEN` (error message *"Fehler im Aufruf der Signaturpruefung"*);
9. `STEUERGERAETE_RESET` / `STEUERGERAETE_RESET_DELAY`;
10. `U_PROG_LESEN` (`U_PROG`), `FEHLER_LOESCHEN`, `AIF_LESEN`/`AIF_SCHREIBEN`, `ZIF_LESEN`/
    `ZIF_BACKUP_LESEN`.

The complete list of KOMB87 jobs (133 total) is already documented locally in
`прошивки приборок/KOMB87_JOBS.md`: `FLASH_ZEITEN_LESEN`, `FLASH_BLOCKLAENGE_LESEN`,
`AUTHENTISIERUNG_ZUFALLSZAHL_LESEN`, `AUTHENTISIERUNG_START`, `FLASH_PROGRAMMIER_STATUS_LESEN`,
`FLASH_SIGNATUR_PRUEFEN`, `FLASH_LOESCHEN`, `FLASH_SCHREIBEN_ADRESSE`, `FLASH_SCHREIBEN`,
`FLASH_SCHREIBEN_ENDE`, `STEUERGERAETE_RESET`, `SPEICHER_LESEN`/`SPEICHER_SCHREIBEN`,
`DIAGNOSE_MODE`, `DIAGNOSE_AUFRECHT`, `DIAGNOSE_ENDE`, `DIAGNOSEPROTOKOLL_LESEN`/`_SETZEN`.

Conclusion: **flashing an instrument cluster is not "erase + write" over bare KWP2000**. It is an orchestration of
~15 jobs across two SGBDs (the application `KOMB87` and flash `FLASH`), with a table of time limits,
challenge-response authentication (symmetric and asymmetric), programming status verification
at 4 checkpoints, AIF/UIF fields, and a signature. All of this is SGBD logic
that cannot be "guessed" from raw bytes.

### 5.2. Throughput and Time (Estimate, Not Measurement)

* 500 kbit/s, a CAN frame with 8 data bytes + overhead fields and bit-stuffing ≈ 110–135 bits
  → ~3700–4500 frames/s one-way at ideal utilization.
* ISO-TP during a write operation: 6–7 payload bytes per consecutive frame, plus first frame,
  flow-control, and `STmin` pauses, plus ECU responses (`FLASH_SCHREIBEN_STATUS`).
  Realistically **5–25 KB/s** effective write throughput.
* For a ~256–260 KB image → roughly **from ~15 s (ideal) to 1–3 minutes** for data transfer alone,
  plus flash erase (tens of seconds), signature verification, and several RESETs. Total
  instrument cluster flashing time — **a few minutes**.
* Exact measured figures (KB/s, KOMBI flash time on E9x) were **not found** in open sources —
  this is a calculation-based estimate and is marked as unconfirmed.

### 5.3. Power Supply Conditions

* Charger vendor table (Clore Automotive, "OE-Specified Voltage Environment for
  Reprogramming"): **BMW — 14.2 V**, for lithium batteries **13.8 V**
  ([PDF](https://cloreautomotive.com/wp-content/uploads/2025/03/OE-Specified-Voltage-Reprogramming-2025.pdf)).
* BMW/ISTA/WinKFP practice (widely held requirement, **not confirmed** here by a primary
  document): ignition on, engine off, external power supply/charger
  connected, voltage maintained **at or above ~13.0–13.5 V** throughout the entire
  procedure, interruption of communication/power forbidden.
* Risk: interrupting instrument cluster flashing → "brick" (the platform has no stock recovery over OBD,
  other than re-entering the bootloader, which itself may be unavailable). This is the main argument
  against a DIY flash stack.

---

## 6. Recommended Architecture

Separate "read/actuation" and "flashing" — they have different costs of error.

**Layer 1 — transport (written by us, Python, ~400 lines):**

```
serial(115200, 8N1)                       # pyserial
  └── BmwFastCodec: build/parse telegram [0x80|len][TGT][SRC][data][sum8]
  └── AdapterProbe: cable probe (82 F1 F1 FE/FD/FB/FC)
  └── Kwp2000Session: W1..W5, P1..P4, NR78(0x78), echo, TesterPresent timer
  └── (optional) IsoTpSession for adapter-telegram CAN (00 03 02 ... 6F1 ...)
```

**Layer 2 — jobs:** a "job → request bytes" table extracted offline from SP-Daten
(`tools/sgbd_extract.py` from the neighboring project already does this) + response parsing. Covers
`IDENT`, `STATUS_*`, `STEUERN_*`, `FS_LESEN/FS_LOESCHEN`, `SPEICHER_LESEN`.

**Layer 3 — flashing:** implementing this completely ourselves is **not recommended**. Options:
a `.NET` sidecar (EdiabasLib/`EdiabasNet`) or a Windows host with EDIABAS/`api32.dll`; the Python side
communicates with it over JSON-RPC (this exact pattern is already implemented in ediabasx:
`ediabasx serve` + `EdiabasClient`). This gives a genuine BEST/2 interpreter, which means all
`FLASH_*`, `AUTHENTISIERUNG_*`, `AIF_*`, `U_PROG_LESEN` work "as BMW intended" without reverse engineering.

### 6.1. Comparison of Three Options

| Criterion | (a) Custom D-CAN+KWP2000 on pyserial | (b) EdiabasLib/EdiabasNet as transport | (c) Wrapper over EDIABAS/Tool32 |
|---|---|---|---|
| Language/platform | Python, cross-platform | .NET (pythonnet / sidecar) | Windows, 32-bit Python |
| License | custom | **GPL-3.0 → copylefts closed products** | EDIABAS — proprietary BMW, distributed unofficially |
| D-CAN transport | sufficient if the cable is "smart" | included (EDIC/custom/ENET/ELM) | included (via OBD32/EDIABAS) |
| KOMBI flashing | **almost impossible** without SGBD reverse engineering | realistic: BEST/2 interpreter executes `FLASH_*` | realistic: WinKFP/Tool32 "as designed by BMW" |
| Brick risk | high | medium | minimal |
| Effort | 400 lines to read; months to flash | days to integrate | days to integrate, but Windows-only |
| Debugging | full control (can log every byte) | IFH traces available | EDIABAS traces available |

**Verdict:**
1. **Now — (a)** for reading and actuation: it is fast, safe, and already verified on live
   data (the neighboring project reads DME with request `30 0A 01`). The transport layer from (a) is needed in any
   case — it doubles as a logger/sniffer and a "second opinion" during debugging.
2. **For flashing — (b) or (c)**, hidden behind a `FlashEngine` interface. If the product is
   open-source/internal — (b) (cross-platform, modern, ready-made JSON-RPC pattern exists).
   If the product is closed-source and Windows is acceptable — (c) via `pydiabas`/`api32.dll` (EDIABAS licensing
   risks remain on the user's side).
3. **(a)-only for flashing** should only be chosen if you are ready for long reverse engineering
   (`FLASH_PARAMETER_*`, authentication, signature) and have a hardware programmer for recovery.

---

## 7. What Is Confirmed and What Is Not

**Confirmed by code/docs:** BMW-FAST format and checksum; ID `0x6F1`, response formula
`0x600|ECU address`, extended addressing; concept `0x0110` = D-CAN with UART 115200 8N1; presence of a
command protocol on the "smart" cable (probe `82 F1 F1 ..`) and adapter-telegram byte formats
(telType 0x00/0x01/0x02/0x03); tester-present as an SGBD parameter; P1–P4/W1–W5 timings and NR78;
USB-UART chipsets in cables and the 1 ms latency requirement; full list of flash jobs and call
sequence from `10flash.prg` + `080100HKOML2.ipo`; API signatures `apiJob/apiJobData/apiInitExt/apiSetConfig`;
32-bit Python requirement for `pydiabas`.

**Unconfirmed / open:** specific MCU model inside the K+DCAN cable; presence and values of a
functional CAN ID (`0x6F0`/`0x7DF`) for BMW D-CAN; diagnostic address `A` for KOMB87
(taken from the SGBD address table `ECU_ADR_*` or set by the application via `SetEcuAdr` — must be
read from your SP-Daten); measured throughput/flash time; exact
diagnostic frame routing scheme by the gateway between D-CAN and K-CAN; Tool32 command-line batch mode.

---

## 8. Links

* EdiabasLib — <https://github.com/uholeschak/ediabaslib> (C#, GPL-3.0)
  * [EdInterfaceObd.cs](https://github.com/uholeschak/ediabaslib/blob/master/EdiabasLib/EdiabasLib/EdInterfaceObd.cs) ·
    [EdInterfaceEdic.cs](https://github.com/uholeschak/ediabaslib/blob/master/EdiabasLib/EdiabasLib/EdInterfaceEdic.cs) ·
    [EdCustomAdapterCommon.cs](https://github.com/uholeschak/ediabaslib/blob/master/EdiabasLib/EdiabasLib/EdCustomAdapterCommon.cs) ·
    [EdElmInterface.cs](https://github.com/uholeschak/ediabaslib/blob/master/EdiabasLib/EdiabasLib/EdElmInterface.cs) ·
    [EdInterfaceBase.cs](https://github.com/uholeschak/ediabaslib/blob/master/EdiabasLib/EdiabasLib/EdInterfaceBase.cs)
  * [docs/AdapterTypes.md](https://github.com/uholeschak/ediabaslib/blob/master/docs/AdapterTypes.md) ·
    [docs/EdiabasLib.config_file.md](https://github.com/uholeschak/ediabaslib/blob/master/docs/EdiabasLib.config_file.md)
  * test D-CAN SGBD: `EdiabasLib/Test/Ecu/d60m47a0_dcan.prg` (in the repository)
* ediabasx — <https://github.com/emdzej/ediabasx> (TypeScript, license NOASSERTION)
  * [SerialInterface.ts](https://github.com/emdzej/ediabasx/blob/main/packages/interface-serial/src/SerialInterface.ts) ·
    [kdcan/telegram.ts](https://github.com/emdzej/ediabasx/blob/main/packages/interface-serial/src/kdcan/telegram.ts) ·
    [kdcan/adapterInfo.ts](https://github.com/emdzej/ediabasx/blob/main/packages/interface-serial/src/kdcan/adapterInfo.ts) ·
    [kdcan/adapterTransport.ts](https://github.com/emdzej/ediabasx/blob/main/packages/interface-serial/src/kdcan/adapterTransport.ts) ·
    [kdcan/kwp2000.ts](https://github.com/emdzej/ediabasx/blob/main/packages/interface-serial/src/kdcan/kwp2000.ts) ·
    [kdcan/dcan.ts](https://github.com/emdzej/ediabasx/blob/main/packages/interface-serial/src/kdcan/dcan.ts) ·
    [kdcan/constants.ts](https://github.com/emdzej/ediabasx/blob/main/packages/interface-serial/src/kdcan/constants.ts) ·
    [ediabas/config-schema.ts](https://github.com/emdzej/ediabasx/blob/main/packages/ediabas/src/config-schema.ts)
  * `docs/interfaces/obd32-protocols.md`, `reference/*.c` (decompiled `api32.dll`, `OBD32.dll`, `ebas32.dll`)
* pydiabas — <https://github.com/BembelBytes/pydiabas> · PyPI <https://pypi.org/project/pydiabas/> (Python, MIT)
* garagediag — <https://github.com/tooming/garagediag> (Python; `ds2_diag.py`, `kline_obd.py`, `isotp.py`)
* QFLASH21 — <https://github.com/batko15/QFLASH21> (TS/Web Serial, KWP2000 flash, chipset table)
* node-bmw-client — <https://github.com/kmalinich/node-bmw-client> (JS, MIT)
* open-can-controller — <https://github.com/ilicmiljan/open-can-controller> (CAN controller for E9X instrument clusters)
* python-can-isotp — <https://github.com/pylessard/python-can-isotp> (MIT) · python-udsoncan — <https://github.com/pylessard/python-udsoncan> (MIT) · python-can — <https://pypi.org/project/python-can/> · pyserial — <https://github.com/pyserial/pyserial>
* OpenJ2534 — <https://github.com/jakka351/OpenJ2534>
* EDIABAS API Function Primer (mirror) — <http://obdrus.ru/f/apiref.pdf>
* BEST/2 user guide (mirror) — <http://obdrus.ru/d/787731/d/bestuser.pdf>
* BMW Standard Tools / Tool32 docs — <https://git.0x45.cz/em/bmw-advanced-tools>
* K+DCAN vendor — [APN_Connection_Stability.pdf](https://www.one-stop-electronics.com/wp-content/uploads/2023/05/APN_Connection_Stability.pdf)
* Cable teardown/warning — <http://www.auto-diagnosis.org/warning-for-bad-kdcan-cable/>
* Pin 7/8 switch — <http://blog.uobdii.com/kdcan-cable-with-switch-pin-78-good-or-not/>
* Cable FT232 EEPROM settings — <https://www.e46fanatics.com/threads/ft232-eeprom-settings-k-d-can-cables.1097604/>
* Reprogramming voltage requirements — [Clore Automotive](https://cloreautomotive.com/wp-content/uploads/2025/03/OE-Specified-Voltage-Reprogramming-2025.pdf)
* Local project artifacts: `прошивки приборок/10flash.prg`, `прошивки приборок/080100HKOML2.ipo`,
  `прошивки приборок/KOMB87_JOBS.md`, `bmw-e90-can-display/docs/diag-jobs.md`,
  `BimmerDaten/decoderPrg.py`
