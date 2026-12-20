#!/usr/bin/env python3
"""Minimal F2MC-16LX interpreter -- NOT a full CPU emulator.

Covers only the opcodes that actually appear in this project's patches
(currently -- the coolant temperature handler, see docs/research/HANDOFF.md).
Each instruction's semantics are taken from data/languages/F2MC.slaspec
(local clone of the Ghidra specification, see tools/F2MC-16LX/ in the sibling
folder "прошивки приборок") and double-checked by hand. The goal is not to
disassemble firmware (f2mc_disasm.py does that), but to EXECUTE a small
hand-written bytecode fragment and verify it produces the expected memory and
register state before flashing it onto a real chip. If the emulator encounters
an instruction it does not know, it stops with an explicit error instead of
guessing the behavior.
"""
from __future__ import annotations

import argparse


class Flags:
    __slots__ = ("Z", "N", "C", "V")

    def __init__(self) -> None:
        self.Z = self.N = self.C = self.V = 0


class CPU:
    """Register model: AL/AH (16-bit each, combined as 32-bit A for
    MULUW/DIVUW), RW0-RW7 (16-bit), flat memory as dict {addr: byte}."""

    def __init__(self, mem: dict[int, int] | None = None) -> None:
        self.AL = 0
        self.AH = 0
        self.RW = [0] * 8
        self.flags = Flags()
        self.mem = mem if mem is not None else {}
        self.pc = 0
        self.trace: list[str] = []
        self.halted = False

    # ---- memory: explicit reads/writes, no silent guessing ----
    def mb(self, addr: int) -> int:
        return self.mem.get(addr & 0xFFFFFF, 0xFF)  # 0xFF = typical erased flash

    def mw(self, addr: int) -> int:
        return self.mb(addr) | (self.mb(addr + 1) << 8)

    def set_mb(self, addr: int, val: int) -> None:
        self.mem[addr & 0xFFFFFF] = val & 0xFF

    def set_mw(self, addr: int, val: int) -> None:
        self.set_mb(addr, val & 0xFF)
        self.set_mb(addr + 1, (val >> 8) & 0xFF)

    def A(self) -> int:
        return (self.AH << 16) | self.AL  # for MULUW -- "A" as 32-bit

    def zset(self, v: int, width: int = 16) -> None:
        self.flags.Z = 1 if (v & ((1 << width) - 1)) == 0 else 0

    def nset(self, v: int, width: int = 16) -> None:
        self.flags.N = 1 if (v >> (width - 1)) & 1 else 0

    def fetch(self, code: bytes, base: int, n: int) -> bytes:
        off = self.pc - base
        b = code[off:off + n]
        self.pc += n
        return b

    def step(self, code: bytes, base: int) -> None:
        off = self.pc - base
        if off < 0 or off >= len(code):
            raise RuntimeError(f"PC 0x{self.pc:06X} is outside the loaded code range")
        op = code[off]
        start_pc = self.pc
        self.pc += 1

        if op == 0x6C:  # BBC/BBS addr16:bit, rel -- only BBC (op1=4, mode=3) is needed
            b2 = code[off + 1]
            op1 = (b2 >> 5) & 7
            mode = (b2 >> 3) & 3
            bit = b2 & 7
            if mode != 3:
                raise NotImplementedError("0x6C: only addr16 mode (mode=3) is implemented")
            addr = code[off + 2] | (code[off + 3] << 8)
            self.pc = start_pc + 5
            val = self.mb(addr)
            bitval = (val >> bit) & 1
            rel = code[off + 4]
            rel = rel - 256 if rel >= 128 else rel
            target = base + ((self.pc - base + rel) & 0xFFFF)
            if op1 == 4:  # BBC: branch if bit is CLEAR
                taken = bitval == 0
            elif op1 == 5:  # BBS: branch if bit is SET
                taken = bitval == 1
            else:
                raise NotImplementedError(f"0x6C op1={op1} is not implemented")
            self.trace.append(
                f"{start_pc:06X}: {'BBC' if op1==4 else 'BBS'} [{addr:04X}]:{bit} "
                f"(bit={bitval}) -> {'taken' if taken else 'not taken'}"
            )
            if taken:
                self.pc = target

        elif op == 0x52:  # MOV A, addr16
            addr = code[off + 1] | (code[off + 2] << 8)
            self.pc = start_pc + 3
            self.AL = self.mb(addr)
            self.zset(self.AL, 8)
            self.nset(self.AL, 8)
            self.trace.append(f"{start_pc:06X}: MOV A,[{addr:04X}] -> A=0x{self.AL:02X}")

        elif op == 0x2A:  # CBNE A, imm8, rel
            imm8 = code[off + 1]
            rel = code[off + 2]
            rel = rel - 256 if rel >= 128 else rel
            self.pc = start_pc + 3
            target = base + ((self.pc - base + rel) & 0xFFFF)
            taken = (self.AL & 0xFF) != imm8
            self.trace.append(
                f"{start_pc:06X}: CBNE A,0x{imm8:02X} (A=0x{self.AL:02X}) -> "
                f"{'taken' if taken else 'not taken'}"
            )
            if taken:
                self.pc = target

        elif op == 0x4A:  # MOVW A, imm16
            imm16 = code[off + 1] | (code[off + 2] << 8)
            self.pc = start_pc + 3
            self.AL = imm16
            self.zset(self.AL)
            self.nset(self.AL)
            self.trace.append(f"{start_pc:06X}: MOVW A,0x{imm16:04X}")

        elif op == 0x39:  # SUBW A, imm16  (AL = AL - imm16, per spec)
            imm16 = code[off + 1] | (code[off + 2] << 8)
            self.pc = start_pc + 3
            res = (self.AL - imm16) & 0xFFFF
            self.flags.C = 1 if self.AL < imm16 else 0
            self.AL = res
            self.zset(self.AL)
            self.nset(self.AL)
            self.trace.append(f"{start_pc:06X}: SUBW A,0x{imm16:04X} -> A=0x{self.AL:04X}")

        elif 0xD0 <= op <= 0xDF:  # MOVN A, #imm4  (AH=AL; AL=imm)
            imm = op & 0xF
            self.pc = start_pc + 1
            self.AH = self.AL
            self.AL = imm
            self.flags.N = 0
            self.zset(self.AL)
            self.trace.append(f"{start_pc:06X}: MOVN A,#{imm} -> AH=0x{self.AH:04X} AL=0x{self.AL:04X}")

        elif op == 0x2F:  # MULUW A  (32-bit A = zext(AH) * zext(AL))
            self.pc = start_pc + 1
            prod = (self.AH & 0xFFFF) * (self.AL & 0xFFFF)
            self.AH = (prod >> 16) & 0xFFFF
            self.AL = prod & 0xFFFF
            self.trace.append(f"{start_pc:06X}: MULUW A -> AH:AL=0x{self.AH:04X}:{self.AL:04X} (={prod})")

        elif op == 0xCB:  # MOVW @RW3+d8, A
            d8 = code[off + 1]
            self.pc = start_pc + 2
            addr = frame_slot(self.RW[3], d8)
            self.set_mw(addr, self.AL)
            self.trace.append(
                f"{start_pc:06X}: MOVW @RW3+0x{d8:02X},A -> "
                f"mem[0x{addr:04X}]=0x{self.AL:04X}"
            )

        elif op == 0x60:  # BRA rel
            rel = code[off + 1]
            rel = rel - 256 if rel >= 128 else rel
            self.pc = start_pc + 2
            target = base + ((self.pc - base + rel) & 0xFFFF)
            self.trace.append(f"{start_pc:06X}: BRA -> 0x{target:06X}")
            self.pc = target

        elif op == 0x63:  # JMPP addr24
            addr = code[off + 1] | (code[off + 2] << 8) | (code[off + 3] << 16)
            self.pc = start_pc + 4
            self.trace.append(f"{start_pc:06X}: JMPP 0x{addr:06X}")
            self.pc = addr
            self.halted = True  # leaving the loaded fragment -- beyond is not our code

        else:
            raise NotImplementedError(
                f"Opcode 0x{op:02X} at address 0x{start_pc:06X} is not implemented in the mini-emulator"
            )


