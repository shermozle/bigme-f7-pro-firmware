#!/usr/bin/env python3
"""Catch the XR872 boot ROM in download mode across a REAL power cycle.

Sweeps the candidate sync bauds round-robin, keeps sending 0x55, survives the
CH340 disappearing/reappearing, and reports the instant the ROM answers "OK"
or prints anything readable.
"""
import os
import sys
import time

import serial

PORT = "/dev/ttyUSB0"
LOG = os.path.join(os.path.dirname(os.path.abspath(__file__)), "recover2.log")
BAUDS = (115200, 921600, 460800, 1500000, 230400)


def log(msg):
    line = f"{time.strftime('%H:%M:%S')}.{int(time.time()*1000)%1000:03d} {msg}"
    print(line, flush=True)
    with open(LOG, "a") as f:
        f.write(line + "\n")


def main():
    seconds = float(sys.argv[1]) if len(sys.argv) > 1 else 240
    log(f"watch {seconds:.0f}s: power the frame fully OFF, then ON")
    t0 = time.time()
    s = None
    baud_i = 0
    opened = 0
    last_switch = 0.0
    while time.time() - t0 < seconds:
        if s is None:
            if not os.path.exists(PORT):
                time.sleep(0.02)
                continue
            try:
                s = serial.Serial(PORT, BAUDS[baud_i], timeout=0.02)
                opened += 1
                log(f"port open #{opened} @ {BAUDS[baud_i]}")
            except Exception:
                time.sleep(0.08)
                continue
        try:
            s.write(b"\x55")
            s.flush()
            r = s.read(16)
            if r:
                if b"OK" in r:
                    log(f"*** ROM ANSWERED OK @ {BAUDS[baud_i]} ***")
                    return 0
                if any(32 <= b < 127 for b in r):
                    log(f"text @{BAUDS[baud_i]}: {r!r}")
                else:
                    log(f"raw  @{BAUDS[baud_i]}: {r!r}")
            # rotate baud every 120 ms so we cover all candidates quickly
            if time.time() - last_switch > 0.12:
                baud_i = (baud_i + 1) % len(BAUDS)
                try:
                    s.baudrate = BAUDS[baud_i]
                except Exception:
                    pass
                last_switch = time.time()
        except Exception:
            try:
                s.close()
            except Exception:
                pass
            s = None
        time.sleep(0.01)
    log("no answer during window")
    return 1


if __name__ == "__main__":
    sys.exit(main())
