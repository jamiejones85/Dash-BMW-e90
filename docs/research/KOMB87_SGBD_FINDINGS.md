# `komb87.prg`: What We Extracted

Results of analyzing the KOMBI instrument cluster SGBD (`KOMB87`) from the supplied files.
All data is reproducible: the commands are listed at the end of each section.

---

## 1. Files Received

| Path | Date | Size | MD5 | Version |
|---|---|---|---|---|
| `/Volumes/Новый том/BMW SP-Daten 69.0/E89/ecu/KOMB87.prg` | 13.10.2021 | 1 282 130 | `3356dc76…` | **primary** |
| `/Volumes/Новый том 1/BMW/Rheingold/Ecu/komb87.prg` | 12.05.2020 | 1 282 130 | `3356dc76…` | **identical** |
| `/Volumes/Новый том/BMW Standard Tools/EDIABAS/ECU_20241128_215934/KOMB87.prg` | 13.11.2019 | 829 559 | `b4bdee82…` | separate |
| `/Volumes/Новый том/BimmerGeeks Standard Tools/EDIABAS/ECU/KOMB87.prg` | 07.09.2016 | 821 780 | `8011056f…` | separate |

In total, **three distinct versions**. Copies are stored in
`прошивки приборок/SGBD/` with descriptive names; disassembled jobs are in
`прошивки приборок/SGBD/disasm/`.

New tool: `прошивки приборок/tools/sgbd_disasm.py` — a disassembler for
BEST/1 jobs with addresses and resolved branch targets, plus a dump of
decrypted bytes for a given range.

```bash
python3 tools/sgbd_disasm.py SGBD/KOMB87_spdaten69.prg --list
python3 tools/sgbd_disasm.py SGBD/KOMB87_spdaten69.prg --job SPEICHER_LESEN
python3 tools/sgbd_disasm.py SGBD/KOMB87_spdaten69.prg --raw 0x1B274,0x1B3FF
```

## 2. Metadata of the Primary Version

```
BIP:            07.01.00
Revision:       5.2
Author:         Eurospace EI-42 Kugelmann, Eurospace EI-42 Kuppe, Bertrandt EI-…
Last modified:  Wed Nov 20 10:37:09 2013
Jobs:           140
Tables:         33
```

---

## 3. Service and Routine ID Map — Key Result

Jobs and their official comments (this is BMW documentation, not our inference):

| Job | KWP2000 Service | ID / routine | Telegram fragment |
|---|---|---|---|
| `SPEICHER_LESEN` | **`$23` ReadMemoryByAddress** | — | `86 FF F1 23 …` |
| `SPEICHER_SCHREIBEN` | **`$3D` WriteMemoryByAddress** | — | `80 FF F1 …` (variable length) |
| `AUTHENTISIERUNG_ZUFALLSZAHL_LESEN` | `$31` StartRoutineByLocalIdentifier | **`$07` RequestForAuthentication** | `83 FF F1 31 07 00` |
| `AUTHENTISIERUNG_START` | `$31` | **`$08` ReleaseAuthentication** | key is passed in `BINAER_BUFFER` |
| `FLASH_SIGNATUR_PRUEFEN` | `$31` | **`$09` CheckSignature** | `83 FF F1 31 09 02` |
| `FLASH_PROGRAMMIER_STATUS_LESEN` | `$31` | **`$0A`** | `82 FF F1 31 0A` |
| `FLASH_LOESCHEN` | `$31` | **`$02` ClearMemory** | `89 FF F1 31 02 00 00 00 06 00 00 00` |
| `FLASH_SCHREIBEN_ADRESSE` | **`$34` RequestDownload** | — | `89 FF F1 34 00 00 00 06 00 00 00 00` |
| `FLASH_SCHREIBEN` | **`$36` TransferData** | — | telegram is assembled from data |
| `FLASH_ZEITEN_LESEN` | `$22` ReadDataByCommonIdentifier | **ID `0x2501`** | `83 FF F1 22 25 01` |
| `FLASH_BLOCKLAENGE_LESEN` | `$22` | **ID `0x2506`** | `83 FF F1 22 25 06` |

`AUTHENTISIERUNG_START` — argument `BINAER_BUFFER`, the comment explicitly states:
*"Byte 21,…. : **Schluesseldaten**"* (key data), *"Byte 4 :
Authentisierungszeit in Sekunden"*.

`FLASH_LOESCHEN` — argument `BINAER_BUFFER` with a fully documented
layout (see § 7).

---

## 4. `SPEICHERSEGMENT` — Numeric Memory Segment Codes

This is what is needed to read the protected area via `SPEICHER_LESEN`.

