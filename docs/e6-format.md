# The E6 page format

Fugleramme serves `/frame.e6` for external panels. The frame fetches it with a
plain HTTP GET and streams the payload into the panel. The format is
little-endian.

## Header

20 bytes, followed directly by the pixel data:

| Offset | Size | Field |
| --- | --- | --- |
| 0 | 4 | magic `E6F1` |
| 4 | 2 | version, `1` |
| 6 | 1 | encoding, `1` |
| 7 | 1 | poll minutes |
| 8 | 2 | width |
| 10 | 2 | height |
| 12 | 4 | payload length |
| 16 | 4 | CRC-32 of the payload |

For the BigMe F7 Pro the width is **1024**, the height is **600**, and the
payload is **307200** bytes. The CRC-32 is checked before the glass is
refreshed; a mismatch or a short read leaves the previous image on the panel.

The poll field is the server's panel-refresh interval in minutes. `0` means
"as soon as it changes"; the frame uses a one-hour minimum for that case. A
value of `60` becomes a 3600-second hibernation.

## Payload

- 4 bits per pixel, two pixels per byte, the left pixel in the high nibble.
- Ink codes: `0` black, `1` white, `2` yellow, `3` red, `5` blue, `6` green.
- Row-major, top row first. A 1024-pixel row is 512 bytes.
- The Pro has two 512x600 controllers. Each row's first 256 bytes go to one
  controller and the second 256 bytes to the other. The firmware alternates chip
  select every 256 bytes.

The controller's `SHL` bit is clear in this firmware, which swaps the two halves
on the wire; the firmware therefore sends the first half to PA7 and the second
to PA3. See [hardware.md](hardware.md#scan-direction).

The server sends the page in its normal, upright orientation. The frame does not
ask the server to rotate it and does not rotate the payload. The panel's scan
direction and the chip-select halves are corrected in the firmware.

## Server side

In Fugleramme, enable **External e-ink panel**, select **7.5" (1024x600)** and
keep **Rotation** at 0. The 7.5" panel output is in
[upstream PR #415](https://github.com/arnegiacomo/fugleramme/pull/415); the
same endpoint is served from the fork's `main` image.

The response also carries local time metadata:

- `Fugleramme-Time`: ISO local time, for example
  `2026-11-26T14:54:00+11:00`;
- older fork builds: `X-Server-Time-Local: 14:54` and
  `X-Server-Date-Local: 2026-11-26`;
- any HTTP server: the standard `Date` header, which the firmware converts with
  a +11:00 fallback.

The firmware draws the timestamp in the bottom-left and the battery icon in the
bottom-right as part of the same 307200-byte stream. They are not in the server
image.

## Other clients

The format is not specific to this firmware. A client needs to:

1. parse the 20-byte header and check the dimensions and CRC;
2. stream the payload as-is to a 1024x600, six-colour panel with two 512x600
   controllers;
3. handle the controller's scan direction if its own panel revision differs.
