# Bootloader, Authentication, and Signature Verification in BMW KOMBI PL2 (MB90F395HA)
## Open-Source Technical Report + Original Analysis of Primary Artifacts

**Scope:** BMW KOMBI on the PL2 platform (HKOML2 / DKOML2 / BKOML2 / KOMBL2), Fujitsu/Spansion **MB90F395HA** MCU (F2MC-16LX, 16-bit, 512 KB internal Flash `0xF80000–0xFFFFFF`, 30 KB RAM), diagnostic SGBD `KOMB87.prg`, script `08FLASH 8.01`.

**Confidence legend (used throughout this document):**

| Marker | Meaning |
|---|---|
| ✅ **CONFIRMED** | Primary public source (datasheet, official application note, project documentation, source code) or multiple independent sources |
| ⚠️ **CLAIMED** | Single forum post / secondary source, without independent verification |
| 🔶 **OUR ANALYSIS** | Original analysis of primary artifacts in the working folder (`.0pa`, `.0ba`, `.ipo`). **Not publicly published** |
| ❌ **NOT FOUND** | No public data could be found |

**Important methodological note.** Some questions in the problem statement conflate two different microcontroller families. The distinction is fundamental and is addressed in §1.7.

---

## 0. Executive Summary (TL;DR)

1. **BMW's "Authentisierung + Signaturprüfung" scheme is a unified EDIABAS protocol using identical job names across different ECUs.** For BMW **MS45** (E46/E60/E65 DME), this scheme has been completely reverse-engineered publicly, and the **private signing keys are published** in an open-source GPL project. This is the closest public analog to our task. ✅
2. **A publicly demonstrated attack class on BMW is "replacing/patching the bootloader itself"**: flash a patched BTLD that skips signature verification, then flash modified firmware, then restore the original BTLD. For the F/G series, this has been packaged into a step-by-step procedure with a library of patched BTLDs. ✅
3. **A second publicly analyzed class is "the table of verified address ranges is not itself covered by the signature"** (the MSD80/MSD81 exploit, used by all commercial N54 flashers: MHD, COBB, OpenFlash). ✅
4. **Specifically for BMW KOMBI (PL2), no public exploits, signature bypasses, leaked keys, or bootloader dumps were found.** ❌
5. **However, we already have what people normally search for: the bootloader file.** `H01028K_0102FH.0ba` is a standard "Austausch-Datei Programm" **BSU** image (bootloader + flash routines), and it ships natively in SP-Daten. 🔶
6. The only publicly confirmed BSL entry scheme using byte `0x00` / response `0xC5` belongs to **Infineon C167**, **not** F2MC-16LX. No such published protocol exists for MB90F395HA. ✅/❌

---

## 1. Question 1. Bootloader / Flash Monitor in BMW KOMBI and in F2MC-16LX (MB90F395 / MB90390)

### 1.1. What Is Documented and Confirmed for F2MC-16LX

