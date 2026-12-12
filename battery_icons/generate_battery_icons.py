#!/usr/bin/env python3
"""Rasterise Material Design battery icons into a small C header."""
import io
from pathlib import Path

import cairosvg
from PIL import Image

SIZE = 24
ROOT = Path(__file__).resolve().parent
OUT = ROOT.parent / "firmware/bigme_f7/battery_icons.h"
rows = []
preview = Image.new("RGB", (SIZE * 10, SIZE), "white")

for level in range(10, 101, 10):
    svg = (ROOT / f"battery-{level}.svg").read_bytes()
    png = cairosvg.svg2png(bytestring=svg, output_width=SIZE, output_height=SIZE)
    im = Image.open(io.BytesIO(png)).convert("RGBA")
    preview.paste(im, ((level // 10 - 1) * SIZE, 0), im)
    bits = []
    for y in range(SIZE):
        for block in range(3):
            byte = 0
            for bit in range(8):
                if im.getpixel((block * 8 + bit, y))[3] >= 128:
                    byte |= 1 << (7 - bit)
            bits.append(byte)
    rows.append(bits)

lines = [
    "/* Generated from Material Design Icons battery-10 through battery. */",
    "#define BATTERY_ICON_SIZE 24",
    "#define BATTERY_ICON_COUNT 10",
    "static const uint8_t battery_icons[BATTERY_ICON_COUNT][BATTERY_ICON_SIZE * 3] = {",
]
for index, bits in enumerate(rows):
    values = ", ".join(f"0x{value:02x}" for value in bits)
    lines.append(f"    {{ {values} }}, /* {(index + 1) * 10}% */")
lines.append("};")
OUT.write_text("\n".join(lines) + "\n")
preview.save(ROOT / "preview.png")
print(OUT)
