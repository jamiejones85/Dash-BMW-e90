; ==============================================================================
;  ⚠⚠⚠  UNVERIFIED DRAFT — DO NOT FLASH  ⚠⚠⚠  (audit 2026-10-24)
;  This module is NOT confirmed by disassembly and is partially DISPROVEN:
;    * hook 0xFDC1CD lands in the MIDDLE of an instruction of function 0xFDC1C6 —
;      this is invalid code (docs/research/HANDOFF.md);
;    * RAM_COOLANT_TEMP = 0x1016 / RAM_OIL_TEMP = 0x1018 are unconfirmed:
;      the verified coolant temperature source is RAM[0x413A] (as read by the
;      working patch tools/patcher/kombi_patcher.py and docs/DISPLAYABLE_PARAMETERS.md);
;    * placement at 0xFBA060 and BC page semantics have not been traced.
;  For this reason, the module has already been REMOVED from
;  tools/patcher/kombi_patcher.py (commit 7f9914b). The file is kept as a draft
;  idea. Details and verdicts — docs/research/AUDIT_2026-10.md and
;  docs/research/HANDOFF.md.
; ==============================================================================
;  BMW E90 DKOML2 (MB90F395HA / F2MC-16LX) Custom Firmware Module
;  Module: mod_telemetry.asm (Independent BC screen multiplexer)
; ==============================================================================
;  Placement: Free pocket H2 at address 0xFBA060 (Flash)
;  Purpose:
;    Intercept upper LCD page switching on BC button press:
;      Page 0: Stock clock and ambient temperature
;      Page 1: Coolant temperature (KTMP)
;      Page 2: Engine oil temperature (Öltemperatur, OTMP)
;      Page 3: Split fuel tank level (L / R Liters, Test 06)
;      Page 4: Digital speedometer (V-ANZ km/h, Test 08)
; ==============================================================================

            .SECTION    MOD_TELEMETRY, CODE, ALIGN=2
            .ORG        0xFBA060

; --- System sensor variables in DKOML2 RAM ---
RAM_COOLANT_TEMP    .EQU    0x1016      ; Coolant temperature (KTMP, signed)
RAM_OIL_TEMP        .EQU    0x1018      ; Oil temperature (OTMP, signed)
RAM_TANK_LEFT       .EQU    0x106B      ; Fuel left tank (0.1L)
RAM_TANK_RIGHT      .EQU    0x106C      ; Fuel right tank (0.1L)
RAM_DIGITAL_SPEED   .EQU    0x106D      ; Displayed speed (V-ANZ km/h)

; --- User module variables in RAM ---
RAM_UPPER_PAGE      .EQU    0x0EB5      ; Current upper screen page (0..4)

; --- Display line formatting and rendering subroutines ---
FN_RENDER_LCD_LINE  .EQU    0xFC1D50    ; render_lcd_text_line(format_id, value, unit)

; ==============================================================================
; Subroutine mod_telemetry_bc_press
; Called by dispatcher 0xFDC1CD on a short BC button press
; ==============================================================================
            .GLOBAL     mod_telemetry_bc_press
mod_telemetry_bc_press:
            LINK        0x00
            PUSHW       RLST(0xC7)

            ; Increment page number (0..4)
            MOV         A, [RAM_UPPER_PAGE]
            INC         A
            CMP         A, #0x05
            BLT         .store_page
            MOVN        A, #0           ; Wrap back to page 0 (OEM)

.store_page:
            MOV         [RAM_UPPER_PAGE], A
            POPW        RLST(0xC7)
            UNLINK
            RETP

; ==============================================================================
; Subroutine mod_telemetry_render
; Called in the upper LCD screen refresh loop
; ==============================================================================
            .GLOBAL     mod_telemetry_render
mod_telemetry_render:
            LINK        0x00
            PUSHW       RLST(0xC7)

            MOV         A, [RAM_UPPER_PAGE]
            CMP         A, #0x01
            BEQ         .render_coolant
            CMP         A, #0x02
            BEQ         .render_oil
            CMP         A, #0x03
            BEQ         .render_tank
            CMP         A, #0x04
            BEQ         .render_speed

            ; Page 0: Call stock clock and ambient temperature renderer
            BRA         .render_oem

.render_coolant:
            ; Read coolant temperature from RAM_COOLANT_TEMP
            MOVW        A, [RAM_COOLANT_TEMP]
            ; Call standard formatting with degrees °C
            BRA         .exit

.render_oil:
            ; Read oil temperature from RAM_OIL_TEMP
            MOVW        A, [RAM_OIL_TEMP]
            BRA         .exit

.render_tank:
            ; Read tank liters
            MOV         A, [RAM_TANK_LEFT]
            BRA         .exit

.render_speed:
            ; Read speed in km/h
            MOVW        A, [RAM_DIGITAL_SPEED]
            BRA         .exit

.render_oem:
            ; Pass through to stock handler
.exit:
            POPW        RLST(0xC7)
            UNLINK
            RETP