| `SEG_BYTE` | Name | Meaning |
|---|---|---|
| `0x00` | `LAR` | linearAdressRange |
| `0x01` | `ROMI` | ROM/EPROM, internal |
| `0x02` | `ROMX` | ROM/EPROM, external |
| `0x03` | `NVRAM` | NV-RAM (characteristics, DTC memory) |
| `0x04` | `RAMIS` | RAM internal (short MOV) |
| `0x05` | `RAMXX` | RAM external (x data MOV) |
| **`0x06`** | **`FLASH`** | **Flash EPROM, internal** |
| `0x07` | `UIFM` | User Info Field Memory |
| `0x08` | `VODM` | Vehicle Order Data Memory |
| **`0x09`** | **`FLASHX`** | **Flash EPROM, external** |
| `0x0B` | `RAMIL` | RAM internal (long MOV / registers) |
| `0xFF` | `???` | unknown segment |

The job `SPEICHER_LESEN(SEGMENT, ADRESSE, ANZAHL)` takes the segment **name**
(as a string), looks up `SEG_BYTE` itself via `tabget`, and validates `ADRESSE`
in the range `0x000000–0xFFFFFF`, and `ANZAHL` in 1…254.

**Practical takeaway for H1:** to read `0xFFC000–0xFFFFFF`, call
`SPEICHER_LESEN` with `SEGMENT = "FLASH"` (code `0x06`), `ADRESSE =
0xFFC000`, `ANZAHL = 254`, in a loop.

**Symmetrically for writing:** `SPEICHER_SCHREIBEN` is `$3D`
WriteMemoryByAddress with the same arguments (`SEGMENT`, `ADRESSE`, `ANZAHL`,
data), and it is **not part** of the "Firmware/Flash" group with challenge-response.
If the ECU allows `$3D` in the `FLASH` segment, the problem is solved without any
exploit at all. Test on a donor cluster and at a known-harmless address —
for example, inside NVRAM — before trying FLASH.

---

## 5. `AUTHENTISIERUNG` — The ECU Reports the Mode Itself

Table `AUTHENTISIERUNG` in the SGBD:

| `AUTH_NR` | Text |
|---|---|
| `0x01` | `Simple` |
| `0x02` | `Symetrisch` |
| `0x03` | `Asymetrisch` |
| `0xFF` | `Keine` |

At the end of `AUTHENTISIERUNG_ZUFALLSZAHL_LESEN`, the code executes
`tabseek "AUTH_NR"` → `ergs "AUTHENTISIERUNG", S1`, meaning it **decodes
the byte returned by the ECU into the mode text**.

**This is an important practical fact:** the authentication mode does not need
to be guessed — `$31 $07` returns both the random number and the **authentication
type**. A single request on a live cluster settles which of
`Simple`/`Symetrisch`/`Asymmetrisch` is used.

---

## 6. Two Independent Signature Ranges: PAF and DAF — Rationale for H2

Table `PROGRAMMIERSTATUS` in the SGBD:

| `SB` | Text |
|---|---|
| `0x01` | Normalbetrieb |
| `0x03` | Speicher gelöscht |
| **`0x05`** | **Signaturprüfung PAF nicht durchgeführt** |
| **`0x06`** | **Signaturprüfung DAF nicht durchgeführt** |
| `0x07` | Programmprogrammiersitzung aktiv |
| `0x08` | Datenprogrammiersitzung aktiv |
| `0x0C` | Programm nicht vorhanden oder nicht vollständig |
| `0x0F` | Daten nicht vorhanden oder nicht vollständig |

The same set is repeated in the `RESULTCOMMENT` of the `FLASH_LOESCHEN` job
("5 = Signaturpruefung PAF nicht durchgefuehrt").

**PAF** = Programm-Austausch-Datei, **DAF** = Daten-Austausch-Datei. That means
there are **two** signatures, and they are separate — just like in MS45 (`Daten;64` /
`Programm;64`, see § 10.1 of the main plan). The `FLASH_SIGNATUR_PRUEFEN` job
takes the argument `BEREICH` with values **`'Programm'`** and **`'Daten'`**,
and sends `02` in the telegram (for one of them; branching analysis is in
`SGBD/disasm/FLASH_SIGNATUR_PRUEFEN.txt`).

This strengthens **H2** (the "uncovered range" attack): if there are multiple
checked ranges defined by a table, the question "is the table covered by the
signature" becomes critical. Both ranges must be checked separately, and it must
be determined separately what remains outside them.

---

## 7. `BINAER_BUFFER` Payload Format (from Job Comments)

Documented directly in the SGBD for `FLASH_LOESCHEN` and `AUTHENTISIERUNG_START`:

