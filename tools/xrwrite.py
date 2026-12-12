#!/usr/bin/env python3
"""Flash an image to an XRADIO XR872 over BROM UART, persistently.

The stock phoenixMC CLI renegotiates the transport baud and re-syncs per
operation, which is unreliable on a CH340. This keeps one session and drives
erase/write directly.

Protocol (from BK7231GUIFlashTool XRRomFlasherBase.cs):
  erase : opcode 0x19, mode(0x01=4K, 0x03=64K) + addr
  write : opcode 0x1B, sectorIndex/sectorCount/dataChecksum, then raw data
  sector: 0x200 bytes, payload checksum = ~sum16(LE16 words of data)
"""
import sys
import time

from xrflash import (
    XRFlash, build_packet, checksum, SECTOR_SIZE, OP_READ,
)

OP_ERASE = 0x19
OP_WRITE = 0x1B

ERASE_4K = 0x01
ERASE_64K = 0x03

CHUNK = 0x4000          # 16 KB = 32 sectors per write command


def build_erase(addr, mode):
    pre = bytes([mode]) + addr.to_bytes(4, "little")
    wire = bytes([mode]) + addr.to_bytes(4, "big")
    return build_packet(OP_ERASE, pre, wire)


def build_write(sector_index, sector_count, csum):
    pre = (sector_index.to_bytes(4, "little")
           + sector_count.to_bytes(4, "little")
           + csum.to_bytes(2, "little"))
    wire = (sector_index.to_bytes(4, "big")
            + sector_count.to_bytes(4, "big")
            + csum.to_bytes(2, "big"))
    return build_packet(OP_WRITE, pre, wire)


def erase_4k(dev, addr, retries=6):
    for attempt in range(1, retries + 1):
        try:
            dev.ser.write(build_erase(addr, ERASE_4K))
            dev.ser.flush()
            resp = dev._read_response(2000, 1000)
            if resp["error"]:
                raise IOError("erase error flag")
            return
        except Exception as e:
            if attempt == retries:
                raise IOError(f"erase 0x{addr:X} failed: {e}")
            dev._drain(20, 80)
            if attempt % 2 == 0:
                dev.resync()


def write_chunk(dev, sector_index, data, retries=6):
    csum = checksum(data)
    nsec = len(data) // SECTOR_SIZE
    for attempt in range(1, retries + 1):
        try:
            ack = dev._exec(build_write(sector_index, nsec, csum), 3000, 1000)
            if ack["error"]:
                raise IOError("write cmd error")
            dev.ser.write(data)
            dev.ser.flush()
            final = dev._read_response(10000, 1000)
            if final["error"]:
                raise IOError("write data error")
            return
        except Exception as e:
            if attempt == retries:
                raise IOError(f"write sector {sector_index} failed: {e}")
            dev._drain(20, 80)
            if attempt % 2 == 0:
                dev.resync()


def flash_image(path, base=0, erase_only=False):
    data = open(path, "rb").read()
    print(f"image {path}: {len(data)} bytes")

    dev = XRFlash("/dev/ttyUSB0").connect()
    try:
        # pad up to a whole sector
        pad = (-len(data)) % SECTOR_SIZE
        if pad:
            data += b"\xff" * pad

        start = base & ~(0x1000 - 1)
        end = (base + len(data) + 0xFFF) & ~0xFFF

        print(f"erasing 0x{start:X}..0x{end:X}")
        t0 = time.time()
        addr = start
        while addr < end:
            erase_4k(dev, addr)
            addr += 0x1000
            if (addr - start) % (16 * 0x1000) == 0:
                print(f"  erased {addr - start}/{end - start}", flush=True)
        print(f"erase done in {time.time()-t0:.1f}s")

        if erase_only:
            print("erase-only requested; stopping")
            return 0

        print("writing...")
        t1 = time.time()
        off = 0
        while off < len(data):
            chunk = data[off:off + CHUNK]
            if len(chunk) < SECTOR_SIZE:
                chunk = chunk + b"\xff" * (SECTOR_SIZE - len(chunk))
            sector_index = (base + off) // SECTOR_SIZE
            write_chunk(dev, sector_index, chunk)
            off += len(chunk)
            if off % (64 * 1024) == 0:
                rate = off / max(0.001, time.time() - t1) / 1024
                print(f"  {off}/{len(data)} ({100.0*off/len(data):5.1f}%) {rate:5.1f} KB/s",
                      flush=True)
        print(f"write done in {time.time()-t1:.1f}s")
        return 0
    finally:
        dev.close()


if __name__ == "__main__":
    path = sys.argv[1]
    base = int(sys.argv[2], 0) if len(sys.argv) > 2 else 0
    sys.exit(flash_image(path, base))
