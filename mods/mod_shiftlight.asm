; ==============================================================================
;  ⚠⚠⚠  UNVERIFIED DRAFT — DO NOT FLASH  ⚠⚠⚠  (audit 2026-10-24)
;  This module is NOT confirmed by disassembly and is partially DISPROVEN:
;    * 0xFF2843 is a real function, but its "bars(level,max)" semantics are NOT
;      verified (docs/research/HANDOFF.md);
;    * the RPM thresholds below are made up: no such constants exist in the
;      image, and this file contradicts mods/README.md on the values themselves;
;    * RAM[0x0B2A] == 'M' is unconfirmed (at the analyzed site only '<' / '>' /
;      space are written there).
;  For this reason, the module has already been REMOVED from
;  tools/patcher/kombi_patcher.py (commit 7f9914b). The file is kept as a draft
;  idea. Details and verdicts — docs/research/AUDIT_2026-10.md and
;  docs/research/HANDOFF.md.
; ==============================================================================
;  BMW E90 DKOML2 (MB90F395HA / F2MC-16LX) Custom Firmware Module
;  Module: mod_shiftlight.asm (Progressive Shift-Light on ACC lamps)
; ==============================================================================
;  Placement: Free pocket H2 at address 0xFB9FF0 (Flash)
;  Purpose:
;    In manual transmission mode [M], lights up ACC distance bars based on RPM:
;      < 4000 RPM  -> all bars off
;      4000..4499  -> 1st bar (bottom)
;      4500..4999  -> 2 bars
;      5000..5199  -> 3 bars
;      >= 5200     -> STROBE (all 4 bars + side rails at ~10 Hz)
;    Car icon (ID 0x24) is forcibly disabled per user specification.
; ==============================================================================

            .SECTION    MOD_SHIFTLIGHT, CODE, ALIGN=2
            .ORG        0xFB9FF0

; --- Entry points of stock cluster subroutines ---
FN_SET_TELLTALE     .EQU    0xFD47ED    ; (state, id) -> lamp control
FN_SET_ACC_BARS     .EQU    0xFF2843    ; (bar_level, max_bars) -> draw bars

; --- ACC lamp identifiers ---
ID_ACC_CAR          .EQU    0x24        ; ACC car silhouette (unused)
ID_ACC_ROAD         .EQU    0x25        ; Side lane lines

; --- DKOML2 RAM buffers ---
RAM_GEAR_CHAR1      .EQU    0x0B2A      ; First character of mode ('M', 'D', 'P', 'R')
RAM_BLINK_STATE     .EQU    0x0EB4      ; Free byte for strobe half-period flag

; ==============================================================================
; Subroutine mod_shiftlight_tick
; Called from the main CAN 0x0AA tachometer processing loop
; Input: RW0 = Current engine speed (RPM) in 1/min
; ==============================================================================
            .GLOBAL     mod_shiftlight_tick
mod_shiftlight_tick:
            LINK        0x00
            PUSHW       RLST(0xC7)      ; Save registers RW0-RW2, RW4-RW6

            ; 1. Check gearbox mode: is manual mode [M] active?
            ;    Character 'M' has ASCII code 0x4D.
            MOV         A, [RAM_GEAR_CHAR1]
            CMP         A, #0x4D
            BNE         .acc_all_off    ; If not in 'M' mode -> turn off bars

            ; 2. Check engine RPM thresholds (input value in RW0)
            MOVW        A, RW0

            ; --- Threshold 4: Strobe (>= 5200 RPM) ---
            CMPW        A, #5200
            BGE         .stage_strobe

            ; --- Threshold 3: 3 bars (>= 5000 RPM) ---
            CMPW        A, #5000
            BGE         .stage_3_bars

            ; --- Threshold 2: 2 bars (>= 4500 RPM) ---
            CMPW        A, #4500
            BGE         .stage_2_bars

            ; --- Threshold 1: 1 bar (>= 4000 RPM) ---
            CMPW        A, #4000
            BGE         .stage_1_bar

            ; --- RPM below 4000 -> Turn everything off ---
            BRA         .acc_all_off

; ------------------------------------------------------------------------------
; Stage handlers
; ------------------------------------------------------------------------------

.stage_1_bar:
            ; Turn off side rails (ID 0x25, state 0)
            MOVN        A, #0
            PUSHW       A
            MOV         A, #ID_ACC_ROAD
            PUSHW       A
            CALLP       [FN_SET_TELLTALE]
            ADD         SSP, #0x04

            ; Light up 1 bar: FN_SET_ACC_BARS(1, 4)
            MOVN        A, #4           ; MAX_BARS = 4
            PUSHW       A
            MOVN        A, #1           ; LEVEL = 1
            PUSHW       A
            CALLP       [FN_SET_ACC_BARS]
            ADD         SSP, #0x04
            BRA         .exit

.stage_2_bars:
            ; Turn off side rails
            MOVN        A, #0
            PUSHW       A
            MOV         A, #ID_ACC_ROAD
            PUSHW       A
            CALLP       [FN_SET_TELLTALE]
            ADD         SSP, #0x04

            ; Light up 2 bars: FN_SET_ACC_BARS(2, 4)
            MOVN        A, #4
            PUSHW       A
            MOVN        A, #2           ; LEVEL = 2
            PUSHW       A
            CALLP       [FN_SET_ACC_BARS]
            ADD         SSP, #0x04
            BRA         .exit

.stage_3_bars:
            ; Turn off side rails
            MOVN        A, #0
            PUSHW       A
            MOV         A, #ID_ACC_ROAD
            PUSHW       A
            CALLP       [FN_SET_TELLTALE]
            ADD         SSP, #0x04

            ; Light up 3 bars: FN_SET_ACC_BARS(3, 4)
            MOVN        A, #4
            PUSHW       A
            MOVN        A, #3           ; LEVEL = 3
            PUSHW       A
            CALLP       [FN_SET_ACC_BARS]
            ADD         SSP, #0x04
            BRA         .exit

.stage_strobe:
            ; Invert the blink half-period byte for the strobe
            MOV         A, [RAM_BLINK_STATE]
            XOR         A, #0x01
            MOV         [RAM_BLINK_STATE], A
            CMP         A, #0x01
            BNE         .acc_all_off    ; In the "off" phase, turn everything off

            ; In the "on" phase, light up the side rails and all 4 bars!
            MOVN        A, #1
            PUSHW       A
            MOV         A, #ID_ACC_ROAD
            PUSHW       A
            CALLP       [FN_SET_TELLTALE]
            ADD         SSP, #0x04

            MOVN        A, #4
            PUSHW       A
            MOVN        A, #4           ; LEVEL = 4 (all bars)
            PUSHW       A
            CALLP       [FN_SET_ACC_BARS]
            ADD         SSP, #0x04
            BRA         .exit

.acc_all_off:
            ; Turn off side rails
            MOVN        A, #0
            PUSHW       A
            MOV         A, #ID_ACC_ROAD
            PUSHW       A
            CALLP       [FN_SET_TELLTALE]
            ADD         SSP, #0x04

            ; Turn off all bars: FN_SET_ACC_BARS(0, 4)
            MOVN        A, #4
            PUSHW       A
            MOVN        A, #0           ; LEVEL = 0
            PUSHW       A
            CALLP       [FN_SET_ACC_BARS]
            ADD         SSP, #0x04

.exit:
            POPW        RLST(0xC7)
            UNLINK
            RETP
