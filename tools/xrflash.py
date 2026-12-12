#!/usr/bin/env python3
"""Minimal XRADIO (XR872/XR806/XR809) BROM flash client over UART.

Implements the PhoenixMC "BROM" protocol as used by BK7231GUIFlashTool
(Flashers/XRBaseFlasher.cs + XRRomFlasherBase.cs).

Why this exists: the stock `phoenixMC` CLI does a full
enter-download-mode + synchronise handshake per invocation, which makes a
whole-flash dump slow and flaky. This keeps one session open and reads
sectors back-to-back, re-syncing only when a transfer actually fails.

Protocol summary
  * enter download mode: 0x0A "upgrade" 0x0A 0x00   (app -> BROM)
  * sync:                0x55  ->  "OK"
  * packet: "BROM" flags req csum(BE16) len(BE32) opcode payload(BE)
            csum = ~sum16(LE16 words of the pre-wire packet)
  * read : opcode 0x1A, payload sectorIndex(BE32) sectorCount(BE32)
  * flash sector size 0x200
"""
import sys
import time

import serial

BROM_ROM_BAUD = 115200
SECTOR_SIZE = 0x200

OP_READ32 = 0x04
OP_READ_MEMORY = 0x08
OP_CHANGE_BAUD = 0x10
OP_READ = 0x1A

BROM_HOST_FLAGS = 0x04
BROM_HOST_QUERY = 0x00
BROM_HOST_PAYLOAD = 0x01
BROM_FLAG_ERROR = 0x01

GET_FLASH_ID_PKT = bytes(
    [0x42, 0x52, 0x4F, 0x4D, 0x04, 0x00, 0x60, 0x51, 0x00, 0x00, 0x00, 0x01, 0x18]
)
GET_CHIP_TYPE_PKT = bytes(
    [0x42, 0x52, 0x4F, 0x4D, 0x04, 0x00, 0x60, 0x52, 0x00, 0x00, 0x00, 0x01, 0x17]
)


def checksum(data):
    """~sum of little-endian 16-bit words."""
    s = 0
    n = len(data)
    i = 0
    while i + 1 < n:
        s = (s + (data[i] | (data[i + 1] << 8))) & 0xFFFF
        i += 2
    if n & 1:
        s = (s + data[n - 1]) & 0xFFFF
    return (~s) & 0xFFFF


def build_packet(opcode, pre=b"", wire=b"", req=BROM_HOST_QUERY):
    logical_len = 1 + len(pre)

    hdr = bytearray(12 + logical_len)
    hdr[0:4] = b"BROM"
    hdr[4] = BROM_HOST_FLAGS
    hdr[5] = req
    hdr[8] = logical_len & 0xFF
    hdr[9] = (logical_len >> 8) & 0xFF
    hdr[10] = (logical_len >> 16) & 0xFF
    hdr[11] = (logical_len >> 24) & 0xFF
    hdr[12] = opcode
    if pre:
        hdr[13:13 + len(pre)] = pre

    cs = checksum(bytes(hdr))

    out = bytearray(12 + logical_len)
    out[0:4] = b"BROM"
    out[4] = BROM_HOST_FLAGS
    out[5] = req
    out[6] = (cs >> 8) & 0xFF
    out[7] = cs & 0xFF
    out[8] = (logical_len >> 24) & 0xFF
    out[9] = (logical_len >> 16) & 0xFF
    out[10] = (logical_len >> 8) & 0xFF
    out[11] = logical_len & 0xFF
    out[12] = opcode
    if wire:
        out[13:13 + len(wire)] = wire
    return bytes(out)


def build_read_packet(sector_index, sector_count, req=BROM_HOST_QUERY):
    pre = sector_index.to_bytes(4, "little") + sector_count.to_bytes(4, "little")
    wire = sector_index.to_bytes(4, "big") + sector_count.to_bytes(4, "big")
    return build_packet(OP_READ, pre, wire, req)


def build_change_baud_packet(new_baud):
    val = new_baud | 0x03000000
    pre = val.to_bytes(4, "little")
    wire = val.to_bytes(4, "big")
    return build_packet(OP_CHANGE_BAUD, pre, wire)


