#!/usr/bin/env python3
import time
import serial

s = serial.Serial('/dev/ttyUSB0', 115200, timeout=0.1)
s.reset_input_buffer()
start = time.time()
sent = 0
buf = b''
while time.time() - start < 90:
    data = s.read(512)
    if data:
        buf += data
        text = data.decode('utf-8', 'backslashreplace')
        print(text, end='', flush=True)
    now = time.time()
    if (b'refresh thread started' in buf or b'fetch status' in buf) and sent < 3:
        s.write(b'cfg show\r\n')
        s.flush()
        sent += 1
        buf = b''
        time.sleep(0.5)
    if b'hibernating' in buf:
        break
s.close()
