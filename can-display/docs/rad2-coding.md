# RAD2 Radio: Why It Won't Code Over D-CAN

This topic is adjacent to the main project — it is about coding the head unit,
not about our device. It lives in this repository because it was gathered with
the same tools and from the same data.

**Module:** BMW Radio Professional CD, `6512 9258170-01`, `BMWRCD 202-35`,
Bluetooth, Czech Republic, 04/2011. Car: E90 318i 2011 LCI.

**Symptom:** `SG_CODIEREN` and even `CODIERDATEN_LESEN` in NCS Expert fail with
"CABD error! see `CABI.ERR und ERROR.LOG`". It is commonly believed the unit
can only be coded over ICOM.

---

## ⚠️ Correction: The Cause of the Error Is Different

The original diagnosis in this document — "CABD cannot find `RAD2.C34`" —
**was wrong**. The actual error text obtained later:

```
COAPI-2020: SG antwortet nicht
IFH-0009: SG nicht angeschlossen oder meldet sich nicht   RAD2
```

`SG antwortet nicht` — "control unit does not respond". `IFH-0009` — an
EDIABAS interface handler error meaning no response came back from the module
at all.

So this is a **communication failure, not a data-parsing failure**. The
"Error in CABD" line is just an NCS Expert wrapper; the real cause is printed
underneath it. This also explains why `CABI.ERR` could not be found: CABD
never got as far as assembling data and never generated its own error.

The `RAD22.C34` family identification below remains valid and will come in
handy once communication works — it just wasn't the cause of this error.

### Working Hypothesis

The head unit on the E90 sits on **K-CAN**, not on the diagnostic D-CAN, and
is accessed **through a gateway**. In the SGBD directory next to `RAD2.prg`
sits **`RAD2_GW.prg`** — the `GW` suffix almost certainly indicates the
gateway-routed variant.

NCS Expert used `RAD2.PRG`. If the direct variant addresses the module in a
way that only works inside K-CAN, while `_GW` goes through the gateway, that
is exactly the difference that explains "works over ICOM, doesn't work over
D-CAN."

**Unverified** — requires testing on the car.

### Verification Procedure

1. **Confirm the interface is alive at all.** In Tool32, load `KOMB87.prg` and
   run `IDENT`. If it responds, the cable and EDIABAS are fine and the problem
   is specifically with RAD2.
2. **Try `RAD2_GW.prg`** in Tool32, same `IDENT` job. If it responds where
   `RAD2.prg` is silent, the hypothesis is confirmed, and from there it is
   just a matter of pointing the NCS Expert profile to this SGBD.
3. If both are silent, the radio is unreachable over D-CAN in your setup, and
   ICOM remains the only path.

Tool32 is more convenient than NCS Expert here because you select the SGBD
manually instead of getting it from a profile.

Make sure the ignition is on and the radio is awake — a prerequisite for all
three steps.

---

## Coding Data Family Identification

**The module belongs to the `RAD22` data family, not `RAD2`.**

An `FSW_PSW` trace pulled via ICOM was run through a coding-data parser and
matched against all 339 `.Cxx` files for the E89 chassis:

| Data file | Match with trace |
|---|---|
| **`RAD22.C34`** | **81.4 %** |
| `RAD22.C32` | 73.5 % |
| `RAD22.C31` | 62.8 % |
| `RAD22.C33` | 61.9 % |
| `RAD22.C20` | 43.4 % |
| `RAD2.C03/04/50/51` | **below threshold, did not make candidates** |

Out of 113 lines in the trace, 92 matched `RAD22.C34` by parameter name; the
remaining 21 are not parameters but their values (`E90_HIFI`, `E81_TOP_HIFI`,
and similar), which appear on separate lines in the trace.

In other words: **this is `RAD22` with coding index 34.**

### Why CABD, Then

Coding data files are named `<family>.C<index>`. The directory contains:

```
RAD2.C03   RAD2.C04   RAD2.C50   RAD2.C51
RAD22.C20  RAD22.C31  RAD22.C32  RAD22.C33  RAD22.C34
```

**`RAD2.C34` does not exist.** If NCS Expert picks the `RAD2` family for this
module (from the profile or from the SGBD name — `RAD2.prg` exists in the
directory, while `RAD22.prg` does not), then at index 34 it looks for a
nonexistent file. CABD cannot build the data and fails.

### Why It's Not About the Cable

**ICOM vs. K+DCAN is a transport difference, not a coding-logic difference.**
NCS Expert runs through EDIABAS, which supports both interfaces. If the issue
were hardware, the error would be a communication error: no response, timeout.

