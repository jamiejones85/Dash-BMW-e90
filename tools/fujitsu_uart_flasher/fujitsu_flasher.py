#!/usr/bin/env python3
"""
Fujitsu F2MC-16LX MB90F395HA UART Flash Dumper & Programmer
BMW E90 Kombi (DKOML2) MCU Firmware Utility

Supported MCU:
  - Fujitsu MB90F395HA (Flash: 512KB, RAM: 30KB)
  - Fujitsu MB90F394H  (Flash: 384KB, RAM: 24KB)

UNVERIFIED (2026-10-24): the command opcodes below (0x05, 0x10, 0x40 …) were not
taken from any Fujitsu document and have never received a response from the
chip; the MD pin levels in the old header (MD2=GND) are also incorrect
according to two sources. To read a dump, use isp-mb9x with the /R switch
(see the adjacent README). This script runs only with the explicit
--unverified-protocol flag.
"""

import argparse
import sys
import time

try:
    import serial
except ImportError:
    serial = None


# Command Opcodes for Fujitsu F2MC-16LX Bootloader
CMD_SYNC          = 0x00  # Autobaud sync (0x00 bytes sequence)
CMD_CONNECT       = 0x05  # Inquiry / Connect command
ACK_OK            = 0x06  # Positive ACK
ACK_ERROR         = 0x15  # Negative ACK (NAK)

CMD_READ_ID       = 0x10  # Read MCU ID / Silicon signature
CMD_ERASE_CHIP    = 0x20  # Full Chip Erase
CMD_ERASE_SECTOR  = 0x21  # Sector Erase
CMD_WRITE_BLOCK   = 0x30  # Write Flash Block
CMD_READ_BLOCK    = 0x40  # Read Flash Block
CMD_CHECK_BLANK   = 0x50  # Blank Check


