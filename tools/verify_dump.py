#!/usr/bin/env python3
"""Verify an external-programmer read of the BigMe F7 Pro flash.

Use after reading the 4 MB QSPI chip with a CH341A-class programmer: this
compares the read against the known-good dump and localises any differences,
so you know the chip is intact / the clip made good contact before writing.

Usage: verify_dump.py <read_back.bin> [reference.bin]

Exit codes: 0 = identical, 1 = differences, 2 = size mismatch
"""
import hashlib
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
DEFAULT_REF = os.path.join(HERE, "stock.bin")


def main():
    if len(sys.argv) < 2:
        print(__doc__)
        return 2
    got_path = sys.argv[1]
    ref_path = sys.argv[2] if len(sys.argv) > 2 else DEFAULT_REF

    ref = open(ref_path, "rb").read()
    got = open(got_path, "rb").read()

    print(f"reference: {ref_path}  {len(ref)} bytes  sha256 {hashlib.sha256(ref).hexdigest()}")
    print(f"read-back: {got_path}  {len(got)} bytes  sha256 {hashlib.sha256(got).hexdigest()}")

    if len(got) != len(ref):
        print(f"\nSIZE MISMATCH: expected {len(ref)}, got {len(got)}")
        print("Most programmers read the whole chip; a short read means a bad clip "
              "or the wrong chip size.")
        return 2

    if got == ref:
        print("\nIDENTICAL - the flash matches the stock dump exactly.")
        return 0

    # Summarise differences by 4 KB block.
    diffs = []
    for off in range(0, len(ref), 0x1000):
        if got[off:off + 0x1000] != ref[off:off + 0x1000]:
            n = sum(1 for a, b in zip(got[off:off + 0x1000], ref[off:off + 0x1000]) if a != b)
            diffs.append((off, n))

    print(f"\n{len(diffs)} differing 4 KB block(s):")
    for off, n in diffs[:40]:
        print(f"  0x{off:06X}: {n} byte(s) differ")
    if len(diffs) > 40:
        print(f"  ... and {len(diffs) - 40} more")

    # Common benign explanation: an all-0xFF block is simply erased.
    erased = [o for o, _ in diffs if got[o:o + 0x1000] == b"\xff" * 0x1000]
    if erased:
        print(f"\n{len(erased)} differing block(s) read as all-0xFF (erased). "
              "If that is not expected, the clip likely lost contact there.")
    return 1


if __name__ == "__main__":
    sys.exit(main())