```
Byte 0           : Datentyp (1:Daten, 2:Maskendaten)
Byte 1           : (unbenutzt) Wortbreite (1:Byte, 2:Word, 3:DWord)
Byte 2           : (unbenutzt) Byteordnung (0:LSB zuerst, 1:MSB zuerst)
Byte 3           : Adressierung (0: freie Adressierung, 1: Blockadressierung)
Byte 4           : Loeschzeit / Authentisierungszeit in Sekunden
Byte 5,6         : WordParameter 1 (low/high)
Byte 7,8         : WordParameter 2 (low/high)
Byte 9,10,11,12  : Maske (linksbuendig)
Byte 13,14       : Anzahl Bytedaten (low/high)
Byte 15,16       : Anzahl Wortdaten (low/high)
Byte 17,18,19,20 : Wortadresse (low/highbyte, low/highword)
Byte 21,....     : Flashdaten  /  Schluesseldaten
Byte 21+Anzahl   : ETX (0x03)
```

**Important:** the SGBD itself builds the telegram — the application does not need
to know the byte packing if it invokes the job via EDIABAS/`api32`/`ediabasx`. This
is an argument for not writing a custom transport at the first stage (H1), and
simply calling `SPEICHER_LESEN`.

---

## 8. Diagnostic Concept: D-CAN

Tables `KONZEPT_TABELLE` and `SG_DIAGNOSEKONZEPT`:

| `NR` | Concept |
|---|---|
| **`0x10`** | **D-CAN** |
| `0x0F` | BMW-FAST |
| `0x0D` | KWP2000* |
| `0x0C` | KWP2000 |
| `0x06` | DS2 |

`SG_DIAGNOSEKONZEPT` assigns rank 1 to **BMW-FAST** — meaning that for KOMBI the
primary concept is BMW-FAST, while D-CAN is available as `0x10`. This matches the
conclusion of § 7 of the plan: on E9x after 2007 the physical layer is D-CAN, while
the framing is BMW-FAST. Concept selection is handled by the
`DIAGNOSEPROTOKOLL_LESEN` / `DIAGNOSEPROTOKOLL_SETZEN` jobs.

---

## 9. What Is **Not** in the SGBD: Key Material

Searching the decrypted contents of `KOMB87.prg` (1.28 MB) for the keywords
`key`, `schluess`, `pabd`, `auth`, `signat`, `passw`, `rsa`, `md5`,
`secret`, `test` yielded only:

* job names and error codes (`ERROR_AUTHENTICATION`,
  `ERROR_SG_AUTHENTISIERUNG`, **`ERROR_TESTER_SERIAL_NR`**,
  `ERROR_FLASH_SIGNATURE_CHECK`);
* timings (`FLASH_AUTHENTISIERZEIT`, `FLASH_SIGNATURTESTZEIT`);
* `KEY1…KEY3`, `KEY10_KEY15` — these are **CBS** service interval keys, not cryptography.

**No `RSA`/`MD5`/`PABD` and no key blobs.** Scanning the entire file for
64-byte windows with high entropy and low printability produced no candidates.

Meanwhile, the `.ipo` (flashing script) contains the lines:

```
, AUTHENTISIERUNG_START ( SG-Schluessel ...)     ← "ECU key" is passed to the job
Authentisierungsart :
Key  : 
Schluessellaenge   
PABD-SG_AUTHENTISIERUNG
PABD-TestSchluesselAuthentisierung
```

**Conclusion:** the SGBD is transport and protocol; it does **not** contain the
secret. The key material (or its derivation algorithm) comes from the caller —
that is, from `.ipo`/WinKFP/ISTA — and for the `Symetrisch` mode it must be
recoverable. For the `Asymmetrisch` mode, BMW holds the private key, leaving only
a bypass.

`ERROR_TESTER_SERIAL_NR` is indirect confirmation that the **tester serial number**
participates in the scheme, just as in the documented MS45 scheme
(`MD5(userID ‖ serialNumber ‖ seed)`).

**Next step for this branch:** decode `.ipo` (CABI format, not BEST/1 —
`decoderPrg.py` does not handle it, see § 4.5 of the plan) and find where
`SG-Schluessel` comes from and what `PABD-TestSchluesselAuthentisierung` is.

---

## 10. What This Changes in the Plan

| Was | Now |
|---|---|
| "Obtain `komb87.prg`" — item 1 on the critical list | **done**; item closed |
| "Segment codes for `SPEICHER_*` are unknown" | obtained: `FLASH = 0x06`, `FLASHX = 0x09`, `LAR = 0x00` |
| "Routine IDs for `NG_*` are unknown" | obtained: `$31` → `02` ClearMemory, `07` RequestForAuthentication, `08` ReleaseAuthentication, `09` CheckSignature, `0A` status |
| Authentication mode `SMA/SMB/SMC` — unclear | **the ECU reports the mode itself** in response to `$31 $07` |
| Signature — "one for everything" | **two separate ones: PAF (Programm) and DAF (Daten)** → H2 is strengthened |
| Look for the key in the SGBD | **not in the SGBD** (verified); branch leads to `.ipo` |

Summary: **H1 moves from "needs investigation" to "ready to execute"** —
the segment, address, and job are known; it only remains to invoke it. H2 is
confirmed structurally (two signatures). H4/H6 require an `.ipo` decoder.
