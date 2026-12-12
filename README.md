# BigMe F7 Pro frame firmware

Custom firmware for the BigMe F7 Pro colour e-ink photo frame, built on
[Hokku](https://github.com/defl/hokku_epaper). It fetches a
[Fugleramme](https://github.com/arnegiacomo/fugleramme) `/frame.e6` page over
Wi-Fi, renders the full 1024x600 Spectra 6 panel the right way up, and adds a
last-refresh timestamp and a battery badge.

![Frame preview](docs/preview.png)

## Read this first

**Not tested on a brand-new unit.** This firmware was developed against one F7
Pro (board `XR2 E175-Main-V1.4`, dated 2026-04-11). It has not been tested on a
new unit. BigMe may change the panel, controller, flash layout or bootloader
between batches. Back up the stock flash before writing anything, keep the
recovery method, and expect that a new unit may need pin or init-sequence
changes. You can brick the frame.

**I would not necessarily recommend this device for custom firmware.** The
hardware is well built and the e-ink panel is lovely, but BigMe makes it
unreasonably difficult to run your own code:

- the only USB interface is a CH340 UART, not a standard USB bootloader;
- recovery needs the case open (internal RECOVER and CHIP-PWD buttons);
- the panel, controller and pinout are undocumented;
- the on-glass orientation depends on a controller scan-direction quirk.

This repo is the result of reverse engineering one unit, not a supported vendor
path. If you want a hackable e-ink frame, buy something else.

## What it does

- Renders the **full 1024x600** Spectra 6 panel. The Pro is two 512x600
  controllers side by side, not the plain F7's single 800x480 controller.
- Fetches a native Fugleramme `/frame.e6` page over Wi-Fi and validates its
  header, dimensions and CRC-32 before refreshing the glass.
- Draws the page the right way up without rotating the server image. The panel's
  own scan direction and the two chip-select halves are corrected in the
  firmware.
- Adds a `YYYY-MM-DD HH:MM` last-refresh timestamp in the bottom-left and a
  Material Design battery icon in the bottom-right.
- Hibernates between fetches. AUTO always sleeps after the redraw; the old
  USB-service window that kept it awake for the whole hour was removed. The
  panel rail is powered off before sleep, and the unreliable USB wake is not
  armed, so a charger cannot keep it in a reset loop.
- Keeps Wi-Fi credentials and the server URL in flash. A UART console configures
  both; no rebuild is needed to change them.
- Retains Hokku's A/B OTA support and its `POST /hokku/screen/` mode. The
  endpoints are selected by the configured URL: a URL ending in `.e6` uses the
  Fugleramme GET, anything else uses the Hokku POST.

## Hardware

| | |
| --- | --- |
| Board | BigMe F7 Pro, `XR2 E175-Main-V1.4` |
| SoC | XRADIOTECH XR872AT, Cortex-M4F, 240 MHz |
| Crystal | 40 MHz |
| Flash | 4 MB SPI NOR, JEDEC `5E 40 16` |
| Panel | 1024x600 Spectra 6, two 512x600 controllers |
| USB | CH340 USB-UART only, 115200 8N1 |
| Battery | 1300 mAh Li-ion, ADC on channel 4 / PA14 |

Pins, the controller split, the battery scaling and the recovery buttons are in
[docs/hardware.md](docs/hardware.md).

## Quick start (fresh unit)

**Back up the stock flash first.** There is no vendor recovery image for a
brand-new unit.

1. Connect the CH340 UART and confirm BROM:
   `python3 tools/xrflash.py id`
2. Dump the unit's own 4 MB stock flash and keep it somewhere safe:
   `python3 tools/xrflash.py dump stock.bin 0x400000`
3. Enter BROM (case open: hold **RECOVER**, tap **CHIP-PWD**, hold ~2 s,
   release). Or, if custom firmware is already running, send `upgrade` on the
   console.
4. Write the application slot at `0x8000`:
   `python3 tools/xrwrite.py prebuilt/slot0_orient_overlay.img 0x8000`
5. Power-cycle: long-press the external power button until the LED goes out,
   wait ~3 s, short-press to power on.
6. On the console, set Wi-Fi and the Fugleramme URL:
   ```text
   wifi "your SSID" your-password
   cfg server http://your-server:8080/frame.e6
   cfg save
   cfg show
   ```
7. On Fugleramme, enable **External e-ink panel**, select **7.5" (1024x600)**,
   keep **Rotation** at 0, and set **Panel refresh** to 60 minutes.

The app-slot image is 1010520 bytes. **Never write a full system image at flash
offset 0**: the OEM bootloader lives at `0x000000-0x007FFF`. The flasher only
touches the application slot.

Detailed steps, recovery and stock restore: [docs/flashing.md](docs/flashing.md).

## Build from source

The firmware needs the ARM GNU toolchain 13.3 and the community XR872 SDK
`divadiow/xr872_sdk` 1.2.2, with three small patches from
`firmware/bigme_f7/sdk_patches/`. The SDK is not vendored here.

```sh
git clone https://github.com/divadiow/xr872_sdk
cd xr872_sdk
git apply /path/to/bigme-f7-pro-firmware/firmware/bigme_f7/sdk_patches/*.patch

cd /path/to/bigme-f7-pro-firmware/firmware/bigme_f7/gcc
make XR872_SDK=/path/to/xr872_sdk CC_DIR=/path/to/arm-gnu-toolchain/bin
make image XR872_SDK=/path/to/xr872_sdk CC_DIR=/path/to/arm-gnu-toolchain/bin
```

`make image` produces `../image/xr872/xr_system.img`; strip the first `0x8000`
bytes to get the app-slot image. The full procedure, toolchain links and the
patches are in [docs/build.md](docs/build.md).

## Console

The UART console is available while the frame is awake. It is the only way to
provision Wi-Fi and the server URL:

```text
wifi "SSID with spaces" password
cfg server http://server:8080/frame.e6
cfg save
cfg show
refresh
upgrade
```

`cfg power auto|sleep|awake` controls the hibernation policy. `auto` and `sleep`
hibernate after every fetch; use `cfg power awake` (or `interactive on` with USB)
when a host needs the console. USB presence is not reliably detectable on this
Pro; the firmware does not arm the USB insertion wake, so use the power button
to wake it. Command reference: [docs/console.md](docs/console.md).

## Server

The frame expects a Fugleramme `/frame.e6` page laid out for the 7.5" panel. The
upstream panel support is
[PR #415](https://github.com/arnegiacomo/fugleramme/pull/415); the E6 wire format
is in [docs/e6-format.md](docs/e6-format.md).

The timestamp is read from `Fugleramme-Time` (current upstream), then the older
`X-Server-Time-Local` / `X-Server-Date-Local`, then the standard HTTP `Date`
header with a +11:00 fallback. The battery icon comes from ADC channel 4.

## Repository layout

```text
firmware/        Hokku-derived firmware, GPL-3.0 + Commons Clause
  bigme_f7/      board support, EPD driver, console, E6 client
  common/        shared Hokku screen/scheduler code
tools/           flashing and provisioning tools, Apache 2.0
prebuilt/        tested app-slot image, SHA-256 in SHA256SUMS
docs/            flashing, hardware, build, console, E6 format
battery_icons/   MDI battery SVGs and the header generator
```

## Licence

This repository is split because the firmware is a derivative of Hokku:

- **Firmware** (`firmware/`, and the prebuilt image): **GPL-3.0 with the
  Commons Clause**, the same licence as
  [Hokku](https://github.com/defl/hokku_epaper). See
  [firmware/LICENSE.txt](firmware/LICENSE.txt). The Fugleramme E6 client and the
  fixes described here are by Simon Rumble; the underlying Hokku board support
  and common code are by Dennis Fleurbaaij and contributors.
- **Tools, docs and the battery-header generator**: **Apache 2.0**. See
  [LICENSE](LICENSE).
- **Battery SVG icons**: Material Design Icons by Pictogrammers, Apache 2.0.
  See [battery_icons/LICENSE](battery_icons/LICENSE).

The XR872 SDK and the Fugleramme server are not included; see their own
licences.

## Credits

- [Hokku](https://github.com/defl/hokku_epaper) by Dennis Fleurbaaij, for the
  screen framework and the BigMe F7 port.
- [divadiow/xr872_sdk](https://github.com/divadiow/xr872_sdk) for the community
  XR872 SDK.
- [Fugleramme](https://github.com/arnegiacomo/fugleramme) for the server and the
  E6 format; the 7.5" panel support is PR #415.
- [Material Design Icons](https://github.com/Templarian/MaterialDesign) for the
  battery icons.