| Document | Contents | Link |
|---|---|---|
| **F2MC-16LX Flash Programming Manual (Programming Specifications v02.00)** — Infineon/Cypress | Official F2MC-16LX Flash programming specification: commands, modes, procedures | [PDF](https://www.infineon.com/dgdl/Infineon-F2MC-16LX_Flash_Programming_Manual-Programming+Specifications-v02_00-EN.pdf?fileId=8ac78c8c7d0d8da4017d0f66d5f1561f) |
| **Fujitsu PCW16e.pdf** — table *"Pins Used for Fujitsu-standard Serial On-board Programming"* | Summary table: for each device — `SIN`/`SOT` pins and **control pin levels for entering serial programming mode** | [PDF](http://www.fujitsu.com/downloads/MICRO/fma/pdfmcu/PCW16e.pdf) |
| Analogous table for FR60/MB91470 | Same "Fujitsu-standard serial on-board programming" table format | [PDF](https://www.newweb-qa2.infineon.com/assets/row/public/documents/30/57/Infineon-FR60_MB91470_480_Series_HARDWARE_MANUAL-AdditionalTechnicalInformation-EN.pdf) |
| **F2MC-16LX Flash programming application note** (Cypress/Infineon) | Application-level description of procedures | [PDF](http://www.cypress.com/file/249676/download) |
| **Fujitsu AN07-00142-1** (Japanese) | Flash programming application note | [PDF](http://edevice.fujitsu.com/jp/aplnote/ja-pdf/AN07-00142-1.pdf) |
| **MB90F395HA datasheet** (MB90390 series) | Pinout, modes, memory map | [alldatasheet](https://www.alldatasheet.com/html-pdf/304605/FUJITSU/MB90F395HA/3630/12/MB90F395HA.html), [MB90390 Series](https://www.alldatasheet.net/html-pdf/304605/FUJITSU/MB90F395HA/903/3/MB90F395HA.html) |
| **F2MC-16LX: How to use well the sector protecting function** — Infineon Knowledge Base | **Flash sector protection function** — the key mechanism for protecting the bootloader from erasure | [KB article](https://community.infineon.com/t5/Knowledge-Base-Articles/F2MC-16LX-How-to-use-well-the-sector-protecting-function/ta-p/259172) |
| F2MC-16LX Hardware Manual, "Serial Programming" section | Wiring diagram for serial programming | [Manualslib, p. 388](https://www.manualslib.com/manual/1324403/Fujitsu-F2mc-16lx.html?page=388) |

✅ **CONFIRMED:** F2MC-16LX has a standard **"Fujitsu standard serial on-board programming"** mode, which the MCU enters based on specific control pin levels, communicating over `SIN`/`SOT` (UART-like). Programming is performed by an **external Fujitsu programmer** — Cypress/Fujitsu documentation mentions models **AF220 / AF210 / AF120 / AF110 / AF200** ✅ ([source](http://www.cypress.com/file/246566/download)).

### 1.2. About MD0/MD1/MD2 and SIN0/SOT0 Pins

- ✅ **CONFIRMED:** the summary table "Pins Used for Fujitsu-standard Serial On-board Programming" does contain columns with **pin levels**; for example, for MB90F952 a search snippet shows `P83/SIN1 | P86/SOT1 | P83=L,P84=L*1`. Thus, **on a number of F2MC-16LX devices, mode entry is set not by the "canonical" MD0/MD1/MD2 pins, but by general-purpose ports** (P8x). This is an important clarification: **one cannot assume that MB90F395HA necessarily enters programming mode specifically via MD0/MD1/MD2** — the exact details must be taken from the Hardware Manual for MB90F395HA itself.
- ✅ **CONFIRMED:** the data lines are `SIN`/`SOT` (for the family of interest, `SIN0`/`SOT0`).
- ❌ **NOT FOUND:** a public document **explicitly specifying the MD0/MD1/MD2 pin levels specifically for MB90F395HA / MB90390**. Fujitsu/Infineon application notes on this topic exist, but **are only available as PDFs, and the toolset in this session cannot read PDFs** (see "Method limitations" at the end). This is a verifiable, closable task for the parent agent: download `PCW16e.pdf` and the MB90390 Hardware Manual, find the `MB90F395` row in the table, and record the pin levels.

### 1.3. About "Byte 0x00" and "0x0D" — A Critically Important Distinction

The problem statement mixes up two completely different MCUs:

**Infineon C167 (MS42/MS43/ME7.x, Bosch):** this MCU genuinely has a **mask-ROM Bootstrap Loader (BSL)**, and its entry protocol is published and documented. ✅ ([nfsx docs/bootmode.md](https://raw.githubusercontent.com/emdzej/nfsx/refs/heads/main/docs/bootmode.md)):

- Entry: pull the `BOOT` pin to logic `0` at reset → the MCU enters BSL and listens on `ASC0`.
- Format: **8N1**, host chooses the baud rate, BSL **auto-bauds**.
- Step 2: host sends **`0x00`** — this is the auto-baud reference byte: the bit pattern `0 00000000 1` (start + 8 zeros + stop) lets BSL measure exactly 9 bit periods.
- Step 3: MCU responds with an **identification byte**: `0xC5` on C167CR (MS42/MS43), `0xAA` on some C167 variants (ME7/Simos 3.x).
- Step 4: upload of **exactly 32 bytes** of primary bootloader (silicon limit), which then pulls in the secondary bootloader.
- Step 6: the "ready" byte is specific to the secondary bootloader: MiniMon — `0x01`/`0x03`, JMG blob — `0xC5`.
- From there — an arbitrary protocol defined by the secondary bootloader (for example, MiniMon's command set: `0x82 C_WRITE_WORD`, `0xCD C_READ_WORD`, `0x84 C_WRITE_BLOCK`, `0x85 C_READ_BLOCK`, `0x9F C_CALL_FUNCTION`, `0x33 C_GETCHECKSUM`; ACK `0xAA` / `0xEA`).

**Fujitsu F2MC-16LX (our MB90F395HA):**
- ❌ **NOT FOUND** anything similar: no published synchronization byte, no `0x0D` command, no "BSL" protocol with an identification byte. The claim about "special commands `0x00`/`0x0D`" for F2MC-16LX is **not supported by public sources**. It appears to be a carry-over of C167 facts onto F2MC.
- ⚠️ **CLAIMED (important negative finding):** on a specialist chip-tuning forum, our exact question was asked — *"can someone suggest a cheap tool to read MB90F395HA? I'm looking at Orange 5, but there are complaints it won't read it"* — and the only reply was: *"You could try **Fujitsu Flash Programmer** (or some other software) over UART"*. That is, **cheap universal programmers (Orange5) are not publicly confirmed for MB90F395HA**, and the recommended route is the official Fujitsu UART programmer. ([otomotiv-forum.com](https://otomotiv-forum.com/threads/mb90f395ha-chem-prochitat.101505/))

### 1.4. Where the KOMBI Bootloader Physically Lives — 🔶 OUR ANALYSIS (Not Publicly Published)

This is arguably the most valuable result of our local analysis, because it reframes the problem.

**Analysis of actual files from SP-Daten (E89 v69.0) in the working folder:**

| File | Covered Addresses | Size |
|---|---|---|
| `HKOML2/9280355A.0pa` | **Block 0:** `0xF80000–0xFB9FEF`; **Block 1:** `0xFBC000–0xFFBFEF` | 237,504 + 262,064 B |
| `DKOML2/9213308A.0pa` | **Block 0:** `0x000000–0x00EFEF`; **Block 1:** `0xF80000–0xFB9FEF`; **Block 2:** `0xFBC000–0xFFBFEF` | 61,424 + 237,504 + 232,400 B |
| **`DKOML2/H01028K_0102FH.0ba`** | **Block 1:** `0xF80000–0xF86A4F`; **Block 2:** `0xFFBF50–0xFFBFEF` | **25,120 B** + 160 B |

**Conclusions:**

1. 🔶 **The `.0ba` file is the bootloader (BSU) image itself.** Its header comments read: `;Austausch-Datei Programm`, `$REFERENZ 01028K0F130S H`, **`$BSU_REFERENZ_NEW 0102FH O`**, **`$BSUTIME 0x0005 G`**. `BSU` = base software update (bootloader); `BSU_REFERENZ_NEW 0102FH` is the reference of the new BSU. ✅/🔶
2. 🔶 **The bootloader resides at `0xF80000–0xF86A4F`** (~25 KB). This is the "protected area" that, per the problem statement, `.0pa` does not overwrite.
3. ❌ **HOWEVER: `.0pa` formally overlaps `0xF80000–0xFB9FEF`, i.e., its address range enters the bootloader region.** Yet the contents at `0xF80000` in `.0pa` and `.0ba` are **DIFFERENT**:
   - `.0pa`: `0102JU0F1C0S…`, at offset `0xF80043` — byte **`0x09`**;
   - `.0ba`: `01028K0F130S…`, at offset `0xF80043` — byte **`0x08`**.

   So `.0pa` is **not a copy of the bootloader**; in this address window `.0pa` contains its own (application) structure. Practical takeaway: **the decision about what gets written is made not by the file, but by the flash job** — it splits the image into "Datenblöcke" and writes them according to a list (the `.ipo` contains strings `Anzahl Datenbloecke`, `Block(`, `) Startadressse =`, `Gesamtanzahl Bytes=`). This must be verified against the block list, not the HEX file range.
4. 🔶 **Two regions are not written by EITHER file:**
   - **`0xFB9FF0–0xFBBFFF`** — 8,208 bytes;
   - **`0xFFBFF0–0xFFFFFF`** — 16,400 bytes.
   
   The first is especially interesting: it sits **immediately after** the "flash routines" referenced by the pointer table (see item 5) and right before the start of the application (`0xFBC000`). Hypothesis (🔶, requires verification): this region is **deliberately excluded from erase/write** so the flash routines can execute without erasing themselves. If it is **also excluded from signature verification**, it is a ready-made "pocket" for code injection in the style of the MSD80 exploit (§2.3). This is the most promising target for further reverse engineering.
5. 🔶 **Block `0xFFBF50–0xFFBFEF` (160 bytes) is a table of 32-bit pointers (40 entries, little-endian) written by both `.0ba` and `.0pa`:**
   - in **`.0ba`**, ALL entries = `0x00F869D7` (a stub inside the bootloader), except one entry = `0x00F869D1`;
   - in **`.0pa`** — real addresses: `0x00FB9FC8`, `0x00FB9FC2`, `0x00FDA0AD`, `0x00FDA0BF`, `0x00FDA0D1`, `0x00FDA0E3`, `0x00FDA0F5`, `0x00FDA107`, `0x00FDA119`, `0x00FDA12B`, `0x00FDA13D`.
   
   Structurally, this is the **dispatch table for the NG_\* routines** (in KOMBI these are `NG_FLASH_LOESCHEN`, `NG_FLASH_SCHREIBEN_*`, `NG_SIGNATUR_PRUEFEN`, `NG_AUTHENTISIERUNG_START`). Mapping which entry corresponds to which routine is reverse-engineering priority #1: `NG_SIGNATUR_PRUEFEN` is our exact blocker.

### 1.5. About the "Flashprogrammierroutine" Inside KOMBI — What We Know for Certain

🔶 **OUR ANALYSIS** of the `komb87.prg` job list (the full list of 133 jobs is recorded in `прошивки приборок/KOMB87_JOBS.md`) reveals **three independent classes**:

1. **NCS Expert coding** — `C_C_LESEN` / `C_C_SCHREIBEN` / `C_C_AUFTRAG`, `C_CHECKSUMME`. They operate over KWP2000 `$22`/`$2E` across the identifier range `$3000–$3EFF`. **Checksum only, not a cryptographic signature.**
2. **`SPEICHER_LESEN` / `SPEICHER_SCHREIBEN`** — generic access by segment+address (segments `ROMI`, `ROMX`, `NVRAM`, `RAMIS`, `RAMXX`, `FLASH`, `UIFM`, `VODM`, `FLASHX`, `RAMIL`). Calibration jobs `STEUERN_ANPASSEN_ACC_KENNLINIE_SVDO` / `STEUERN_ANPASSEN_LCD_KENNLINIE_SVDO` fall here too (they write to NVRAM **without a signature**).
3. **Firmware/Flash** — `AUTHENTISIERUNG_*`, `FLASH_LOESCHEN`, `FLASH_SCHREIBEN*`, `FLASH_SIGNATUR_PRUEFEN`. **The only group with challenge-response and cryptographic signature verification.**

This confirms: **signature verification applies only to application reflashing, not to coding or calibrations.**

### 1.6. Does MB90F395HA Have Sector Protection (and Does That Mean the Bootloader Cannot Be Erased)?

✅ **CONFIRMED:** F2MC-16LX supports the **Flash sector protection function** (Infineon KB "How to use well the sector protecting function"). This is the standard mechanism for protecting the bootloader area from being erased/written by the application.
❌ **NOT FOUND:** public data on which exact MB90F395HA sectors are protected in KOMBI.
🔶 **OUR ANALYSIS (indirect):** the fact that BMW officially ships and applies `.0ba` (overwriting `0xF80000–0xF86A4F`) means that **the bootloader on this MCU is rewritable** — i.e., unlike C167, where the BSL lives in mask-ROM and is "unkillable", here the bootloader **can be modified through the same mechanism as the application**. This is fundamentally important for strategy (§7).

### 1.7. Summary of Question 1

| Sub-question | Answer |
|---|---|
| Does F2MC-16LX have a native serial programming mode? | **Yes** — "Fujitsu standard serial on-board programming", via `SIN`/`SOT` ✅ |
| Entry via MD0/MD1/MD2? | **Not on all devices.** On some F2MC-16LX parts, entry is set via general-purpose ports (e.g., `P83=L, P84=L`). For MB90F395HA, the exact levels are **not publicly documented in the sources accessible to me** ⚠️/❌ |
| Is there a "BSL" with byte `0x00` and response `0xC5`? | **That is C167, not F2MC-16LX.** Carrying it over directly is incorrect ✅/❌ |
| Is there a `0x0D` command? | ❌ not found for either F2MC-16LX or C167 |
| What tool to program with on the bench? | **Fujitsu Flash Programmer (AF2xx) over UART** ⚠️; Orange5 is not publicly confirmed for MB90F395HA ⚠️ |
| KOMBI bootloader — where and what is it? | 🔶 `0xF80000–0xF86A4F`, image = `.0ba` (BSU), 25,120 bytes, `$BSU_REFERENZ_NEW 0102FH` |

---

## 2. Question 2. Public Exploits, Bypasses, and Weaknesses in BMW Signature Verification

### 2.1. ✅ CONFIRMED: BMW MS45 — Scheme Fully Reverse-Engineered, Private Keys Published

This is the closest public analog to our task, and it is **documented down to the byte level**.

Project **`emdzej/nfsx`** — an open-source TypeScript reconstruction of BMW NFS/WinKFP ([github.com/emdzej/nfsx](https://github.com/emdzej/nfsx)). Document [docs/ms45-flashing.md](https://raw.githubusercontent.com/emdzej/nfsx/refs/heads/main/docs/ms45-flashing.md) describes the scheme for MS45.0/MS45.1:

- **Jobs (same names as in our `KOMB87.prg`!):** `seriennummer_lesen` → `authentisierung_zufallszahl_lesen` (argument `"3;0x<UUUU>"`, level 3) → `authentisierung_start` (90-byte binary blob) → `flash_loeschen` → `flash_schreiben_adresse` → `flash_schreiben` → `flash_schreiben_ende` → **`FLASH_SIGNATUR_PRUEFEN`** (arguments `Daten;64` or `Programm;64`) → `STEUERGERAETE_RESET`.
- **Authentication (security access level 3):**
  - `hash = MD5(userID || serialNumber || seed)`;
  - `c = hash-as-LE-BigInt ^ d mod n` — **RSA-512** (modulus fits in 64 bytes);
  - packing: `repack(c)` — **bytes within each 4-byte word are BIG-endian, words are ordered least-significant first**;
  - message = `25-byte EDIABAS header || 64-byte signature || 0x03` = **90 bytes**.
- **Firmware signature:** **a separate RSA-512 key pair** (`FIRMWARE_MODULUS` / `FIRMWARE_PRIVATE_EXPONENT`), same packing. `concat` of all bytes in signed segments → `MD5` → `^d mod n` → 64 bytes placed at a fixed offset (`0x174` for the tune blob, `0x60074` for the program blob).
- **Private exponents are published** in **`terraphantm/MS45-Flasher`** (GPL-3.0), file `Checksums_Signatures.cs`; `nfsx` reuses them ([github.com/terraphantm/MS45-Flasher](https://github.com/terraphantm/MS45-Flasher)).
- Checksums — **CRC-32/MPEG-2** (polynomial `0x04C11DB7`, non-reflected, no final XOR), initial value read from the blob header.

⚠️ **Watch out for an internal contradiction in the source:** the `nfsx` README in one place calls the keys "RSA-1024", whereas the detailed specification `docs/ms45-flashing.md` consistently says **RSA-512** and gives a block size of 64 bytes (§3.1, §5). The detailed specification should be trusted — **RSA-512**; the README contains an error/inconsistency.

### 2.2. ✅ CONFIRMED: MSD80/MSD81 Exploit — "The Verified Range Table Is Not Covered by the Signature"

Explained on SpoolStreet by `carabuser` in the thread **"Technical — RSA Bypass Explained"** ([spoolstreet.com/threads/rsa-bypass-explained.9111](https://spoolstreet.com/threads/rsa-bypass-explained.9111/)). This is exactly what **all** commercial N54 flashers (MHD, COBB, OpenFlash) use:

1. **There are two signatures** — one for the software and one for the calibration. Each signature covers **not the entire bin**, but only the ranges listed in a **table** (example from the thread: `80020000–8003FFFF`, `80040000–80053DFF`, `80080000–801FFC3F`). In particular, regions the developer considered "empty" are not covered.
2. **The range table itself lives in ECU-SW and is not covered by the signature.**
3. **The attack:**
   - take CBOOT (the bootloader that performs signature verification) and patch its verification branch — producing a "no-check CBOOT";
   - place the patched CBOOT into `80040000–80053DFF`, from which it will be copied into CBOOT **after** signature verification succeeds;
   - place the **original, unmodified** CBOOT into free memory (`0x80053E00–0x8007FFFF`);
   - edit the **range table** so that it points to the copies of the original code rather than the patched regions;
   - → signature verification passes (every checked byte matches the original), while the patched version is written into CBOOT → **the ECU is permanently unlocked**.
4. Direct quote from the thread on portability: *"Could possibly work anywhere that the RSA table isn't covered by the signature itself."*
5. The same thread confirms: **older BMW ECUs used RSA-512, which was factored/broken by brute force**, after which modified files are signed with the recovered private key (MSV DME, older automatic TCU units). On MSD80/81, BMW switched to **RSA-1024** to make this computationally infeasible. ✅

**Why this matters to us.** Our blocker is "changing any byte breaks verification". If the KOMBI bootloader's list of verified address ranges is **not itself covered by the signature** and sits in a modifiable region, that is the most direct path. And if the hypothesis from §1.4.4 about the "uncovered/unflashed" region `0xFB9FF0–0xFBBFFF` holds, we also have a ready-made "pocket" to hold a patch — just like the free regions in the MSD80 exploit. 🔶

### 2.3. ✅ CONFIRMED: Patching the Bootloader (BTLD) Itself via E-Sys

A step-by-step guide has been published (**BinUnlock**, "Unlock DME/EDC Flashing with E-Sys & Patched BTLD Files", 2025-07-11) along with a library of ready-made **patched BTLDs** ([binunlock.com/r/unlock-dme-edc-flashing-with-e-sys-patched-btld-files.72](https://binunlock.com/r/unlock-dme-edc-flashing-with-e-sys-patched-btld-files.72/)):

> *«Normally, E-Sys will reject any firmware (SWFL) that has been modified because the digital signature (checksum) will not match. This method works around that limitation… **1. Patched Bootloader Flash**: first, you flash a patched bootloader. This special BTLD does not perform a signature check on the main software. **2. Modified Software Flash**: with the patched bootloader active, you can now flash your modified main software. **3. Restore Original Bootloader**: finally, you re-flash the original, official bootloader. The ECU is now back in a safe state, but the modified data from your tuning file remains active.»*

Important details from that source: BTLD files are ~75–82 KB in PSdZData format; the first BTLD flash pass may end with **an error, and that is normal** — simply retry; **the checksum (CHK) of the modified SWFL must still be valid**, otherwise the ECU will fail to code. This is for the F/G series platform (E-Sys, PSdZData), but **the principle transfers to any system whose bootloader is rewritable** — and ours is rewritable (§1.6).

### 2.4. What Was Searched and ❌ NOT FOUND

Searched (EN/DE/RU, multiple phrasings): `BMW Signaturprüfung umgehen`, `KOMBI flashen Signatur`, `MSD80 bootloader exploit`, `BMW Tricore bootloader exploit`, `ISN bootloader`, `EDC17 bootloader exploit`, `BMW E-Sys flash signature bypass`, `WinKFP Flashsignatur`, `SGBD Authentisierung SMA SMB SMC`, `BMW flash signature RSA`, `0pa 0ba file format`, `BMW KOMBI bootloader 0ba dump`, `KOMB87 patch signature`, `MB90F395 BMW dump`.

**NOT FOUND:**
- ❌ a single public exploit/bypass of `NG_SIGNATUR_PRUEFEN` **specifically for KOMBI / KOMB87**;
- ❌ a single leak or extraction of a KOMBI signing key;
- ❌ a single public replay/downgrade technique for KOMBI;
- ❌ a single description of "leave the ECU in bootloader mode after erase so it accepts arbitrary code" **for BMW** (such a trick is described for C167, but it works there because the BSL is in mask-ROM and independent of firmware — see §3.4);
- ❌ the `WinKFP signature error` thread on bimmerforums ([link](https://www.bimmerforums.com/forum/showthread.php?1625155-WinKFP-signature-error)) — **could not be read: HTTP 403 (Cloudflare)**. This remains an open source for the parent agent.

### 2.5. Related: Using Tool32 on MSD80 to Bypass "Full" Flashing

⚠️ **CLAIMED:** on bimmerfest, flashing/modifying MSD80 **directly via Tool32** is discussed ([bimmerfest.com/threads/de-cat-n54-msd80-via-tool32.1490531](https://www.bimmerfest.com/threads/de-cat-n54-msd80-via-tool32.1490531/)) — showing that the community does call individual SGBD jobs instead of the full pipeline. For MSD80 this makes sense because the signature is already bypassed another way; **for KOMBI this path does not by itself bypass the signature** (see §3.3).

---
## 3. Question 3. The "Authentisierung" scheme: SMA (asymmetrisch), SMB (symmetrisch), SMC (simple)

### 3.1. What we know from the primary artifact (🔶 OUR ANALYSIS, not publicly published)

In `080100HKOML2.ipo` (script `08FLASH 8.01`), there are strings that define all three modes:

```
AUTHENTISIERUNG
Authentisierungsart : 
Asymetrisch
T_SMA
Symetrisch
T_SMB
Simple
T_SMC
Key  : 
Schluessellaenge   
NG_AUTHENTISIERUNG_START
...
, AUTHENTISIERUNG_START ( SG-Schluessel ...)
```

- ✅ **CONFIRMED (from the file, though the file is not public):** exactly three modes — `Asymetrisch`=`T_SMA`, `Symetrisch`=`T_SMB`, `Simple`=`T_SMC` — along with the parameters **"Key"** and **"Schluessellaenge"** (key length). That means the key length is a **variable parameter**, not a constant. This agrees with the hypothesis that the mode/length are pulled from the SGBD.
- ✅ Call to read the random number: `AUTHENTISIERUNG_ZUFALLSZAHL_LESEN (3;` — **the same "level 3" scheme as on MS45** (§2.1). This is a strong argument that the architecture is shared.
- ✅ Parameters from the SGBD are present: `PABD-SG_AUTHENTISIERUNG`, **`PABD-TestSchluesselAuthentisierung`**, `PABD-ProzessorTyp`, as well as the timings `FLASH_AUTHENTISIERZEIT`, `FLASH_SIGNATURTESTZEIT`, `FLASH_LOESCHZEIT`, `FLASH_RESETZEIT`.

🔶 **Key observation about the KOMBI variant.** The files `080100HKOML2.ipo` and `080101DKOML2.ipo` **have the same size of 46,880 bytes and differ by EXACTLY ONE BYTE** — at offset `0x8036` (`H` ↔ `D`), i.e., only in the ECU type string `"HKOML2"` ↔ `"DKOML2"`. Everything else, including the authentication logic, is identical.

🔶 Next to this string in the data pool lies the record:

```
…EE-21 Stefan Jurchen \n \x04 \n \x04 HKOML2 \n \x02\x02\x00 \x02\x05\x00 \x02\x12\x00 \x02\x01\x00 \x04 Asymetrisch \n \x04 StartDiagnose …
```

That is, **the ECU type string is immediately followed by a tuple of values (2, 5, 18, 1) and the string `Asymetrisch`**. The most likely interpretation is that this is a **default values record** for this ECU type, where the default mode is **`Asymetrisch` (T_SMA)**.

⚠️ **Caveat (mandatory):** this is an **inference from the structure of the data pool, not proof**. The `.ipo` has a "Default-Wert wird verwendet!" mechanism for invalid values, so the record looks like a default. **The actual active value comes from the SGBD** `KOMB87.prg` in the parameter `PABD-SG_AUTHENTISIERUNG`. To answer the question "which mode does KOMBI use" **definitively, `komb87.prg` must be analyzed** — the file is not in the working folder (see §9).

### 3.2. What is publicly known about algorithms and keys

- ✅ **For MS45 (not for KOMBI!), the algorithms and keys are fully published** — see §2.1: `MD5`, RSA-512, two separate key pairs (one for security access, the second for firmware signing), "LSW-first, BE within word" packing, 90-byte blob.
- ❌ **For KOMBI (KOMB87 / PL2): NOTHING is publicly published** — no algorithm, no key length, no key material, and no confirmation of which of SMA/SMB/SMC is actually used. Not on GitHub, not on mhhauto / cartechnology / ecuconnections / digital-kaos / chipsoft, and not in Russian-language sources.
- ⚠️ **Promising, but unverified lead:** the parameter **`PABD-TestSchluesselAuthentisierung`** ("test authentication key"). If it is enabled in `komb87.prg`, there may be a built-in "test key" accepted instead of the production one. This is a **hypothesis** requiring SGBD analysis; no public mentions of this parameter could be found.

### 3.3. Why authentication and signature are TWO DIFFERENT problems

It is important not to conflate them, otherwise planning breaks down:

| | `AUTHENTISIERUNG` (challenge-response) | `NG_SIGNATUR_PRUEFEN` (image signature) |
|---|---|---|
| Who verifies | The ECU verifies the **tester** | The ECU verifies **its own firmware** |
| Where the secret is | **The tester holds the secret** → resides in `KOMB87.prg` on every machine with ISTA/WinKFP | The secret is **BMW's private key**, stored nowhere publicly |
| Who can recover it | 🔶 Potentially us: the secret **must** be in the SGBD, since authentication runs offline | ❌ Only BMW (or an exploit/bypass) |
| Consequence of bypass | Permission to **write** | Permission to **run** what was written |

🔶 Consequence: **even a complete bypass of `AUTHENTISIERUNG` does not allow running modified firmware.** It only grants the ability to write. Our blocker is the second column.

At the same time, **`AUTHENTISIERUNG` is useful as a means**: if we can get past authentication, we gain the ability to **flash a modified `.0ba` (BSU) as well**, which is the path from §2.3.

### 3.4. On "leaving the ECU in the bootloader and writing anything"

- ✅ **For C167 this works and is publicly documented:** *"Bootmode bypasses DS2 entirely… There is no BMW firmware in the path, no DS2 framing, no SEED/KEY, and no region table — the full 512 KB is addressable… This is also why bootmode **recovers a bricked ECU**: even with flash erased, the BSL still answers the power-on entry sequence."* ([nfsx docs/bootmode.md](https://raw.githubusercontent.com/emdzej/nfsx/refs/heads/main/docs/bootmode.md)). The reason is that the BSL lives in **mask-ROM**, outside the firmware.
- ❌ **For BMW KOMBI / F2MC-16LX there is no such public result.** Moreover, 🔶 our analysis (§1.6) shows that the KOMBI bootloader **lives in Flash and is overwritten** by a stock `.0ba`, meaning it is **not** a firmware-independent mask-ROM routine. Therefore the "erase everything → bootloader accepts arbitrary code" trick **does not transfer automatically** and requires separate proof.
- ⚠️ For C167, the limitation is also stated honestly: *"In-vehicle bootmode is not viable: the power-up sequence isn't controllable, the BOOT pin isn't exposed, and surrounding bus traffic isn't quiet."* — i.e., this is **bench-only**.

---

## 4. Question 4. Public tools for flashing modified/unsigned firmware to BMW over OBD/D-CAN

### 4.1. ✅ CONFIRMED: the modern open-source `emdzej/*` stack

This is arguably the most valuable public family of projects for us — a clean-room reconstruction of the BMW toolchain:

| Project | What it does | Link |
|---|---|---|
| **`nfsx`** | Reconstruction of **BMW NFS / WinKFP**. Four flashing paths (see below) | [github.com/emdzej/nfsx](https://github.com/emdzej/nfsx) |
| **`ediabasx`** | EDIABAS/BEST/2 interpreter and transports (K+DCAN, J2534, ENET, Web Serial, gateway) | [github.com/emdzej/ediabasx](https://github.com/emdzej/ediabasx) |
| **`inpax`** | INPA/IPO bytecode interpreter | [github.com/emdzej/inpax](https://github.com/emdzej/inpax) |
| **`ncsx`** | NCS Expert (coding, FA, catalog) | [github.com/emdzej/ncsx](https://github.com/emdzej/ncsx) |
| **`MS45-Flasher`** | Original open-source MS45 flasher, **with published private keys** | [github.com/terraphantm/MS45-Flasher](https://github.com/terraphantm/MS45-Flasher) |

**The four `nfsx` paths and their applicability:**

| Path | Principle | Author's status |
|---|---|---|
| `nfsx flash` (IPO-driven) | What WinKFP does: HWNR resolve → IPO + SGBD → 5-stage `FlashSession` via BEST/2 VM | ✅ tested on GS20 (HWNR 7544721) over K+DCAN |
| `nfsx directmode` (raw DS2) | Direct DS2 over K-line, **no SGBD/IPO**, per-ECU region tables | ✅ tested on GS20 |
| `nfsx bootmode` (C167 BSL) | Bypasses BMW firmware altogether via mask-ROM BSL | ✅ tested on MS42 |
| `nfsx ms45` (SGBD-driven) | Via EDIABAS `D_Motor`, **with automatic CRC-32 and RSA signature recalculation** | ✅ offline part is green; "on the wire" tested on mocks |

✅ Separately emphasized: `nfsx backup` is **not a firmware backup**, but an audit snapshot of identifiers; *"BMW's design doesn't include host-side firmware backup"*. The author also warns: *"All write commands can brick an ECU"*.

⚠️ **Worth noting separately:** `MS45-Flasher` is the clean-room progenitor, and it explicitly **publishes private exponents**. For us, this is a template for what to look for in KOMBI: the key that **must** reside in the SGBD because authentication is executed on the tester side.

### 4.2. ✅ CONFIRMED: WinKFP / Tool32 / expert modes

- ✅ **WinKFP** is the stock path. Its modes (Comfort / Expert / User, `Update ZUSB`, `Enter ZUSB`, `Choose ZUSB`) are described in public sources as different levels of automation for selecting a ZB number; ❌ **no public confirmation could be found that any WinKFP mode disables signature verification.** From the `.ipo`, it is clear that `PruefeSignatur` (→ `NG_SIGNATUR_PRUEFEN`) is a **mandatory stage of the same script**, and it is not "optional by mode" — it is always called (and polled in a loop until `RoutineNotComplete` clears).
- ⚠️ **Tool32 with a manual call to `FLASH_SCHREIBEN_XXL`** is technically possible (the jobs are visible in `komb87.prg`, the arguments are described in the `.ipo`), but this **bypasses only authentication/sequencing, not the signature itself**: after writing, the bootloader will still verify the signature on the next startup (`SGReset` → boot). There is **no** public recipe of "Tool32 → modified firmware → KOMBI works" ❌.

### 4.3. Tools around KOMBI (not firmware, but calibration/EEPROM)

| Tool | What it does | Link |
|---|---|---|
| **Perfekt Toolbox 0.2b** (E6x/E7x/E8x/E9x) | Reading/editing KOMBI parameters over K+DCAN + EDIABAS: speedometer calibration (damping, displayed vs actual speed), tachometer scaling and redline, **switching the "consumption" needle to oil temperature**, cruise indicator behavior, fuel test values; backup/restore via PTG files | [binunlock.com](https://binunlock.com/r/bmw-e6x-e9x-kombi-cluster-configuration-toolbox.368/), [guide on e90-forum.de](https://www.e90-forum.de/forum/thread/76250-fix-perfekt-toolbox-installations-setup-anleitung-e9x-e6x-tacho-instrumente-etc/) |
| **KOMBI EEPROM/IMMO Service Tool** | Working with EEPROM (mileage, IMMO) | [binunlock.com](https://binunlock.com/t/bmw-e6x-e9x-kombi-cluster-ecu-eeprom-immo-service-tool.1189/) |
| **`.0DA/.0PA → BIN` for TCU** | Discussion of converting BMW formats into flat BIN | [cartechnology.co.uk](https://cartechnology.co.uk/showthread.php?tid=60075) ⚠️ (did not open, 403) |
| **"Is 0pa to bin possible?"** (ZBE/iDrive) | Discussion of the same question | [cartechnology.co.uk](https://cartechnology.co.uk/printthread.php?tid=86738) ⚠️ (did not open, 403) |

🔶 **Important:** Perfekt Toolbox accomplishes what we want (including the oil temperature needle) **via calibration jobs, not firmware patching** — which agrees with our analysis (§1.5): calibrations go in unsigned.

### 4.4. Programmers and bench methods for MB90F395HA

- ⚠️ **CLAIMED:** Orange5 reportedly **does not read** MB90F395HA; no budget alternatives are publicly confirmed ([otomotiv-forum.com](https://otomotiv-forum.com/threads/mb90f395ha-chem-prochitat.101505/)).
- ✅ **Fujitsu Flash Programmer (AF2xx) over UART** is the officially supported path (see §1.1).
- ❌ **NOT FOUND:** any public confirmation of **MB90F395HA / BMW KOMBI PL2** support in VVDI Prog, XPROG, CarProg, Autotuner, KESS, K-TAG, PCMFlash, Trasdata, or UPA-USB. The claim about these programmers in `BMW_KOMBI_PL2_RESEARCH.md` should be considered **unverified** (in that report it is presented as fact without a source).

### 4.5. Sale of "unsigned"/"unlocked" KOMBI images

- ❌ **NOT FOUND.** No patched `.0pa`/`.0ba` for KOMBI, no "bootloader-unlocked" images, and no services selling KOMBI PL2 unlocks — unlike DME/TCU, where such offerings exist.

---

## 5. Question 5. Custom firmware for the BMW E9x instrument cluster (KMBI_PL2)

### 5.1. Community and projects

| Project | Author | What was done | Key fact about firmware |
|---|---|---|---|
| **`veikkos/e90-can-cluster`** | veikkos | Connects a **real** E90 cluster to a PC/game simulator via Arduino. Control of: speedometer, tachometer, turn signals, backlight, indicators, consumption needle, **gear display (P/R/N/D, M1.., Sport)**, cruise/ACC, warnings, coolant temp, **oil temp**, oil level, time/date, symbol suppression, outside temp. Supports Arduino Nano/Uno/Pro Micro/ESP32/Teensy 2.0/4.1 | **Cluster firmware is NOT modified.** Everything is done over CAN. The author writes directly: *"The cluster will set a "tampering dot"… It's not advisable to do this project on a cluster which you still plan to use in a car!"* — the red tamper dot is set by **the cluster itself** |
| **`veikkos/e90-can-cluster-proxy`**, **`e90-can-cluster-beamng-protocol`** | veikkos | Telemetry proxies (BeamNG, ETS2, ATS) → cluster | same |
| **`Marcin648/e90-dashboard-ets2`** | Marcin648 | Same, for ETS2 | — |
| **`HeinrichG-V12/E65_ReverseEngineering`** | HeinrichG-V12 | Reverse engineering of **PT-CAN and Local-CAN** on BMW E65/E66: CAN-ID table listing sender/receiver and decoding status. **Cluster (`Kombi`) as sender: `0x1B4` Status instrument cluster, `0x310` Outside temp / relative time, `0x330` Mileage. `0x1D2` "Display gearbox data" — from EGS** | **Bus reverse engineering, not firmware** |
| **Arduino-Tacho Gang** | Discord community | *"There's a Discord community around hacking the clusters with lots of knowledge and information"* — the most likely source of unpublished knowledge | invite: [discord.gg/UQFsS9D6kq](https://discord.gg/UQFsS9D6kq) |

**Useful cross-confirmation:** the E65 table (§ above) states that CAN-ID **`0x1D2` = "Display gearbox data", sender EGS**. 🔶 Our local reverse engineering of the HKOML2/DKOML2 cluster independently showed that the cluster receives **`0x1D2`** and uses `B1 & 0x03` as the index of the frame style around the gear letter. **Two independent sources agree** — this confirms both the CAN-ID and that our finding about the frame mechanism is correct.

### 5.2. Oil temperature needle instead of econometer — what is publicly known

This is the most "actionable" task on the list, and it is **solved without modifying firmware**:

- ✅ **Perfekt Toolbox 0.2b** claims *"Switch "consumption" gauge to oil-temperature function with related thresholds"* ([source](https://binunlock.com/r/bmw-e6x-e9x-kombi-cluster-configuration-toolbox.368/)).
- ✅ Chinese thread titled **"3种方法宝马e90瞬时油耗仪表编程刷机改成机油温度表"** — "3 ways to reprogram/reflash the E90 instantaneous fuel consumption gauge into an oil temperature gauge" ([a.xcar.com.cn](https://a.xcar.com.cn/bbs/thread-96090901-0.html)).
- ✅ Polish thread **"E60/E90 Tmp. oleju w zegarach zamiast momentalnego spalania"** — the same task ([bmwklubpolska.pl](https://www.bmwklubpolska.pl/forum/topic/150018-e60e90-tmp-oleju-w-zegarach-zamiast-momentalnego-spalania/)).
- 🔶 **Our analysis** (in `HANDOFF.md`, section on `STEUERN_*`) found an even stronger fact: **BMW itself documents in the factory diagnostic job** that the KVA (consumption) needle can be overridden with an arbitrary value via the standard KWP2000 service **`$30 InputOutputControlByLocalIdentifier`**, and that **the same needle drives the oil temperature display**. Jobs: `STEUERN_TACHO`, `STEUERN_DREHZAHL`, `STEUERN_KVA`, `STEUERN_TANK`, `STEUERN_ACC_ZEIGER`, `STEUERN_VWF`. By standard, service `$30` stays active while the session is held open → an external device maintaining K-CAN/KWP2000 and keeping the session open can **continuously overwrite the existing needle's reading in real time — with zero firmware modifications and without bypassing `AUTHENTISIERUNG`/`FLASH_SIGNATUR_PRUEFEN`**.
  🔶 **Limitation recorded in our own notes:** confirmed **only for analog needles**. No jobs targeting the **digital** field (BC display) were found in the list of 133 jobs.

### 5.3. Direct answer to the question

- ❌ **NOT FOUND: any public project that patches the KOMBI firmware binary (HKOML2/DKOML2/BKOML2/KOMBL2) and flashes it back.** No custom fonts, no custom graphics, and no "true" needle remapping via firmware patch.
- ✅ Everything the community actually does with the E9x cluster is done in **three ways without modifying firmware**:
  1. **CAN emulation** (veikkos et al.) — the cluster remains stock;
  2. **NCS Expert coding** (FSW/PSW, `SG_CODIEREN`, empty `FSW_PSW.MAN`) — equipment/option parameters, including `ZYLINDER_ZAHL`, `DZM_UMRECHNUNG`, `KVA_FAKTOR`/`KVA_MOTOR`;
  3. **Calibration jobs** (`SPEICHER_SCHREIBEN` / `STEUERN_ANPASSEN_*_KENNLINIE_SVDO`) — edits in NVRAM, **unsigned**.
- ⚠️ The only public "flashing" activity around KOMBI is **stock updates** (WinKFP + factory `.0pa`), not modifications.
- **Conclusion:** our task (custom KOMBI firmware) **has not been publicly solved by anyone and apparently has not been publicly attempted**. The niche is empty — but there is also nothing to build on.

---

## 6. Question 6. Published bootloader dumps for KOMBI / MB90F395HA

### 6.1. Direct answer

| Sub-question | Answer |
|---|---|
| Is there a public dump of the **BMW KOMBI bootloader**? | ❌ **NOT FOUND** |
| Is there a public dump of **any BMW MB90F395HA module** (full, including boot region)? | ❌ **NOT FOUND** |
| Is there a disassembler/project for F2MC-16LX? | ✅ **Yes** — the Ghidra SLEIGH spec `mehmooda/F2MC-16LX` ([github.com/mehmooda/F2MC-16LX](https://github.com/mehmooda/F2MC-16LX)). It is a public resource for the instruction set; a clone sits in the working folder (`прошивки приборок/tools/F2MC-16LX/`) and is used as ground truth for the opcode table |
| Are there dumps **in SP-Daten**? | ✅ **Yes — and this is the main point.** Stock `.0pa` files contain the **full map**, and `.0ba` contains the **bootloader image**. Formally these are "dumps" legally distributed by BMW |
| Are there dumps on forums/GitHub/archives? | ❌ for KOMBI. ⚠️ For the 35080/160D0WT EEPROM of E9x clusters — yes, dumps circulate ([example on mhhauto](https://mhhauto.com/printthread.php?tid=44179)); but that is **EEPROM, not MCU firmware** |
| Are there reverse-engineering projects for BMW clusters? | ✅ **E65/E66** — `HeinrichG-V12/E65_ReverseEngineering` (CAN, not firmware) |

### 6.2. Practical conclusion: we ALREADY HAVE the bootloader

🔶 **This is the key practical result.** The file `DKOML2/H01028K_0102FH.0ba` is:

- format: **the same "Austausch-Datei Programm"** (Intel HEX with BMW comments) as `.0pa`;
- header: `$REFERENZ 01028K0F130S H`, **`$BSU_REFERENZ_NEW 0102FH O`**, **`$BSUTIME 0x0005 G`**;
- coverage: **`0xF80000–0xF86A4F` (25,120 bytes)** + **`0xFFBF50–0xFFBFEF` (160 bytes — pointer table)**.

That means **we have the very "protected region that `.0pa` does not overwrite" as an official image.** It can be disassembled with our `f2mc_disasm.py` / `f2mc_cfg.py` to search for:
1. the signature verification implementation (`NG_SIGNATUR_PRUEFEN`);
2. the **table of verified ranges** (§2.2) and check whether it is itself covered by the signature;
3. the public key (or its hash), if verification is asymmetric — from the block size we will be able to assess RSA-512 vs RSA-1024;
4. the implementation of `NG_AUTHENTISIERUNG_START` — and understand where the secret lives (only verification in the bootloader, secret in the SGBD).

---

## 7. Practical conclusions for our project

### 7.1. Reframing the task

Our blocker is **not** authentication (it is solvable: the secret lives in `KOMB87.prg`, which exists on every machine with WinKFP), but the **post-flash signature check** `NG_SIGNATUR_PRUEFEN` performed by the bootloader. Separating these two things is critical (§3.3).

### 7.2. Three strategies, ordered by "expected cost / chance of success"

**Strategy A (check first — low cost, high priority): "uncovered range" in the style of MSD80.**
1. Take `.0ba` (`0xF80000–0xF86A4F`) and locate `NG_SIGNATUR_PRUEFEN` inside it (the table of 40 pointers at `0xFFBF50–0xFFBFEF` will point to the address — the entries need to be mapped to NG routines).
2. Extract the **table of verified ranges**.
3. Check whether **the table itself is covered by the signature**.
4. If not — implement the attack from §2.2: place the patch in an unverified region and redirect the table. 🔶 **Candidate #1 for the "pocket" is `0xFB9FF0–0xFBBFFF` (8,208 bytes), which no `.0pa`/`.0ba` writes.** Be sure to verify whether it is erased at all and whether it is covered by the signature.
   *Advantage of the strategy: exact match with an already-working public technique on BMW; requires no keys.*

**Strategy B: bootloader (BSU) patch following the E-Sys/BTLD pattern.**
1. Patch `.0ba` so that `NG_SIGNATUR_PRUEFEN` always returns success (or is not called).
2. Flash the patched `.0ba` → flash the modified `.0pa` → optionally restore the stock `.0ba`.
3. 🔶 **Problem that must be solved:** what verifies `.0ba` itself? If BSU updating is protected only by `AUTHENTISIERUNG` (challenge-response, key in SGBD), the path is open. If the BSU has its **own** signature, we hit a wall.
   *Advantage: the "restore the original bootloader while leaving the modified application" trick from §2.3 applies literally.*

**Strategy C: extract the key from `KOMB87.prg`.**
1. Analyze `komb87.prg` (we have `decoderPrg.py` / `BimmerDis`), locate the jobs `AUTHENTISIERUNG_ZUFALLSZAHL_LESEN` (@0x4390A) and `AUTHENTISIERUNG_START` (@0x446AD) — they are already available for disassembly (recorded in `HANDOFF.md`).
2. Extract the key material and determine the mode (`SMA/SMB/SMC`) and key length from `PABD-SG_AUTHENTISIERUNG`.
3. ⚠️ **Limitation:** this will grant **only authentication**, i.e., permission to write — **not** passage of `NG_SIGNATUR_PRUEFEN`. As a standalone path it is **insufficient**; as the "entry gate" for Strategy B it is **necessary**.
4. Check the parameter **`PABD-TestSchluesselAuthentisierung`** — if the test key is active, authentication may be bypassed trivially.

### 7.3. What to do first (concrete steps)

1. **Locate `komb87.prg`** (it is not in the working folder). It exists in any BMW Standard Tools / SP-Daten (`…/ECU/KOMB87.prg`). Without it, we cannot answer "which mode SMA/SMB/SMC and what key length".
2. **Map the 40 pointers in the `0xFFBF50–0xFFBFEF` table to NG routines.** To do this: determine which `NG_*` IDs correspond to which indices (`NG_FLASH_LOESCHEN`, `NG_AUTHENTISIERUNG_START`, `NG_SIGNATUR_PRUEFEN`, …). This is ~half a day of work and unlocks both strategies (A and B).
3. **Disassemble `0xF869D7`** (the stub referenced by the entire table in `.0ba`) — figure out what it is: "not supported" or a common dispatcher.
4. **Verify the `0xFB9FF0–0xFBBFFF` hypothesis**: whether its contents persist across flashing, whether the block gets erased, and whether it is covered by the signature.
5. **Check the signature timer.** The SGBD contains the parameter `FLASH_SIGNATURTESTZEIT` (job `FLASH_ZEITEN_LESEN`) — the actual value on our cluster will give an estimate of the verification's computational complexity and indirectly hint at the key order (RSA-512 vs 1024 vs symmetric scheme).
6. **Capture the traffic on the wire.** One legitimate WinKFP run with EDIABAS logging (or a K-CAN sniffer) will give the exact bytes of `AUTHENTISIERUNG_ZUFALLSZAHL_LESEN` (`3;0x…`), the 90-byte `AUTHENTISIERUNG_START` blob, and the arguments to `NG_SIGNATUR_PRUEFEN`. This will empirically confirm or refute whether the MS45 scheme (§2.1) transfers to KOMBI.
7. **Inspect the KOMBI `.0da` files.** We have analyzed `.0pa` and `.0ba`; there are also `.0da` (Datensatz) files. There may be a separate signature structure there (like `Daten;64` on MS45).
8. **Check the Arduino-Tacho Gang Discord** — the single source most likely to hold unpublished knowledge on these clusters.

### 7.4. Workaround without bypassing the signature (if strategies A–C fail)

🔶 BMW **itself** documents that the KVA needle can be overridden via KWP2000 **`$30`**, and that **the same needle displays oil temperature** (recorded in our notes). Plus `STEUERN_TESTBITMAP` draws a test bitmap on the display. This provides partial functionality (**real-time analog needles; test graphics**) **with no firmware modifications at all and without bypassing `AUTHENTISIERUNG`/`FLASH_SIGNATUR_PRUEFEN`** — provided an external device holds the diagnostic session open. **Limitation: the digital field (BC display) is not covered by this** — there are no `$30` jobs for it in the list.

### 7.5. Risks

- ⚠️ `.0ba` is the only copy of the bootloader. **Before any experiments, pull a full dump using an external programmer** (otherwise a brick cannot be recovered): for F2MC-16LX the path is Fujitsu Flash Programmer over UART (§1.1), while Orange5 is publicly **unconfirmed** for this chip (§4.4).
- ⚠️ The author of `nfsx` explicitly warns: *"All write commands can brick an ECU"*, and `backup` is **not** a recovery image.
- ⚠️ Modifying the bootloader may break stock updates in the future (dealer ISTA/WinKFP will stop passing verification).

---
## 8. Final "Confirmed / Not Found" Matrix

| Statement | Status |
|---|---|
| F2MC-16LX has built-in "Fujitsu standard serial on-board programming" via SIN/SOT with pin-level entry | ✅ |
| Exact MD0/MD1/MD2 levels for MB90F395HA | ❌ (PDF only, unread) |
| BSL entry protocol with `0x00` and `0xC5` response applies to **C167**, not F2MC-16LX | ✅ |
| Command `0x0D` in the KOMBI bootloader | ❌ |
| KOMBI bootloader resides in Flash `0xF80000–0xF86A4F` and is overwritten by the `.0ba` file | 🔶 |
| BMW "Authentisierung + Signaturprüfung" scheme is a unified EDIABAS protocol across different ECUs | ✅ |
| For MS45, algorithms, formats, and **private keys** are published | ✅ |
| For KOMBI, algorithms/keys/SMA-SMB-SMC mode are published | ❌ |
| "Range table not covered by signature" exploit (MSD80/81) exists and works | ✅ |
| "Patched BTLD → modified SWFL → original BTLD" method (E-Sys) | ✅ |
| `NG_SIGNATUR_PRUEFEN` exploit/bypass **specifically for KOMBI** | ❌ |
| Public dump of the BMW KOMBI / MB90F395HA bootloader | ❌ |
| KOMBI bootloader image is normally included in SP-Daten (`.0ba`) | ✅/🔶 |
| Public custom firmware project for E9x KOMBI | ❌ |
| Public tools for KOMBI: calibration/CAN/EEPROM (not firmware) | ✅ |
| Ability to recover a bricked cluster | ❌ unconfirmed |

---

## 9. Method Limitations (Must Be Accounted For)

1. **PDF files cannot be read in this session** — the tool returns `unsupported content type "application/pdf"`. Therefore, key primary sources for F2MC-16LX (Flash Programming Manual, MB90390 Hardware Manual, Fujitsu application notes AN07-00142, `PCW16e.pdf`, MB90F395HA datasheet) **were not read in full**; only search titles/snippets were used for them. This is the main gap in the report and must be closed manually.
2. **Several forums return HTTP 403 (Cloudflare):** bimmerforums (`WinKFP signature error` thread), cartechnology.co.uk (`.0DA/.0PA TO BIN`, `0pa to bin`), manualzz, community.infineon.com (article on sector protection). Their contents were not verified.
3. **`electronix.ru` thread "Reverse Engineering of the MB90F395HA MCU"** (link appeared in search results: `https://electronix.ru/forum/topic/219645-revers-inzhiniring-mk-mb90f395ha/`) returns **404** when accessed — the topic was deleted or moved. Its contents are unknown; **this is a potentially important lost source** and it is worth searching for a copy.
4. **`KOMB87.prg` is missing from the working folder** — and it is specifically the file that defines the authentication mode and contains key material.
5. Sections marked 🔶 represent **our own analysis of the files**, not public data; when sharing externally, they must not be presented as publicly confirmed.
6. Internal contradiction in `nfsx` (RSA-512 in the detailed spec vs. "RSA-1024" in the README) — noted in §2.1.

---

## 10. Full List of Sources Used

**Primary documents and datasheets (F2MC-16LX / MB90F395):**
- [F2MC-16LX Flash Programming Manual, Programming Specifications v02.00 (Infineon/Cypress, PDF)](https://www.infineon.com/dgdl/Infineon-F2MC-16LX_Flash_Programming_Manual-Programming+Specifications-v02_00-EN.pdf?fileId=8ac78c8c7d0d8da4017d0f66d5f1561f)
- [Fujitsu PCW16e.pdf — "Pins Used for Fujitsu-standard Serial On-board Programming"](http://www.fujitsu.com/downloads/MICRO/fma/pdfmcu/PCW16e.pdf)
- [Infineon FR60 / MB91470 Hardware Manual — same table](https://www.newweb-qa2.infineon.com/assets/row/public/documents/30/57/Infineon-FR60_MB91470_480_Series_HARDWARE_MANUAL-AdditionalTechnicalInformation-EN.pdf)
- [Cypress/Infineon — application note on Flash microcontroller programming](http://www.cypress.com/file/249676/download)
- [Fujitsu AN07-00142-1 (Japanese)](http://edevice.fujitsu.com/jp/aplnote/ja-pdf/AN07-00142-1.pdf)
- [F2MC-16LX: How to use well the sector protecting function (Infineon KB)](https://community.infineon.com/t5/Knowledge-Base-Articles/F2MC-16LX-How-to-use-well-the-sector-protecting-function/ta-p/259172)
- [MB90F395HA datasheet (alldatasheet)](https://www.alldatasheet.com/html-pdf/304605/FUJITSU/MB90F395HA/3630/12/MB90F395HA.html)
- [MB90390 Series datasheet](https://www.alldatasheet.net/html-pdf/304605/FUJITSU/MB90F395HA/903/3/MB90F395HA.html)
- [F2MC-16LX Hardware Manual — Serial Programming (Manualslib, p. 388)](https://www.manualslib.com/manual/1324403/Fujitsu-F2mc-16lx.html?page=388)
- [AN219759 F2MC-16LX → 16FX Migration (Infineon)](https://www.infineon.com/dgdl/Infineon-AN219759_F2MC_16LX_16FX_Family_CY90XXX_CY96300_Super_Series_16LX_to_16FX_Migration-ApplicationNotes-v02_00-EN.pdf?fileId=8ac78c8c7cdc391c017d0d30e5d56502)

**Open-source projects and specifications:**
- [emdzej/nfsx — BMW NFS / WinKFP reconstruction](https://github.com/emdzej/nfsx)
- [nfsx docs/ms45-flashing.md — MS45: RSA-512, MD5, CRC-32/MPEG-2, choreography](https://raw.githubusercontent.com/emdzej/nfsx/refs/heads/main/docs/ms45-flashing.md)
- [nfsx docs/bootmode.md — C167 BSL, MiniMon, JMG blob](https://raw.githubusercontent.com/emdzej/nfsx/refs/heads/main/docs/bootmode.md)
- [terraphantm/MS45-Flasher — published private exponents](https://github.com/terraphantm/MS45-Flasher)
- [emdzej/ediabasx](https://github.com/emdzej/ediabasx) · [emdzej/inpax](https://github.com/emdzej/inpax) · [emdzej/ncsx](https://github.com/emdzej/ncsx)
- [EcuProg7/C167BootTool](https://github.com/EcuProg7/C167BootTool) · [MiniMon](http://www.perschl.at/minimon/) · [MiniMon on SourceForge](https://sourceforge.net/projects/minimon/)
- [mehmooda/F2MC-16LX — Ghidra SLEIGH spec for F2MC-16LX](https://github.com/mehmooda/F2MC-16LX)
- [veikkos/e90-can-cluster — Arduino project for a real E90 instrument cluster](https://github.com/veikkos/e90-can-cluster)
- [HeinrichG-V12/E65_ReverseEngineering — BMW E65/E66 CAN](https://github.com/HeinrichG-V12/E65_ReverseEngineering)
- [claganga/E60M5Tuning](https://github.com/claganga/E60M5Tuning)

**Exploits, bypasses, and techniques:**
- [Technical — RSA Bypass Explained (SpoolStreet, MSD80/81)](https://spoolstreet.com/threads/rsa-bypass-explained.9111/)
- [Unlock DME/EDC Flashing with E-Sys & Patched BTLD Files (BinUnlock)](https://binunlock.com/r/unlock-dme-edc-flashing-with-e-sys-patched-btld-files.72/)
- [bimmerlabs — MS45 research](https://bimmerlabs.com)

**Forums, tools, and KOMBI specifics:**
- [otomotiv-forum — "How to read MB90F395HA"](https://otomotiv-forum.com/threads/mb90f395ha-chem-prochitat.101505/)
- [bimmerforums — "WinKFP signature error?" (403, unread)](https://www.bimmerforums.com/forum/showthread.php?1625155-WinKFP-signature-error)
- [bimmerfest — De-cat N54 MSD80 via Tool32](https://www.bimmerfest.com/threads/de-cat-n54-msd80-via-tool32.1490531/)
- [BinUnlock — BMW E6x–E9x KOMBI Cluster Configuration Toolbox (Perfekt Toolbox 0.2b)](https://binunlock.com/r/bmw-e6x-e9x-kombi-cluster-configuration-toolbox.368/)
- [e90-forum.de — Perfekt Toolbox setup guide](https://www.e90-forum.de/forum/thread/76250-fix-perfekt-toolbox-installations-setup-anleitung-e9x-e6x-tacho-instrumente-etc/)
- [BinUnlock — BMW E6x–E9x KOMBI EEPROM/IMMO Service Tool](https://binunlock.com/t/bmw-e6x-e9x-kombi-cluster-ecu-eeprom-immo-service-tool.1189/)
- [cartechnology — ".0DA-.0PA TO BIN FOR TCU !" (403)](https://cartechnology.co.uk/showthread.php?tid=60075) · ["Is 0pa to bin possible?" (403)](https://cartechnology.co.uk/printthread.php?tid=86738)
- [a.xcar.com.cn — 3 ways to convert the E90 econometer into an oil temperature gauge](https://a.xcar.com.cn/bbs/thread-96090901-0.html)
- [bmwklubpolska — "Tmp. oleju w zegarach zamiast momentalnego spalania"](https://www.bmwklubpolska.pl/forum/topic/150018-e60e90-tmp-oleju-w-zegarach-zamiast-momentalnego-spalania/)
- [mhhauto — BMW 2007 cluster EEPROM 35080 dumps](https://mhhauto.com/printthread.php?tid=44179)
- [Arduino-Tacho Gang (Discord)](https://discord.gg/UQFsS9D6kq)

**Local primary artifacts (in the working folder, not publicly released):**
- `прошивки приборок/HKOML2/9280355A.0pa`, `…/HKOML2/*.0pa` (9 images)
- `прошивки приборок/DKOML2/9213308A.0pa`, `9242397A.0pa`, `9283870A.0pa`, `9347674A.0pa`
- `прошивки приборок/DKOML2/H01028K_0102FH.0ba` — **bootloader image (BSU)**
- `прошивки приборок/080100HKOML2.ipo`, `080101DKOML2.ipo` — `08FLASH 8.01` scripts
- `прошивки приборок/KOMB87_JOBS.md` — full list of 133 `komb87.prg` jobs
- `прошивки приборок/ANALYSIS_NOTES.md`, `HANDOFF.md` — reverse-engineering log
- `прошивки приборок/tools/f2mc_*.py` — F2MC-16LX disassembler/CFG/comparison
- `BMW_KOMBI_PL2_RESEARCH.md`, `drive2_article.html`
