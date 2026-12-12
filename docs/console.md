# UART console

The CH340 appears as `/dev/ttyUSB0` (or `COMx` on Windows) at **115200 8N1**.
Open it with any serial terminal. The prompt is `$`; commands reply with
`<ACK> 200 OK` or an error.

The console is only available while the frame is awake. Hibernation closes it,
and the firmware does **not** arm the unreliable USB insertion wake. To get the
console back, either wait for the next hourly fetch or power-cycle the frame
with the external button.

## Wi-Fi

```text
wifi "your SSID" your-password
```

Quote an SSID containing spaces. The credentials are saved to the vendor
sysinfo partition and survive an app-slot reflash. The frame reconnects on every
wake.

## Server and screen name

```text
cfg server http://your-server:8080/frame.e6
cfg name bigme-f7
cfg save
cfg show
```

- The URL ending in `.e6` selects the Fugleramme GET path.
- Any other URL uses Hokku's `POST /hokku/screen/` path.
- `cfg save` persists the config blob; changes are in RAM until then.
- `cfg show` prints the saved URL, network mode, power mode, `usb_present` and
  `bat_mv`.

## Network

```text
cfg dhcp
cfg ip 192.168.1.50 192.168.1.1 255.255.255.0
cfg static
cfg save
```

`cfg ip` also selects static addressing. `cfg dhcp` returns to DHCP.

## Power

```text
cfg power auto
cfg power sleep
cfg power awake
cfg save
```

- `auto` (default): hibernate after every fetch, whether USB is present or not.
- `sleep`: the same as `auto`.
- `awake`: never hibernate; use this for bench work or to keep the console.

AUTO used to keep the screen awake for an hour after a non-timer boot via a USB
service window. On this Pro the USB-presence pins are unreliable, so that kept
it awake between fetches and flattened the battery. It was removed. The console
is available only while the frame is awake; if you need it for more than the
fetch window, power-cycle and send `cfg power awake` or `interactive on` before
the frame hibernates.

USB presence on this Pro is not reliable. The firmware does not arm the PA6 USB
wake; a charger cannot keep the frame in a reboot loop. The panel rail is
powered off before hibernation.

## Refresh and flashing

```text
refresh
upgrade
```

- `refresh` fetches and redraws immediately.
- `upgrade` reboots the frame into the BROM bootloader. From there, use
  `tools/xrwrite.py` to write an application-slot image.

`ota <url>` is the inherited Hokku A/B update command. The normal OTA path is
driven by the server's `X-Firmware-Update` response header; the Fugleramme E6
endpoint does not send it.

## Interactive mode

```text
interactive on
interactive off
```

While on and USB is present, the refresh thread stops fetching and the frame
stays awake, so a host can drive it. It is not persisted: any reset clears it,
so a crashed host cannot leave the screen mute.

## Frame upload

```text
frame
```

`frame` is the inherited development path for uploading one ready-made 4bpp
frame over UART using Hokku's chunked frame protocol. It is not needed for the
Fugleramme E6 workflow. The host-side sender is part of Hokku, not this repo.