def frame_slot(rw3: int, d8: int) -> int:
    """Address `@RW3+d8` -- d8 is SIGNED (F2MC.slaspec: `d8 = (0,7) signed;`).
    0xFE/0xFC etc. are -2/-4, not +254/+252. Easy to mix up (I made that
    exact mistake in the first draft of the check code below) -- kept as a
    separate function so this arithmetic is not duplicated or allowed to drift."""
    d8s = d8 - 256 if d8 >= 128 else d8
    return (rw3 + d8s) & 0xFFFFFF


def run(code: bytes, base: int, cpu: CPU, max_steps: int = 200) -> CPU:
    cpu.pc = base
    steps = 0
    while not cpu.halted and (cpu.pc - base) < len(code) and steps < max_steps:
        cpu.step(code, base)
        steps += 1
    if steps >= max_steps:
        raise RuntimeError("step limit exceeded -- looks like an infinite loop")
    return cpu


COOLANT_HANDLER = bytes.fromhex(
    "6C98B92806"      # FB9FF0: BBC [0x28B9]:0, FB9FFB
    "523A41"          # FB9FF5: MOV A,[0x413A]
    "2AFF07"          # FB9FF8: CBNE A,0xFF, FBA002
    "4AFEFF"          # FB9FFB: MOVW A,0xFFFE           (.no_data)
    "CBFE"            # FB9FFE: MOVW @RW3+0xFE,A
    "600A"            # FBA000: BRA FBA00C
    "523A41"          # FBA002: MOV A,[0x413A]          (.have_data)
    "393000"          # FBA005: SUBW A,0x0030
    "DA"              # FBA008: MOVN A,#10
    "2F"              # FBA009: MULUW A
    "CBFE"            # FBA00A: MOVW @RW3+0xFE,A
    "D2"              # FBA00C: MOVN A,#2               (.common)
    "CBFC"            # FBA00D: MOVW @RW3+0xFC,A
    "63A599FE"        # FBA00F: JMPP 0xFE99A5
)
HANDLER_BASE = 0xFB9FF0


