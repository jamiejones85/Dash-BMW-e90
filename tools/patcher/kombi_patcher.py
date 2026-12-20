#!/usr/bin/env python3
"""
BMW E90 Kombi firmware patcher (Fujitsu MB90F395HA, F2MC-16LX).

Contains ONLY patches verified by disassembly (project rule: no guesswork).
Currently this is a single patch -- coolant temperature in BC display mode 0;
bytes and rationale: docs/research/HANDOFF.md, "Final handler bytes" section;
execution check: tools/re/f2mc_mini_emu.py.

Early draft modules (8-speed, telemetry, needle sweep, shift-light) were
removed on 2026-10-24: telemetry and shift-light bytes are not valid
F2MC-16LX code, needle sweep changes nothing on 9283870A and corrupts an
instruction on the other images, and the meaning of 8-speed is not fully
confirmed. Analysis -- HANDOFF.md, "2026-10-24: kombi_patcher.py audit".

Each patch checks the expected original bytes before writing. If even a single
byte does not match (different image, already patched image) -- nothing is
written and no output file is created.

Only a real full cluster dump (.bin, 512 KB, base 0xF80000) read over UART is
accepted as input for writing an output image. No file is generated from .0pa:
.0pa lacks the bootloader (0xFFBFF0-0xFFFFFF) and the 0xFB9FF0-0xFBBFFF region,
which on a live E71 dump (same platform) holds bootloader code; flashing a full
image built from .0pa would wipe the bootloader. .0pa is only suitable for
patch verification (tests).
"""

import sys
import os
import argparse


class PatchError(Exception):
    pass


class MemoryImage:
    def __init__(self, filepath):
        self.filepath = filepath
        self.memory = {}
        self.is_bin = False
        self.load()

    def load(self):
        # Check if file is raw binary (512KB) or Intel HEX (.0pa)
        with open(self.filepath, 'rb') as f:
            first_byte = f.read(1)

        if first_byte != b':' and first_byte != b';':
            # It's a raw binary dump
            self.is_bin = True
            with open(self.filepath, 'rb') as f:
                data = f.read()
            base_address = 0xF80000
            for i, b in enumerate(data):
                self.memory[base_address + i] = b
            print(f"[+] Loaded binary dump: {self.filepath} ({len(data)} bytes, base 0x{base_address:06X})")
            return

        # It's Intel HEX (.0pa)
        base_address = 0
        with open(self.filepath, 'r', errors='ignore') as f:
            for line in f:
                line_str = line.strip()
                if not line_str.startswith(':'):
                    continue
                rec_len = int(line_str[1:3], 16)
                addr = int(line_str[3:7], 16)
                rec_type = int(line_str[7:9], 16)
                data_hex = line_str[9:9 + rec_len * 2]

                if rec_type == 0:  # Data
                    phys = base_address + addr
                    for i in range(rec_len):
                        self.memory[phys + i] = int(data_hex[i*2:(i+1)*2], 16)
                elif rec_type == 4:  # Extended Linear Address
                    base_address = int(data_hex, 16) << 16
                elif rec_type == 2:  # Extended Segment Address
                    base_address = int(data_hex, 16) << 4
        print(f"[+] Loaded .0pa image (Intel HEX): {self.filepath} (bytes in memory: {len(self.memory)})")

    def read_bytes(self, address, n, fill=0xFF):
        # bytes absent from .0pa are erased flash (0xFF), matching save_bin
        return bytes(self.memory.get(address + i, fill) for i in range(n))

    def patch_bytes(self, address, data):
        for i, b in enumerate(data):
            self.memory[address + i] = b

    def save_bin(self, output_filepath, start_addr=0xF80000, size=512*1024):
        """Export contiguous 512KB binary for direct UART Flasher"""
        buf = bytearray(b'\xFF' * size)
        for offset in range(size):
            addr = start_addr + offset
            if addr in self.memory:
                buf[offset] = self.memory[addr]
        with open(output_filepath, 'wb') as f:
            f.write(buf)
        print(f"[+] Exported binary file: {output_filepath} ({len(buf)} bytes)")