The decisive argument: `CODIERDATEN_LESEN` fails too. Reading is harmless and
the module does not forbid it. So it is not the module rejecting it, it is
data parsing failing **on the PC**, before any exchange with the car. CABD
is a PC component.

ICOM "works" because ISTA-P brings its own data and selects the right family
automatically.

---

## What to Check on the Car

1. **Read `CABI.ERR` and `ERROR.LOG`.** The message points directly to them,
   and they usually name the specific missing file. That confirms or refutes
   the diagnosis in a minute.
2. **Read the module's coding index** — job `C_CI_LESEN` via Tool32.
   Read-only, no risk. Expected value is 34.
3. **Check which SP-Daten version NCS Expert sees.** Both 67.1 and 69.0 are on
   disk; `RAD22.C34` was found in 69.0.

If `C_CI_LESEN` returns 34 while NCS Expert looks for `RAD2.C34`, the
diagnosis is confirmed and the issue reduces to pointing it to the `RAD22`
family.

---

## Breakdown of Coding Indices

Indices progress in order of increasing functionality. Below is what each
successive index adds relative to the previous one.

| Index | Options | What is added |
|---|---|---|
| `RAD2.C03` | 55 | base set |
| `RAD2.C04` | 57 | `M_GROUP`, `USB_RAD2` |
| `RAD2.C50` | 75 | gongs, `COUNTRYCODE_RADIO_2`, mixing concept |
| `RAD2.C51` | 81 | `MCA`, `BASS_MSA`, navigation levels |
| `RAD22.C20` | 70 | audio routing, limiters, `AUX_RAD22` |
| `RAD22.C31` | 83 | **INBOX group**: Bluetooth, voice recognition, `DAB_INBOX`, microphone |
| `RAD22.C32` | 86 | `SECOND_USB`, `RAD22_MDRIVE`, parameters with `_32` suffix |
| `RAD22.C33` | 83 | variant of C32 with `_B` suffix instead of `_32` |
| **`RAD22.C34`** | **94** | `DAB_STANDARD_RAD` (DAB+), `CALL_WAITING_INBOX`, `FADER`, `COLORSWITCH_E84` |

Quick membership indicators:

| Parameter | Appears in |
|---|---|
| `BT_MODUL_INBOX_ON_OFF`, `MICROPHONE_INBOX`, `DAB_INBOX` | C31, C32, C33, C34 |
| `SECOND_USB` | C32, C34 |
| `DAB_STANDARD_RAD`, `CALL_WAITING_INBOX`, `COLORSWITCH_E84` | **C34 only** |

Your trace contains `DAB_STANDARD_RAD = dab_plus`, `CALL_WAITING_INBOX`, and
`SECOND_USB` — so it is unambiguously **C34**, the latest index available.
That matches the 04/2011 manufacture date.

---

## Displaying Custom Parameters on the Radio Screen

The answer is the same as for the instrument cluster: **the radio only shows
what its firmware knows how to show**, and coding merely selects from a fixed
set. Showing our values there — ATF temperature, intake temperature — is not
possible without modifying the firmware.

Factory items (average consumption, ambient temperature) are enabled via
coding. Candidates visible in your trace:

| Parameter | Current value |
|---|---|
| `CAR_COMP_ACTIVE` | `aktiv` |
| `V_INFO_RAD2` | `nicht_aktiv` |
| `MY_INFO_RAD2_20` | `nicht_aktiv` |

What exactly sits behind them needs to be checked in the function
descriptions; parameter names in SWT dictionaries are given without detailed
explanations.

**Caution:** `20.00`-like parameters and anything that changes levels and
limiters are writes to the module. Reading is safe, writing is not — and you
already have a working path via ICOM.

---

## How to Reproduce the Analysis

```bash
cd ~/Work/Develop/BMW/BimmerDaten
python3 - <<'EOF'
import sys; sys.path.insert(0,'.')
from daten_parser import parse_trc, detect_module_from_trc
D = ".../BMW SP-Daten 69.0/E89/daten"
trc = parse_trc("path/to/FSW_PSW.TRC")
for f, r in detect_module_from_trc(set(trc.keys()), D, ""):
    print(f, f"{r*100:.1f}%")
EOF
```

The parser emits noise on stderr for some unrelated files — this does not
affect anything; output is taken from stdout.

Name dictionaries: `SWTFSW03.dat` (functions) and `SWTPSW03.dat` (values) in
the same `daten` directory.
