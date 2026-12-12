# Hardware notes

Everything here was established by working on one F7 Pro (board
`XR2 E175-Main-V1.4`, dated 2026-04-11). Treat it as a starting point for a
different unit, not as a datasheet.

## Board and SoC

| | |
| --- | --- |
| Board | `XR2 E175-Main-V1.4` |
| Product | F7 / Pro Color, FCC ID `2A8EM-F7` |
| SoC | XRADIOTECH XR872AT, ARM Cortex-M4F |
| Crystal | 40 MHz, confirmed by the vendor boot log |
| CPU clock | 240 MHz |
| Flash | 4 MB SPI NOR, JEDEC ID `5E 40 16` |
| BROM | version 2, chip type 1 |

The XR872 SDK version reported by the vendor image is 1.2.3. This firmware is
built with the community `divadiow/xr872_sdk` 1.2.2 tree, which boots on the
unit.

## Panel

The Pro is **not** the plain F7's single 800x480 controller. It has **two
512x600 controllers side by side**, making 1024x600. Treat them as a pair.

| Pin | Function |
| --- | --- |
| PA3 | controller CS, one half |
| PA7 | controller CS, the other half |
| PA19 | MOSI plus D/C as the first bit of a 9-bit frame |
| PA21 | SCLK, idle low |
| PA13 | RST, active low |
| PA9 | BUSY, input pull-up, high means ready |
| PB17 | panel power enable, active high |
| PA8 | static low |
| PA15 | static low |
| PA16 | static high |

Commands and setup parameters go to both controllers. Image data alternates
chip select every 256 bytes: a 1024-pixel row is 512 bytes, the first 256 bytes
go to one controller and the second 256 to the other.

- Panel data is **4 bits per pixel**, two pixels per byte, upper nibble is the
  left pixel. The full frame is 307200 bytes.
- Ink codes on the glass: `0` black, `1` white, `2` yellow, `3` red, `5` blue,
  `6` green.
- `TRES` (`0x61`) is `02 00 02 58`: each controller is configured 512x600.
- Refresh after the frame data: `04 00`, `12 00`, `02 00`, each followed by a
  busy wait. The full refresh takes tens of seconds.

### Scan direction

The controller is a GD7965/EK79655-class part. Its PSR register (`0x00`) has
`UD` on bit 3 and `SHL` on bit 2; bits 1 and 0 are `SHD`/`RST` and must stay
set.

The OEM init uses `0x5F`, which sets `UD` and `SHL`, because the OEM sends its
own frames bottom-up. This firmware streams the server's row-major E6 payload
top-down, so it uses `0x53` (clear `UD` and `SHL`). Clearing `SHL` swaps the two
halves on the wire, so the image data sends each row's first 256-byte half to
PA7 and its second half to PA3. The result was verified on the glass: upright,
not mirrored. `0x57` gives correct edges but mirrored text; `0x55` clears `SHD`
and shuts the controller down.

## Power

- 1300 mAh Li-ion, nominal 3.7 V, charge limit 4.2 V.
- Battery voltage is on **ADC channel 4 / PA14**, not the SoC's internal VBAT
  channel.
- The vendor conversion, used as-is:

  ```c
  mv = (raw * 295000U / 1105920U) * 10U;
  if (mv > 4200U) mv = 4200U;
  ```

- The divider is roughly 4.37:1 behind a 2.5 V reference.
- The battery icon uses ten Material Design icons, one per 10% band from
  3300 mV to 4200 mV.
- `epd_suspend()` drops the panel's external enable (`PB17`) and parks the EPD
  lines before hibernation. Leaving that rail enabled is a significant sleep
  drain.

## USB and buttons

- The USB-C port exposes only a CH340 USB-UART bridge (`1A86:7523`), normally
  `/dev/ttyUSB0` at 115200 8N1. There is no USB bootloader or mass-storage
  mode.
- USB presence detection on this Pro was never reliable:
  - PA20 stayed high with USB connected;
  - PA6 is the insertion wake edge (WAKEUP_IO2) but does not hold a reliable
    connected level;
  - PB2 was tried as an active-low charge status and did not behave
    consistently.
  The firmware therefore does not arm the PA6 USB wake. A charger can otherwise
  retrigger the wake edge and reboot the frame instead of letting it sleep.
- **RECOVER** and **CHIP-PWD** are internal buttons. Hold RECOVER, tap CHIP-PWD,
  keep RECOVER held for about two seconds, release: the ROM syncs at 115200.
  This is the reliable recovery path.
- The **external power button** is a hardware latch with no line to the SoC. A
  long press cuts power; a short press powers on. The firmware cannot see it.

## LEDs

- PA12 is documented as the red LED and PB3 as the green LED, both assumed
  active high.
- This was never fully confirmed. The green LED behaves like a charge/power
  indicator and can be lit while the SoC is hibernating; it is not a sleep
  indicator. `led_set_green()` is never called by the firmware.

## Flash layout

This unit's stock flash uses AWIH sections and a bootloader at the bottom:

```text
0x000000-0x007FFF  OEM bootloader (preserve)
0x008000           application slot 0 (this firmware)
0x300000           sysinfo / Wi-Fi credentials (vendor partition)
0x340000           firmware config blob
0x341000           runtime state (schedule, boot count, calibration)
```

Do not write a custom full image at offset 0. The app-slot image in
`prebuilt/` is written at `0x8000`.

A stock dump from another unit can carry different calibration and identity
data. Keep the unit's own dump, not someone else's.