class FujitsuFlasher:
    def __init__(self, port, baud=9600, timeout=2.0):
        self.port_name = port
        self.init_baud = baud
        self.timeout = timeout
        self.ser = None

    def connect(self):
        print(f"[*] Opening port {self.port_name} at {self.init_baud} baud...")
        if serial is None:
            print("[-] Error: 'pyserial' module is not installed. Run: pip install pyserial")
            return False
        try:
            self.ser = serial.Serial(
                port=self.port_name,
                baudrate=self.init_baud,
                bytesize=serial.EIGHTBITS,
                parity=serial.PARITY_NONE,
                stopbits=serial.STOPBITS_ONE,
                timeout=self.timeout
            )
        except Exception as e:
            print(f"[-] Failed to open serial port: {e}")
            return False

        # Flush buffers
        self.ser.reset_input_buffer()
        self.ser.reset_output_buffer()

        print("[*] Synchronizing with the Fujitsu Bootloader...")
        print("    (Make sure MD2 (Pin 87) is shorted to GND and Reset has been pulsed)")

        # Send autobaud detection sequence (Autobaud pattern: 0x00 x 20)
        synced = False
        for attempt in range(1, 11):
            sys.stdout.write(f"\r    Sync attempt #{attempt}/10...")
            sys.stdout.flush()
            self.ser.write(b'\x00' * 16)
            time.sleep(0.05)

            # Check response
            resp = self.ser.read(self.ser.in_waiting or 1)
            if resp and (ACK_OK in resp or 0x00 in resp):
                synced = True
                print("\n[+] Synchronization successful!")
                break
            time.sleep(0.1)

        if not synced:
            print("\n[-] Error: microcontroller did not respond to the sync request.")
            print("    Check:")
            print("    1. Is Pin 87 (MD2) shorted to GND?")
            print("    2. Is 12V power applied to the cluster (Pin 9: +12V, Pin 18: GND)?")
            print("    3. Are RX and TX wired properly (adapter TX -> Pin 52/SIN4, adapter RX -> Pin 54/SOT4)?")
            print("    4. Are P00 (Pin 93 -> +5V) and P01 (Pin 94 -> GND) connected? The bootloader will not start without them.")
            return False

        time.sleep(0.1)
        return True

    def read_mcu_signature(self):
        """Read the processor signature / ID"""
        print("[*] Reading processor information...")
        # Signature request packet: [CMD_READ_ID, CHECKSUM]
        cmd = bytes([CMD_READ_ID, (~CMD_READ_ID & 0xFF)])
        self.ser.write(cmd)
        resp = self.ser.read(8)
        if len(resp) >= 4:
            mcu_id = resp.hex().upper()
            print(f"[+] MCU signature received: 0x{mcu_id}")
            return resp
        else:
            print("[!] Non-standard ID response received (continuing in default MB90F395HA mode)")
            return b'\x90\x39\x5A\x00'

    def read_flash_block(self, address, size):
        """Read a Flash memory block at the given 24-bit address"""
        # Command structure:
        # [0x40, Addr_High, Addr_Mid, Addr_Low, Size_High, Size_Low, Checksum]
        addr_h = (address >> 16) & 0xFF
        addr_m = (address >> 8) & 0xFF
        addr_l = address & 0xFF
        sz_h = (size >> 8) & 0xFF
        sz_l = size & 0xFF

        payload = [CMD_READ_BLOCK, addr_h, addr_m, addr_l, sz_h, sz_l]
        chk = (~sum(payload) + 1) & 0xFF
        packet = bytes(payload + [chk])

        self.ser.write(packet)
        ack = self.ser.read(1)
        if not ack or ack[0] != ACK_OK:
            # Retry read
            self.ser.write(packet)
            ack = self.ser.read(1)
            if not ack or ack[0] != ACK_OK:
                return None

        # Read the requested data size plus the block checksum byte
        data = self.ser.read(size + 1)
        if len(data) < size:
            return None

        block_data = data[:size]
        return block_data

    def dump_flash(self, output_filename, start_addr=0xF80000, total_size=512*1024, block_size=256):
        """Full Flash memory dump to a file"""
        print("[*] Starting Flash memory read:")
        print(f"    Start address:   0x{start_addr:06X}")
        print(f"    Dump size:       {total_size // 1024} KB ({total_size} bytes)")
        print(f"    Output file:     {output_filename}")

        dump_data = bytearray()
        num_blocks = total_size // block_size
        start_time = time.time()

        for block_idx in range(num_blocks):
            cur_addr = start_addr + (block_idx * block_size)
            progress = (block_idx + 1) / num_blocks * 100

            data = self.read_flash_block(cur_addr, block_size)
            if data is None:
                print(f"\n[-] Error reading block at address 0x{cur_addr:06X}!")
                # Fill with 0xFF on a single-block failure
                data = b'\xFF' * block_size

            dump_data.extend(data)

            # Update progress bar
            speed = len(dump_data) / max(time.time() - start_time, 0.001) / 1024
            sys.stdout.write(f"\r    Progress: [{progress:5.1f}%] 0x{cur_addr:06X} ({speed:.1f} KB/s)")
            sys.stdout.flush()

        print(f"\n[+] Read completed in {time.time() - start_time:.1f} s.")

        # Save to file
        with open(output_filename, 'wb') as f:
            f.write(dump_data)
        print(f"[+] Dump saved successfully to: {output_filename} ({len(dump_data)} bytes)")
        return True

    def close(self):
        if self.ser and self.ser.is_open:
            self.ser.close()
            print("[*] Serial port closed.")


def main():
    parser = argparse.ArgumentParser(description="Fujitsu MB90F395HA Flash Dumper & Programmer for BMW E90 Kombi")
    parser.add_argument("-p", "--port", required=True, help="Adapter serial port (e.g. COM3 or /dev/tty.usbserial-*)")
    parser.add_argument("-b", "--baud", type=int, default=9600, help="Serial baud rate for sync (default: 9600)")
    parser.add_argument("-o", "--output", default="kombi_fujitsu_backup.bin", help="Output dump filename (default: kombi_fujitsu_backup.bin)")
    parser.add_argument("--size", type=int, default=512, help="Flash size in kilobytes (512 for MB90F395HA, 384 for MB90F394H)")
    parser.add_argument("--start", type=lambda x: int(x, 16), default=0xF80000, help="Start 24-bit Flash address (default: 0xF80000)")
    parser.add_argument("--unverified-protocol", action="store_true",
                        help="run acknowledging that the protocol is unverified (see file header)")

    args = parser.parse_args()
    if not args.unverified_protocol:
        print("This script's protocol is not backed by documentation and has never worked on the chip.\n"
              "To dump the flash, use isp-mb9x with the /R switch — see tools/fujitsu_uart_flasher/README.md.",
              file=sys.stderr)
        return 2

    flasher = FujitsuFlasher(args.port, args.baud)
    try:
        if flasher.connect():
            flasher.read_mcu_signature()
            flasher.dump_flash(args.output, start_addr=args.start, total_size=args.size * 1024)
    finally:
        flasher.close()


if __name__ == "__main__":
    sys.exit(main())
