# Building the firmware

The firmware is built against the community XR872 SDK
[`divadiow/xr872_sdk`](https://github.com/divadiow/xr872_sdk) 1.2.2 and the ARM
GNU toolchain 13.3. The SDK is not vendored here; obtain it separately and
check its licence.

## Toolchain

Download the ARM GNU toolchain 13.3.rel1 for your host, for example:

```text
https://developer.arm.com/downloads/-/arm-gnu-toolchain-downloads
arm-gnu-toolchain-13.3.rel1-x86_64-arm-none-eabi
```

The firmware is known to build with GCC 13. The SDK's default `CC_DIR` points at
an old GCC 6 Windows install, so pass `CC_DIR` on the `make` command line.

## SDK and patches

```sh
git clone https://github.com/divadiow/xr872_sdk
cd xr872_sdk
git checkout 73ca68a          # the 1.2.2 tree this was built against
git apply /path/to/bigme-f7-pro-firmware/firmware/bigme_f7/sdk_patches/*.patch
```

The three patches are:

1. `0001-lwip212-enable-mdns-queries.patch` - enables `.local` name resolution
   in the SDK's lwIP 2.1.2, so `http://hokku.local:...` works.
2. `0002-libc-select-shim.patch` - adds `include/libc/sys/select.h`, which keeps
   newlib's `fd_set` from colliding with lwIP.
3. `0003-gcc13-warnings.patch` - keeps `-Werror` for real errors but stops newer
   GCC diagnostics (array bounds, stringop, format truncation and friends) from
   failing this legacy codebase.

If the SDK has moved since, apply the same changes by hand. The patches are
small.

`firmware/bigme_f7/gcc/localconfig.mk` sets the board's build options:

```make
__CONFIG_HOSC_TYPE := 40   # 40 MHz crystal
__CONFIG_XIP := y          # execute in place
__CONFIG_LWIP_VER := 20102 # lwIP 2.1.2 for mDNS
```

## Build

```sh
cd firmware/bigme_f7/gcc

make XR872_SDK=/path/to/xr872_sdk \
     CC_DIR=/path/to/arm-gnu-toolchain-13.3.rel1-x86_64-arm-none-eabi/bin

make image XR872_SDK=/path/to/xr872_sdk \
     CC_DIR=/path/to/arm-gnu-toolchain-13.3.rel1-x86_64-arm-none-eabi/bin
```

Outputs:

```text
gcc/hokku_bigme_f7.bin        ~39 KB    SRAM portion
gcc/hokku_bigme_f7_xip.bin    ~662 KB   XIP portion
image/xr872/xr_system.img     ~1 MB     full SDK image
```

The `make image` step uses the SDK's `tools/mkimage`. If that binary does not
run on your host, build it from the SDK source and put it back at
`xr872_sdk/tools/mkimage`.

## Application-slot image

The SDK image starts with the OEM boot section. Strip the first `0x8000` bytes
to get the image that is written to the application slot:

```sh
cd firmware/bigme_f7/gcc
python3 - <<'PY'
d = open('../image/xr872/xr_system.img', 'rb').read()
open('slot0_orient_overlay.img', 'wb').write(d[0x8000:])
print(len(d) - 0x8000)
PY
```

The result is 1010520 bytes for this build. Flash it at `0x8000` as described
in [flashing.md](flashing.md). Do not write it at offset 0.

The tested image is in [`prebuilt/`](../prebuilt/); its SHA-256 is recorded in
[`prebuilt/SHA256SUMS`](../prebuilt/SHA256SUMS).

## What is in `firmware/`

- `firmware/bigme_f7/` - the board port: EPD driver, console, Wi-Fi, the E6
  client, the timestamp and battery overlays.
- `firmware/common/all/` - shared Hokku screen logic: scheduler, fetch outcome,
  messages, OTA confirmation, text renderer.
- `firmware/common/xr872/` - shared XR872 support: config blob, state record,
  activity log, clock, hibernation.

The firmware is GPL-3.0 with the Commons Clause, inherited from Hokku. See
[../firmware/LICENSE.txt](../firmware/LICENSE.txt).
