#!/usr/bin/env python3
"""Configure the native E6 URL across a CH340 reconnect and noisy boot."""
import os
import time

import serial

URL = "http://fugleramme.local:8080/frame.e6"
PORT = "/dev/ttyUSB0"
LOG = os.path.join(os.path.dirname(os.path.abspath(__file__)), "configure_e6.log")

start = time.time()
s = None
buf = b""
stage = 0
last_action = 0.0
verified = False


def log(message):
    line = f"{time.strftime('%H:%M:%S')} {message}"
    print(line, flush=True)
    with open(LOG, "a") as f:
        f.write(line + "\n")


def send(text):
    global last_action
    log("TX " + repr(text))
    s.write(text.encode())
    s.flush()
    last_action = time.time()


log("waiting for console")
while time.time() - start < 240 and not verified:
    if s is None:
        try:
            s = serial.Serial(PORT, 115200, timeout=0.1)
            s.reset_input_buffer()
            buf = b""
            stage = 0
            last_action = time.time()
            log("port opened")
        except Exception:
            time.sleep(0.1)
            continue
    try:
        data = s.read(512)
        if data:
            buf += data
            text = data.decode("utf-8", "backslashreplace")
            print(text, end="", flush=True)
            with open(LOG, "a") as f:
                f.write(text)

        now = time.time()
        if stage == 0 and (b"$ " in buf or now - last_action > 15):
            # The first command after boot/reconnect can absorb line noise.
            send("\r\n")
            time.sleep(0.3)
            s.read(1000)
            send("cfg server " + URL + "\r\n")
            stage = 1
            buf = b""
        elif stage == 1 and b"<ACK> 200 OK" in buf:
            send("cfg save\r\n")
            stage = 2
            buf = b""
        elif stage == 2 and b"cfg: saved to flash" in buf:
            send("cfg show\r\n")
            stage = 3
            buf = b""
        elif stage == 3 and URL.encode() in buf:
            log("native E6 URL saved and verified")
            verified = True
        elif stage in (1, 2, 3) and now - last_action > 5:
            stage = 0
            buf = b""
            last_action = now - 16
    except Exception as exc:
        log(f"port disconnected: {exc}")
        try:
            s.close()
        except Exception:
            pass
        s = None
        buf = b""
        stage = 0
    time.sleep(0.02)

if s is not None:
    s.close()
if not verified:
    raise SystemExit("configuration did not complete")
