# Flashing a BigMe F7 Pro

This is the procedure that worked on one F7 Pro. Read the warnings in the
[README](../README.md) first. A brand-new unit may differ, and there is no
vendor recovery image.

## What you need

- A USB **data** cable (not charge-only) and a CH340 driver. The frame exposes
  only a CH340 UART, normally `/dev/ttyUSB0` at 115200 8N1.
- Python 3 with `pyserial`.
- A way to open the case. The RECOVER and CHIP-PWD buttons are internal.
- The app-slot image: [prebuilt/slot0_orient_overlay.img](../prebuilt/slot0_orient_overlay.img)
  (SHA-256 in [prebuilt/SHA256SUMS](../prebuilt/SHA256SUMS)), or your own build.

## 1. Back up the stock flash first

The OEM bootloader lives at `0x000000-0x007FFF`. Do not overwrite it with a
custom image. Dump the unit's own 4 MB flash and keep it somewhere safe:

```sh
python3 tools/xrflash.py id
python3 tools/xrflash.py dump stock.bin 0x400000
```

`id` prints the BROM version, flash ID and size. `dump` reads the whole 4 MB
chip. Check that the file is 4194304 bytes and keep a copy off the machine.

If the unit is not in BROM, `xrflash.py` tries the app's `upgrade` command and
will fail on a stock unit. Enter BROM with the buttons first (below), then rerun
the commands.

## 2. Enter BROM

- **Stock or bricked unit:** hold **RECOVER**, tap **CHIP-PWD** once, keep
  RECOVER held for about two seconds, then release. The ROM answers `0x55` with
  `OK` at 115200. This works regardless of the installed application and is the
  reliable way in.
- **Running custom firmware:** send `upgrade` on the UART console. The frame
  reboots to BROM.

The external power button is a hardware power latch, not a GPIO the firmware can
see. A long press cuts power; a short press powers on.

## 3. Write the application slot

```sh
python3 tools/xrwrite.py prebuilt/slot0_orient_overlay.img 0x8000
```

The tool erases only the sectors the image occupies and writes the app slot at
`0x8000`. It does not touch the bootloader at `0`.

The app-slot image is 1010520 bytes. Do **not** write a full `xr_system.img` at
offset 0; that overwrites the OEM bootloader and makes the frame unbootable
until the BROM recovery is used.

## 4. Power-cycle

BROM's `reboot` command returns to BROM on this unit, so the application does not
start by itself:

1. Long-press the external power button until the LED goes out.
2. Wait about three seconds.
3. Short-press to power on.

The frame boots, connects Wi-Fi and fetches. If it cannot, the glass shows the
config message and the console stays available.

## 5. Configure Wi-Fi and the server

Connect at 115200 8N1 and use the console:

```text
wifi "your SSID" your-password
cfg server http://your-server:8080/frame.e6
cfg save
cfg show
```

Quote an SSID containing spaces. `cfg show` prints the saved URL, the power
mode, `usb_present` and `bat_mv`. Send `refresh` to fetch immediately.

On the Fugleramme side, enable **External e-ink panel**, pick **7.5" (1024x600)**,
keep **Rotation** at 0 and set **Panel refresh** to 60 minutes. The frame does
its own orientation correction; a non-zero server rotation would double-rotate
the image.

## Restore the stock firmware

Only use the unit's own dump. A stock image from another unit can carry a
different panel calibration, MAC or configuration:

```sh
python3 tools/xrwrite.py stock.bin 0
```

This writes the complete 4 MB flash, including the bootloader. Power-cycle
afterwards.

## Troubleshooting

- **No `/dev/ttyUSB0`:** the cable is charge-only or the CH340 driver is missing.
  The CH340 is the only USB interface; the port is not a normal USB device.
- **`xrflash.py` cannot sync:** enter BROM with RECOVER + CHIP-PWD, then rerun.
  The stock application does not implement `upgrade`.
- **Image is upside down:** the PSR/CS fix in `firmware/bigme_f7/epd.c` is for
  this panel revision. A new unit may use a different scan direction.
- **Frame never sleeps:** AUTO now always hibernates after a fetch; check
  `cfg show` says `power=auto` or `power=sleep`. The old USB service window was
  removed because it kept the frame awake for an hour after a non-timer boot.
- **Battery drains quickly:** the panel rail (`PB17`) is powered off in
  `epd_suspend()` before hibernation. If a unit still drains, measure the sleep
  current and check the WLAN power-down and PM mode in the console log.

## Fresh-unit warning

The `0x8000` application-slot offset, the dual-controller layout, the panel init
sequence and the PSR value are all specific to the one unit this was developed
on. Before writing a new unit:

- inspect its stock dump and confirm the app section starts at `0x8000`;
- confirm the panel is the same two-controller 1024x600 part;
- keep the recovery buttons and the stock dump to hand.

If any of those differ, expect to adapt the driver. This firmware has **not**
been tested on a brand-new unit.
