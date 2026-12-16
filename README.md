# RNBO for ESP32-S3

Run patches exported by **Cycling ’74 RNBO in Max** on a stable ESP32-S3 player.
The supported route is **C++ Minimal Export → native Xtensa module → `.rnbopkg` → player**.
Our former `.rnbopat` importer and visual Gen translator are retired.

Use [RNBO ESP32 Studio](http://127.0.0.1:8788) for compilation, USB/Wi-Fi package uploads,
live parameters, volume, pause and device measurements:

```sh
./host/studio.sh
```

In Max, choose the C++ source target, **Minimal Export**, **Copy Library**, the
selected fixed rate (**44,100 Hz normally**) / **256 frames**, and stereo outputs with no audio inputs for a Main
package. Currently the adapter qualifies **RNBO 1.4.4**. Open the complete export
folder or ZIP in Studio. An optional matching `.rnbopat` supplies the drawing;
it is never translated into audio code. The [Max build helper](host/max/README.md)
can export a live embedded `rnbo~` and attach its drawing automatically, including
unsaved edits. Send it `upload usb` / `upload wifi` to load its completed package,
or `build_upload usb` / `build_upload wifi` to compile and load in one action.
An installable [Max helper ZIP](https://little-scale.github.io/esp32s3-rnbo/downloads/esp32s3-rnbo-max.zip)
includes the abstraction, scripts, example and help patch. See the [export guide](docs/native-export.md).

Studio's [player firmware uploader](docs/firmware-uploader.md) supports prebuilt
firmware ZIPs, ordinary updates, and an explicit first-install mode for units
running other firmware. First install erases the unit. Flash backups are
optional and off by default; enable the backup checkbox when needed. Image,
board and write verification always run. Normal patch-package uploads remain separate.

Studio also supports [network-node volume control](docs/network-nodes.md):
find paired RNBO players on a subnet and set all their master volumes in one
action, with per-node confirmation and no firmware update.
The adjacent [patch restart](docs/patch-restart.md) control reloads each node's
own saved patch at its current volume. Single-player restart is also available
under Live controls. Restart requires the updated player firmware; all four
XIAO/AMOLED 44.1/16 kHz builds are available, with hardware qualification pending.

Both boards share the same module ABI and player code: **Seeed XIAO ESP32-S3**
with stereo I²S, and **Waveshare ESP32-S3 Touch AMOLED 1.8 V2** with its display,
touch controls and ES8311 mono output. Install the player once; replacing a
package saves the new Main patch for reboot without reflashing the application.
All effects belong inside Main.

An experimental [XIAO native 16 kHz player](docs/xiao-qualification.md#native-16-khz-pcm5102a--dual-runtime-experiment--17-november-2026)
is also available for PCM5102A. Both SynthDef and RNBO passed clean listening
on XIAO-3eeb84 at 44.1 and 16 kHz, at 20% volume. The separate two-app pairing
tools preserve settings/storage and block automatic routing during mixed-rate
updates. Standard XIAO/AMOLED builds remain 44.1 kHz. A separate
[AMOLED 16 kHz player](docs/amoled-native16.md) retains the display/touch controls
and provides a 16 ms block budget for suitable larger patches.
Use `profile xiao-16000-256-v1` in the Max helper, or choose **XIAO ESP32-S3 ·
16 kHz / 256** in Studio, to build matching native-16k packages. Reload an
already open Max helper after updating its scripts.
Studio's **SC / RNBO** section now supports existing XIAO pairs at both
**44.1 kHz / 256** and **16 kHz / 256**, including inspection, switching, guarded
RNBO updates and Main loading. See the [paired Studio guide](docs/xiao-dual-boot-studio.md).

**Voice PE port:** explicit native 48 kHz / 256 and native 16 kHz / 256 profiles,
XMOS-clocked codec/audio backend, semantic controls and a protected installer
are implemented. Initial native-16 speaker, controls, digital capture, idle CPU,
saved-patch restore, repeated USB replacements and authenticated Wi-Fi
uploads/controls pass at native 16 kHz; native-48 and broader hardware qualification
remain pending. Read the [Voice PE guide](docs/voice-pe.md) before installing; its layout
and XMOS requirements differ from XIAO/AMOLED.

Voice PE patches can drive the ring with **`outport led_rgb`**: shared RGB,
`index r g b` (LED0–11), or all36 RGB values. See the
[LED example and guide](docs/voice-pe-leds.md).

Updated players also support [OSC parameter input and a small browser parameter
page](docs/osc-parameters.md): Pi-style OSC on UDP 1234, and sliders/number inputs
at `http://<board-ip>/`. The page uses sender-side pacing and cached state; network
work stays outside DSP. Computer checks and five firmware builds pass; hardware
overhead and multi-node checks are pending. Studio links to the board page when
the connected player's Wi-Fi is online.

AMOLED instruments can bind patch-area X/Y and pressed state directly to RNBO
parameters using inline `@meta`. See the [touchscreen guide](docs/touchscreen-inputs.md).

We retain the package loader, bounded allocation arena, USB and Wi-Fi transports,
parameter metadata and controls, AMOLED patch drawing/multislider/meter,
[physical-input `@meta` bindings](docs/physical-inputs.md), and
[UART/experimental USB-host MIDI](docs/midi-inputs.md).
Audio uses the **baseline Float32 wrapper**; scheduler time remains Float64.
New native builds automatically use Float32 storage for reviewed internal
ordinary `delay~` rings. Other buffer forms retain their exported storage;
the build records conversions, fallbacks and bytes saved. See the
[delay storage policy and pending hardware checks](docs/native-delay-storage.md).
Importer-era source optimisation profiles are not offered in Studio.

The [wrapper review](docs/native-wrapper.md) describes what stays and what still
needs qualification, including event timing and bounded lists. The
[native export comparison](docs/native-export-comparison.md) records real Max
exports and XIAO measurements: no measured CPU change in three matched contexts,
and a visual Gen modulo export that now compiles. Native export does not remove
all runtime or allocation limits.

See [current status](docs/STATUS.md) and the [public dashboard](https://little-scale.github.io/esp32s3-rnbo/).
Previous object checks and optimisation gains remain **historical importer-route
evidence**, not blanket qualification of the new route. The broad testing goal
remains paused. The [archive](archive/README.md) preserves reproducibility.

For command-line builds and prerequisites, see [host tools](host/README.md).
Max/RNBO is required to create exports; compiling a complete export needs Python,
CMake, a C++17 compiler and ESP-IDF 5.5 with the pinned Xtensa dependencies.
Node and the internal RNBO generator are not part of the supported compiler path.

Generated code retains Cycling ’74’s licence notices. See
[third-party notices](THIRD_PARTY.md) and the licences included in each export.
