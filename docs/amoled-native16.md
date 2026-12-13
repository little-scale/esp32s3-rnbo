# AMOLED 1.8 V2 — secondary 16 kHz player

The Waveshare AMOLED player now has a separate **16,000 Hz / 256-frame** build.
The standard **44,100 Hz / 256-frame** firmware remains available and remains the
default. Both use the same RNBO player, ES8311 mono speaker output, patch drawing,
parameter multisliders, patch-area touchscreen bindings, output meter, USB/Wi-Fi
package loading, OSC and lightweight parameter webpage.

**Readiness:** software checks and cross-compilation pass. The 16 kHz codec clock,
speaker audio, touchscreen behaviour, saved-package startup and loaded Wi-Fi
still require a physical AMOLED hardware test. No board was flashed to create
this variant. See the [verification record](../evidence/amoled-native16.json).

## Install and build

1. In Studio, choose **Update player** for an existing ordinary RNBO installation.
2. Under **Current player firmware**, choose **Waveshare AMOLED 1.8 V2 · 16 kHz / 256**,
   then click **Update player firmware**. Normal updates retain storage/Wi-Fi;
   a stored 44.1 kHz package cannot run until replaced with a matching 16 kHz package.
3. For patch compilation, choose **AMOLED 1.8 V2 · 16 kHz / 256** under Audio profile.
   Supply a genuine fixed-16000 Hz Minimal Export, with **256 frames**, two output
   channels and no input channels. The speaker sink remains mono.
4. Alternatively, send the Max helper **`profile amoled-16000-256-v1`**, then
   `build_upload usb` (or your ordinary Wi-Fi upload message). Reopen existing
   helper instances after installing updated scripts. `build_upload usb 3` sets
   the package's startup master volume to 3%.

For a board running other firmware, use the separately confirmed **First install**
workflow; that erases existing data. On a commissioned SC/RNBO dual-runtime board,
use its protected paired updater. This new ordinary firmware selection does not
commission, migrate or update a paired layout.

A standalone ZIP is built locally at
`build/dist/amoled-native16-player-firmware.zip`. The existing
`amoled-player-firmware.zip` continues to be the 44.1 kHz player. Neither image
is interchangeable with a XIAO image. Choosing an audio profile does not flash
firmware, resample source code or retag an existing package.

The embedded sine example/help and AMOLED touchscreen example include the new
profile message. Inline touchscreen `@meta` works at either AMOLED rate. The
module/package ABI retains the historical shared name `voice-pe-16000-256-v1`;
this describes its audio contract and does not select Voice PE hardware. The
AMOLED selection pins the deployment board explicitly.

## Performance trade-off

| Profile | Callback frames | Time available per block | Nyquist frequency |
| --- | ---: | ---: | ---: |
| Standard 44.1 kHz | 256 | 5.805 ms | 22.05 kHz |
| Secondary 16 kHz | 256 | 16 ms | 8 kHz |

For similar work per sample, 16 kHz processes about 36.3% as many samples per
second, with about 2.76 times the wall-clock budget per callback. Actual CPU
savings depend on the patch, control events and codec/display/network overhead;
this is not a measured speed-up or a promise that every larger patch will fit.
Patch memory and package-size limits remain unchanged. Re-export delays and
oscillators at the real rate so timing/pitch stay correct. Aliasing and bandwidth
can sound different; match Max to 16 kHz / 256 when comparing audio. The display's
CPU percentage and rate label use the selected native rate.

## Reproduce the firmware build

```sh
python3 tools/build_firmware.py amoled --player --variant native16 \
  --profile voice-pe-16000-256-v1 \
  --components-from build/private/studio/amoled-components
python3 -m host.studio.firmware --board amoled \
  --build build/firmware-amoled-player-native16 \
  --out build/dist/amoled-native16-player-firmware.zip
```

The component collection is Studio's reconstructed, checked offline cache. On
another computer supply the pinned Waveshare component collection instead.
The isolated build directory preserves the existing 44.1 kHz build. Source-only
installation in Studio's advanced panel still builds the default 44.1 kHz player;
choose the explicit current 16 kHz firmware entry or ZIP for this variant.