class XRFlash:
    def __init__(self, port, baud=921600, verbose=True):
        self.port = port
        self.target_baud = baud
        self.verbose = verbose
        self.ser = None
        self.brom_version = None
        self.flash_id = None
        self.flash_size = None
        self.chip_type = None

    def log(self, msg):
        if self.verbose:
            print(msg, flush=True)

    # -- low level -------------------------------------------------------
    def _drain(self, quiet_ms=60, hard_ms=300):
        t0 = time.time()
        last = t0
        while (time.time() - t0) * 1000 < hard_ms:
            n = self.ser.in_waiting
            if n:
                self.ser.read(n)
                last = time.time()
            elif (time.time() - last) * 1000 >= quiet_ms:
                break
            else:
                time.sleep(0.005)

    def _read_exact(self, count, timeout_ms):
        buf = bytearray()
        deadline = time.time() + timeout_ms / 1000.0
        while len(buf) < count and time.time() < deadline:
            n = self.ser.in_waiting
            if n:
                buf += self.ser.read(min(n, count - len(buf)))
            else:
                time.sleep(0.001)
        return bytes(buf)

    def _read_response(self, header_timeout_ms=4000, payload_timeout_ms=4000,
                       max_payload=0x4000):
        hdr = self._read_exact(12, header_timeout_ms)
        if len(hdr) < 12:
            raise IOError(f"BROM header incomplete ({len(hdr)}/12)")
        if hdr[0:4] != b"BROM":
            raise IOError(f"BROM magic mismatch: {hdr[0:4].hex()}")
        flags = hdr[4]
        brom = hdr[5]
        cs = (hdr[6] << 8) | hdr[7]
        plen = (hdr[8] << 24) | (hdr[9] << 16) | (hdr[10] << 8) | hdr[11]
        if plen < 0 or plen > max_payload:
            raise IOError(f"BROM payload length {plen} exceeds ceiling {max_payload}")
        self.brom_version = brom
        payload = b""
        if plen:
            payload = self._read_exact(plen, payload_timeout_ms)
            if len(payload) < plen:
                raise IOError(f"BROM payload incomplete ({len(payload)}/{plen})")
        return {"flags": flags, "brom": brom, "checksum": cs,
                "payload": payload, "error": bool(flags & BROM_FLAG_ERROR)}

    def _exec(self, pkt, header_timeout_ms=4000, payload_timeout_ms=4000,
              sleep_before_read=0.0):
        self.ser.write(pkt)
        self.ser.flush()
        if sleep_before_read:
            time.sleep(sleep_before_read)
        return self._read_response(header_timeout_ms, payload_timeout_ms)

    # -- session ---------------------------------------------------------
    def open(self):
        self.ser = serial.Serial(self.port, BROM_ROM_BAUD, timeout=0.05,
                                 write_timeout=5)
        self.ser.reset_input_buffer()
        self.ser.reset_output_buffer()
        return self

    def close(self):
        if self.ser and self.ser.is_open:
            # Leave the ROM back at its power-on baud so the next session
            # (or phoenixMC) can talk to it at 115200.
            try:
                if self.ser.baudrate != BROM_ROM_BAUD:
                    self.ser.write(build_change_baud_packet(BROM_ROM_BAUD))
                    self.ser.flush()
                    time.sleep(0.06)
                    self.ser.baudrate = BROM_ROM_BAUD
                    time.sleep(0.04)
            except Exception:
                pass
            try:
                self.ser.close()
            except Exception:
                pass

    def enter_download_mode(self, attempts=3):
        """Send the app-level 'upgrade' command so the SoC reboots into BROM."""
        for i in range(attempts):
            self._drain(quiet_ms=40, hard_ms=120)
            self.ser.write(b"\x0a" + b"upgrade" + b"\x0a\x00")
            self.ser.flush()
            time.sleep(0.12)
            resp = self._drain(quiet_ms=40, hard_ms=200)
            if self.sync(attempts_per_call=6):
                self.log("entered download mode")
                return True
            self.log(f"upgrade handshake attempt {i + 1} did not sync")
        return False

    def sync(self, attempts_per_call=10):
        for _ in range(attempts_per_call):
            self._drain()
            self.ser.write(b"\x55")
            self.ser.flush()
            reply = self._read_exact(2, 1500)
            if reply == b"OK":
                self._drain()
                return True
        return False

    def identify(self):
        resp = self._exec(GET_FLASH_ID_PKT, 1500, 1500)
        if resp["error"] or len(resp["payload"]) < 3:
            raise IOError("GetFlashId failed")
        self.flash_id = resp["payload"]
        if len(self.flash_id) >= 3 and 0x11 <= self.flash_id[2] <= 0x20:
            self.flash_size = (1 << (self.flash_id[2] - 0x11)) * 0x20000
        try:
            ct = self._exec(GET_CHIP_TYPE_PKT, 1500, 1500)
            if not ct["error"] and ct["payload"]:
                self.chip_type = ct["payload"][0]
        except Exception:
            pass
        self.log(f"BROM version : {self.brom_version}")
        self.log(f"Flash ID     : {self.flash_id[:3].hex(' ')}")
        if self.flash_size:
            self.log(f"Flash size   : {self.flash_size // 0x100000} MB")
        if self.chip_type is not None:
            self.log(f"Chip type    : {self.chip_type}")
        return True

    def raise_baud(self, new_baud):
        if new_baud <= BROM_ROM_BAUD:
            return True
        self._exec(build_change_baud_packet(new_baud), 2000, 1000)
        self._drain()
        self.ser.baudrate = new_baud
        time.sleep(0.05)
        if not self.sync():
            raise IOError(f"re-sync at {new_baud} failed")
        self.log(f"transport baud {new_baud}")
        return True

    def _try_sync_at(self, baud):
        try:
            self.ser.baudrate = baud
        except Exception:
            pass
        time.sleep(0.05)
        return self.sync(attempts_per_call=4)

    def connect(self):
        self.open()
        if self._try_sync_at(BROM_ROM_BAUD):
            self.log("already in BROM (115200)")
        elif self._try_sync_at(self.target_baud):
            # A previous session left the transport at the raised baud.
            self.log(f"already in BROM ({self.target_baud}), restoring 115200")
            try:
                self._exec(build_change_baud_packet(BROM_ROM_BAUD), 2000, 1000)
                self._drain()
                self.ser.baudrate = BROM_ROM_BAUD
                time.sleep(0.05)
                self._try_sync_at(BROM_ROM_BAUD)
            except Exception as e:
                self.log(f"baud restore failed: {e}")
        else:
            if not self.enter_download_mode():
                raise IOError("could not enter BROM download mode")
        self.identify()
        if self.target_baud and self.target_baud > BROM_ROM_BAUD:
            self.raise_baud(self.target_baud)
        return self

    def resync(self):
        """Recover after a failed transfer without dropping the port."""
        try:
            self.ser.baudrate = BROM_ROM_BAUD
            time.sleep(0.03)
        except Exception:
            pass
        if self.sync(attempts_per_call=4):
            if self.target_baud > BROM_ROM_BAUD:
                try:
                    self.raise_baud(self.target_baud)
                except Exception:
                    return False
            return True
        return self.enter_download_mode(attempts=2)

    # -- flash ops -------------------------------------------------------
    def read_sectors(self, sector_index, sector_count, retries=6):
        expected = sector_count * SECTOR_SIZE
        last = None
        for attempt in range(1, retries + 1):
            try:
                resp = self._exec(
                    build_read_packet(sector_index, sector_count),
                    header_timeout_ms=4000, payload_timeout_ms=4000,
                    sleep_before_read=0.05,
                )
                if resp["error"]:
                    raise IOError("device returned error flag")
                if len(resp["payload"]) != expected:
                    raise IOError(f"payload {len(resp['payload'])} != {expected}")
                return resp["payload"]
            except Exception as e:
                last = e
                self._drain(quiet_ms=20, hard_ms=80)
                if attempt < retries and attempt % 2 == 0:
                    self.resync()
        raise IOError(f"read sector {sector_index} failed: {last}")

    def dump(self, out_path, size, chunk_sectors=8):
        """Read `size` bytes from flash address 0 into out_path (resumable)."""
        total = size
        chunk_bytes = chunk_sectors * SECTOR_SIZE
        done = 0
        t0 = time.time()
        with open(out_path, "r+b" if _exists(out_path) else "w+b") as f:
            if f.tell() == 0 and _size(out_path) != total:
                f.truncate(total)
            f.seek(0)
            while done < total:
                f.seek(done)
                existing = f.read(min(chunk_bytes, total - done))
                if (len(existing) == min(chunk_bytes, total - done)
                        and any(b not in (0x00, 0xFF) for b in existing)):
                    done += len(existing)
                    continue
                n_sectors = min(chunk_sectors, (total - done) // SECTOR_SIZE)
                if n_sectors <= 0:
                    break
                data = self.read_sectors(done // SECTOR_SIZE, n_sectors)
                f.seek(done)
                f.write(data[:min(chunk_bytes, total - done)])
                f.flush()
                done += n_sectors * SECTOR_SIZE
                if (done // chunk_bytes) % 32 == 0:
                    el = time.time() - t0
                    rate = done / el / 1024 if el > 0 else 0
                    print(f"  {done}/{total} ({100.0*done/total:5.1f}%) "
                          f"{rate:6.1f} KB/s", flush=True)
        print(f"dumped {done} bytes to {out_path} in {time.time()-t0:.1f}s", flush=True)
        return done


def _exists(p):
    import os
    return os.path.exists(p)


def _size(p):
    import os
    return os.path.getsize(p) if os.path.exists(p) else 0


def main():
    if len(sys.argv) < 2:
        print(__doc__)
        return 2
    cmd = sys.argv[1]
    port = "/dev/ttyUSB0"
    dev = XRFlash(port).connect()
    try:
        if cmd == "id":
            print(f"brom={dev.brom_version} flash_id={dev.flash_id[:3].hex(' ')} "
                  f"size={dev.flash_size} chip_type={dev.chip_type}")
        elif cmd == "dump":
            out = sys.argv[2]
            size = int(sys.argv[3], 0) if len(sys.argv) > 3 else (dev.flash_size or 0x800000)
            dev.dump(out, size)
        else:
            print(f"unknown command {cmd}")
            return 2
    finally:
        dev.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