def make_cpu(raw_temp: int | None, valid: bool) -> CPU:
    cpu = CPU()
    cpu.RW[3] = 0x2000  # arbitrary frame base -- in reality a stack address;
                        # only offsets from it matter for the test
    cpu.set_mb(0x413A, raw_temp if raw_temp is not None else 0xFF)
    # [0x28B9] bit 0 = validity flag
    cur = cpu.mb(0x28B9)
    cpu.set_mb(0x28B9, (cur | 1) if valid else (cur & ~1))
    return cpu


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--raw", type=lambda x: int(x, 0), default=0x74,
                     help="raw byte [0x413A] (default 0x74=116 -> 68°C)")
    ap.add_argument("--invalid", action="store_true",
                     help="simulate 'no data' (validity flag = 0)")
    ap.add_argument("--quiet", action="store_true", help="do not print execution trace")
    args = ap.parse_args()

    cpu = make_cpu(args.raw, valid=not args.invalid)
    run(COOLANT_HANDLER, HANDLER_BASE, cpu)

    if not args.quiet:
        for line in cpu.trace:
            print(line)
        print()

    result_val = cpu.mw(frame_slot(cpu.RW[3], 0xFE))
    result_dec_flag = cpu.mw(frame_slot(cpu.RW[3], 0xFC))
    print(f"Result: mem[@RW3+0xFE] = 0x{result_val:04X} ({result_val if result_val < 0x8000 else result_val-0x10000})")
    print(f"        mem[@RW3+0xFC] = 0x{result_dec_flag:04X} (2 = decimal point suppressed)")
    print(f"        PC after exiting fragment = 0x{cpu.pc:06X} "
          f"({'ok, = 0xFE99A5' if cpu.pc == 0xFE99A5 else 'ERROR, expected 0xFE99A5'})")

    if args.invalid or args.raw == 0xFF:
        # 0xFF also means "no data" (CAN signal not received), even if the
        # validity flag is not cleared separately -- the handler checks both
        # conditions (BBC on flag, then CBNE against 0xFF).
        ok = result_val == 0xFFFE
        print(f"Check 'no data': {'OK' if ok else 'ERROR'} (expected 0xFFFE)")
    else:
        expected_c = args.raw - 48
        expected_stored = (expected_c * 10) & 0xFFFF
        ok = result_val == expected_stored
        print(f"Check: raw=0x{args.raw:02X}={args.raw} -> {expected_c}°C x10 = {expected_stored} "
              f"({'OK' if ok else 'ERROR'})")
    return 0 if ok and result_dec_flag == 2 and cpu.pc == 0xFE99A5 else 1


if __name__ == "__main__":
    raise SystemExit(main())
