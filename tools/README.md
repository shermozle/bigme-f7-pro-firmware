# Flashing and provisioning tools

These tools talk to the frame's XR872 BROM over the CH340 UART. They are
original work and are licensed under Apache 2.0 (see
[../LICENSE](../LICENSE)).

## Requirements

- Python 3 and `pyserial`.
- The CH340 port, normally `/dev/ttyUSB0`.
- A USB data cable.
- The frame in BROM or its console awake.

## Tools

| Tool | Purpose |
| --- | --- |
| `xrflash.py` | Identify, dump and read the flash over BROM. |
| `xrwrite.py` | Erase and write an image over BROM. |
| `update_on_wake.py` | Wait for a wake, send `upgrade`, flash an app slot. |
| `recover2.py` | Catch the BROM sync window at power-on. |
| `query_awake.py` | Capture the UART during a wake. |
| `verify_dump.py` | Compare a read-back with a reference dump. |
| `configure_e6.py` | Set the Fugleramme `/frame.e6` URL over the console. |

## Common commands

```sh
python3 xrflash.py id
python3 xrflash.py dump stock.bin 0x400000
python3 xrwrite.py prebuilt/slot0_orient_overlay.img 0x8000
python3 xrwrite.py stock.bin 0
```

`xrwrite.py` takes the image path and the base address. The application slot is
`0x8000`; do not write a custom image at `0`. The restore command writes the
complete 4 MB stock flash, including the bootloader.

`update_on_wake.py` accepts the image and base as arguments:

```sh
python3 update_on_wake.py ../prebuilt/slot0_orient_overlay.img 0x8000
```

## Warnings

These tools write raw flash. A wrong base address or a partial write can make
the frame unbootable. Keep the unit's own stock dump and the RECOVER/CHIP-PWD
recovery method to hand. See [../docs/flashing.md](../docs/flashing.md).