class Patch:
    """
    checks -- [(addr, bytes)]: bytes the patch depends on but does not modify.
    writes -- [(addr, old, new)]: bytes to overwrite; old is verified before writing.
    """
    def __init__(self, name, firmware, checks, writes):
        self.name = name
        self.firmware = firmware
        self.checks = checks
        self.writes = writes

    def verify(self, mem):
        problems = []
        expected = [(a, b) for a, b in self.checks] + [(a, old) for a, old, _ in self.writes]
        for addr, want in expected:
            got = mem.read_bytes(addr, len(want))
            if got != want:
                problems.append(f"0x{addr:06X}: expected {want.hex(' ')}, got {got.hex(' ')}")
        return problems

    def apply(self, mem):
        problems = self.verify(mem)
        if problems:
            raise PatchError(
                f"{self.name}: image does not match {self.firmware}, nothing written\n    "
                + "\n    ".join(problems))
        for addr, _, new in self.writes:
            mem.patch_bytes(addr, new)


# BC display mode 0 handler: coolant temp (°C x10) to @RW3-2, decimal-point
# suppression flag = 2 to @RW3-4, exit JMPP 0xFE99A5 (shared dispatcher tail).
# Bytes verbatim from the HANDOFF.md "Final handler bytes" table.
COOLANT_HANDLER_ADDR = 0xFB9FF0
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

# The original entry of the mode 0 default handler (its only reference is
# JMP 0xFE996C at 0xFE97DB) is replaced with a far jump into bank 0xFB.
COOLANT_HOOK_ADDR = 0xFE996C
COOLANT_HOOK = bytes.fromhex("63F09FFB")            # JMPP 0xFB9FF0
COOLANT_HOOK_OLD = bytes.fromhex("571016F1")        # MOVW A,[0x1610]; BNZ (1st byte)

COOLANT_PATCH = Patch(
    name="Coolant temperature on BC display (mode 0)",
    firmware="9213308A (DKOML2)",
    checks=[
        (0xFE97DB, bytes.fromhex("626C99")),        # JMP 0xFE996C in dispatcher 0xFE979E
        (0xFE99A5, bytes.fromhex("7293F6")),        # MOV A,@RW3-0x0A -- JMPP target on exit
    ],
    writes=[
        (COOLANT_HOOK_ADDR, COOLANT_HOOK_OLD, COOLANT_HOOK),
        (COOLANT_HANDLER_ADDR, b'\xFF' * len(COOLANT_HANDLER), COOLANT_HANDLER),
    ],
)

PATCHES = [COOLANT_PATCH]


def apply_all(mem, patches=PATCHES):
    """Verify all patches first, then write -- all or nothing."""
    problems = []
    for p in patches:
        problems += [f"{p.name}: {x}" for x in p.verify(mem)]
    if problems:
        raise PatchError("image does not match, nothing written:\n    " + "\n    ".join(problems))
    for p in patches:
        p.apply(mem)
        print(f"[✓] {p.name} [{p.firmware}]")
        for addr, _, new in p.writes:
            print(f"    0x{addr:06X}: {len(new)} bytes")


LOADER_START, FLASH_END = 0xFFBFF0, 0x1000000


def full_dump_problem(mem):
    """Explain why the input cannot be turned into a flashable image, or None."""
    if not mem.is_bin:
        return "Input is a .0pa file, not a dump: it does not contain the bootloader."
    if len(mem.memory) != 512 * 1024:
        return f"Dump must be exactly 512 KB, got {len(mem.memory)} bytes."
    if all(mem.memory[a] == 0xFF for a in range(LOADER_START, FLASH_END)):
        return "Empty bootloader region 0xFFBFF0-0xFFFFFF -- this is not a full dump."
    return None


def main():
    parser = argparse.ArgumentParser(description="BMW E90 Kombi firmware patcher (verified patches only)")
    parser.add_argument("-i", "--input", required=True, help="full cluster UART dump (.bin, 512 KB)")
    parser.add_argument("-o", "--output-bin", default="kombi_custom_firmware.bin", help="Output binary filename for UART flashing")

    args = parser.parse_args()

    if not os.path.exists(args.input):
        print(f"[-] Error: file {args.input} not found!")
        sys.exit(1)

    mem_image = MemoryImage(args.input)
    problem = full_dump_problem(mem_image)
    if problem:
        print(f"[-] {problem} Output file not created.")
        sys.exit(1)
    try:
        apply_all(mem_image)
    except PatchError as e:
        print(f"[-] {e}")
        sys.exit(1)

    # Save 512KB binary for UART Flasher
    mem_image.save_bin(args.output_bin)


if __name__ == "__main__":
    main()
