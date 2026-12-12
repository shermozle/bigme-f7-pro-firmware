#!/usr/bin/env python3
"""Wait for the frame's next wake, then update it without opening the case."""
import os
import sys
import time

import serial

from xrflash import XRFlash, build_packet
from xrwrite import flash_image

PORT = "/dev/ttyUSB0"
HERE = os.path.dirname(os.path.abspath(__file__))
IMAGE = sys.argv[1] if len(sys.argv) > 1 else os.path.join(
    HERE, "..", "prebuilt", "slot0_orient_overlay.img")
BASE = int(sys.argv[2], 0) if len(sys.argv) > 2 else 0x8000
TIMEOUT = float(os.environ.get("F7_UPDATE_TIMEOUT", "43200"))
LOG = os.path.join(HERE, "update_on_wake.log")


def log(message):
    line = f"{time.strftime('%Y-%m-%d %H:%M:%S')} {message}"
    print(line, flush=True)
    with open(LOG, "a") as f:
        f.write(line + "\n")


def wait_for_brom():
    start = time.time()
    ser = None
    last_upgrade = 0.0
    upgrading = False
    while time.time() - start < TIMEOUT:
        if ser is None:
            try:
                ser = serial.Serial(PORT, 115200, timeout=0.1)
                ser.reset_input_buffer()
                log("console connected; waiting for wake")
            except Exception:
                time.sleep(0.5)
                continue
        try:
            data = ser.read(512)
            now = time.time()
            if data and not upgrading:
                text = data.decode("utf-8", "backslashreplace")
                print(text, end="", flush=True)
                with open(LOG, "a") as f:
                    f.write(text)
            if not upgrading and now - last_upgrade > 15:
                # Probe even when the console is awake but not printing. During
                # hibernation this is harmless; a running console will reboot.
                ser.write(b"\r\n")
                ser.flush()
                time.sleep(0.1)
                ser.write(b"upgrade\n")
                ser.flush()
                last_upgrade = now
                upgrading = True
                log("sent upgrade probe")
            if upgrading and now - last_upgrade > 5:
                upgrading = False  # retry if line noise swallowed the command
            if upgrading:
                ser.write(b"\x55")
                ser.flush()
                if ser.read(4) == b"OK":
                    log("BROM is ready")
                    ser.close()
                    return True
            time.sleep(0.05)
        except Exception as exc:
            log(f"serial reconnect: {exc}")
            try:
                ser.close()
            except Exception:
                pass
            ser = None
            time.sleep(0.2)
    return False


def reboot_from_brom():
    try:
        dev = XRFlash(PORT).connect()
        dev._exec(build_packet(0x12), 1500, 500)
        dev.close()
        log("sent BROM reboot")
    except Exception as exc:
        log(f"BROM reboot failed: {exc}")


def main():
    log(f"watching for next wake; will flash {IMAGE} at 0x{BASE:X}")
    if not wait_for_brom():
        raise SystemExit("timed out waiting for the frame to wake")
    time.sleep(0.3)
    log("flashing application slot")
    result = flash_image(IMAGE, BASE)
    if result != 0:
        raise SystemExit(f"flash failed: {result}")
    log("flash complete")
    reboot_from_brom()
    log("update finished; if it remains in BROM, power-cycle with the external button")


if __name__ == "__main__":
    main()
