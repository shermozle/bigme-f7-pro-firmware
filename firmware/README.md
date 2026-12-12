# Firmware

Hokku-derived firmware for the BigMe F7 Pro (XR872AT, 1024x600 Spectra 6).

## Licence

This directory is a derivative of
[Hokku](https://github.com/defl/hokku_epaper) and is distributed under
**GPL-3.0 with the Commons Clause**, the same licence as Hokku. The full notice
is in [LICENSE.txt](LICENSE.txt); the GPL-3.0 text is in
[../LICENSES/GPL-3.0.txt](../LICENSES/GPL-3.0.txt).

The Commons Clause means you may not **sell** the software or a product or
service whose value derives substantially from it. Everything else the GPL
allows still applies.

The BigMe F7 Pro board support in `bigme_f7/` is based on Hokku's
`firmware/bigme_f7`; the common code in `common/` is Hokku's. The Fugleramme E6
client, the orientation fix, the timestamp and battery overlays, the
direct-stream path and the panel-power sleep change were made for this unit.
Copyright in the Hokku code remains with Dennis Fleurbaaij and contributors.

## What is here

```text
bigme_f7/       board port: EPD driver, console, Wi-Fi, E6 client, overlays
common/all/     shared Hokku screen logic: scheduler, outcomes, messages, OTA
common/xr872/   shared XR872 support: config, state, log, clock, hibernation
```

The board port differs from upstream Hokku's BigMe F7 support in these ways:

- the panel is driven as two 512x600 controllers with alternating chip selects;
- `PSR` is `0x53` and the image halves are swapped to suit the Pro's scan
  direction, so a top-down E6 stream hangs upright;
- the firmware can fetch a Fugleramme `/frame.e6` GET as well as Hokku's POST
  endpoint;
- a `YYYY-MM-DD HH:MM` timestamp and an MDI battery icon are drawn into the
  stream;
- the payload is streamed straight to the controller, with no half-frame buffer;
- `epd_suspend()` powers the panel rail `PB17` down before hibernation;
- the PA6 USB wake is not armed, because this Pro's USB presence pins are
  unreliable and a charger can retrigger a reset loop;
- AUTO always hibernates between fetches; the old USB service window was
  removed because it kept the screen awake for an hour after a non-timer boot.

It is not a general Hokku release. Use upstream Hokku for the other boards.

## Build

See [../docs/build.md](../docs/build.md). The tested app-slot image is in
[../prebuilt/](../prebuilt/).
