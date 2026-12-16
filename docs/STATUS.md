# Implementation status — native export migration

**16 December 2026 — selected/global saved-patch restart:** Studio now offers
**Restart patch** in Live controls and **Restart N patches** beside global
network volume. Updated players reload their own saved Main, reset parameters
and DSP state, rerun startup events and start playback at the retained master
volume. Generation/package checks protect the target; partial results are
reported and uncertain writes are never retried automatically. Older firmware
is skipped/disabled with an update message. All four XIAO/AMOLED 44.1/16 kHz
builds pass; 230 Python Studio, 67 browser and three firmware-host checks pass.
The actual transaction is exercised under UBSan. Physical restart qualification
is pending; no live nodes were restarted. See [restart](patch-restart.md) and
[evidence](../evidence/patch-restart.json).

**16 December 2026 — advisory RNBO runtime baseline:** The recommended minimum
is 1.4.4. Below-minimum and unreviewed versions warn and attempt compilation;
the version number alone no longer rejects a native export. Native integer
wrapping uses required kernel/type checks rather than a complete runtime hash
gate. Required source incompatibilities, compiler errors and ABI failures remain
specific build errors. Warnings are recorded in manifests/jobs/logs and shown in
Studio and Max; successful packages remain loadable. Historical research keeps
its exact fingerprints. Studio and installed Max helper scripts were updated;
refresh Studio and reopen existing helper instances for Max warning messages.
No firmware update is required. See [policy evidence](../evidence/rnbo-advisory-version-policy.json).

**16 December 2026 — RNBO 1.4.6 / Max 9.2.2 compatibility:** Studio accepts
native exports from reviewed runtimes 1.4.4 and 1.4.6 and records their actual
version. Reviewed math/version hashes retain the 1.4.6 exceptional-value fixes;
list, nested-clock, integer-wrap, lores~ and ordinary Float32 delay adapters still
apply. The user's previously rejected 1.4.6 SawChords export passed native
startup, Xtensa module compilation and `.rnbopkg` creation through the running
Studio server. All 222 Studio and the targeted compiler/bundle regressions pass.
Studio was restarted; retry the normal Max build command. No board firmware
update is required for this compatibility change, and no board was uploaded.
Physical 1.4.6 performance/listening remains pending. See
[native exports](native-export.md) and [evidence](../evidence/rnbo-runtime-146.json).

**16 December 2026 — fresh production random seeds:** The shared player loader
now supplies `esp_random()` once per new module, replacing the fixed seed that
made identical patches choose identical startup notes across boards. No work is
added to the audio callback; deterministic host runners and generated object
seeds remain unchanged. XIAO and AMOLED 44.1/16 kHz firmware builds pass and
are available in Studio's current-firmware selector. Refresh the browser page;
no server restart is needed. Install over USB using **Update player** to preserve
stored patches/Wi-Fi. Actual loader tests cover fresh per-create reads and full
32-bit seed forwarding. Physical multi-board/reload checks remain pending.
See [startup randomness](random-startup.md).

**16 December 2026 — Max live node volume:** `volume wifi <paired_board_id>
<0–100>` changes one node's live master level without building or uploading a
package. Studio reuses an active matching Wi-Fi session or opens an authenticated
connection to that explicit saved ID, confirms the readback and retains paused
state. It does not scan, fall back to USB, resume audio or alter startup volume.
All 221 Python Studio, 27 Max helper and two bundle checks pass, including a
real local HTTP/Node client test. Physical node qualification remains pending.
See [network nodes](network-nodes.md) and the [Max guide](../host/max/README.md).

**16 December 2026 — identical startup random notes diagnosed:** The previous
loader supplied the same seed on every load, and the module clock started at
zero. A replay of the real SawChords export with the production dynamic wrapper
reproduced note 1 (164.814 Hz); alternate seeds select higher notes. RNBO's
`random` also emits floats, so integer selectors need `trunc`. The correction
above followed this computer replay. See [startup randomness](random-startup.md).

**15 December 2026 — AMOLED RAM and native lores~ correction:** The fixed 64 KiB
LVGL object pool now lives in PSRAM, retaining its allocator and internal DMA/
audio stacks. The 44.1 kHz AMOLED was flashed with readback/identity verification;
internal free RAM rose from roughly 0.5 KiB to 56–58 KiB. Wi-Fi joined and web,
OSC parameter delivery, authenticated status, display and touch passed. The
native preparer also fixes a constant-resonance cache comparison that forced
lores~ coefficients to recalculate for every sample. SawChords now passes
admission and runs around 1.6–2.1 ms / block, with an observed 2.463 ms peak and
no deadline misses in the recorded checks. Paired filter output bits matched
over 262,144 samples. Both changes are automatic in future matching builds.
See [AMOLED memory](amoled-memory.md), [lores~](lores-cache.md) and their evidence.

**15 December 2026 — saved-network diagnostics and switch serialization:**
USB status now reports saved SSID/password presence without returning secrets;
manual setup requires a password or an explicit open-network choice. A second
network joined after a diagnostic restart. Current shared code also serializes
retry selection/issuance with configuration changes, and stops/configures/starts
the station when applying settings. Driver-stub tests cover this path; physical
switch testing is pending because the user replaced the board and asked not to
verify the new unit. The user subsequently reported all working; no new-board
verification was performed. All four Studio XIAO/AMOLED 44.1/16 kHz images were rebuilt.
All 213 Python Studio checks and 64 browser checks pass. See [Wi-Fi](player-wifi.md).

**15 December 2026 — USB Wi-Fi feedback and offline unpairing:** Studio now
shows USB-confirmed connection/IP, retry errors, board identity and report time;
cached reports are marked not live. Status is beside the connection controls
with an explicit refresh. Saved pairings can be removed locally while offline,
without touching board credentials. Active Wi-Fi sessions close only for the
removed ID; USB sessions remain open. All 274 Studio software checks pass.
At that baseline the connected AMOLED saw its intended network, but reported
connection failures and no IP. It reported only 479 bytes
of free internal RAM, making memory pressure a diagnostic priority. The user
reports the same board also fails on another network. No firmware or credentials
were changed during diagnosis. See [player Wi-Fi](player-wifi.md) and the
[verification record](../evidence/studio-wifi-status-unpair.json).

**15 December 2026 — saved Wi-Fi for fresh installs:** Studio can privately save
an SSID/password on this computer and configure/pair each new XIAO or AMOLED
after its firmware installation is verified. Credentials stay outside firmware
ZIPs, source artifacts and public jobs. Each board receives a unique pairing
key. Wi-Fi failure is reported separately from a successful firmware install;
normal updates preserve existing board Wi-Fi. Physical flash/readback/boot and
saved-setting confirmation passed on AMOLED; association remains pending.
The original 264 Studio software checks passed. See
[fresh-install Wi-Fi](first-install-wifi.md) and the
[verification record](../evidence/fresh-install-wifi.json).

**15 December 2026 — network-node master volume:** Studio can discover RNBO
players on an explicitly chosen private IPv4 subnet and set one percentage
across all ready paired nodes, retaining paused state and the selected connection.
The computer reuses existing authenticated player commands; firmware/DSP and
firmware RAM are unchanged. Results include per-node readback, partial failures
and unpaired/offline nodes. Physical multi-node qualification is pending. See
[network-node control](network-nodes.md).

**14 December 2026 — native message-list build compatibility:** A genuine
Max-exported SawChords patch exposed GCC 14's array-bounds diagnostic while
initializing a four-value message. Native exports now reuse the constant-bound
list-constructor fix previously limited to Voice PE LED lists. Destination
checks stay enabled; no warnings are suppressed and the Max patch is unchanged.
The repaired 16 kHz AMOLED package builds on the computer; hardware execution
has not been tested for this change. Compiler regressions and native list tests
(including UBSan) pass. See the [native export guide](native-export.md) and
[verification record](../evidence/native-list-initializer-build-fix.json).

**14 December 2026 — optional flash backups:** Studio first installs, firmware
updates (ZIP/source and paired RNBO slot) and the protected Voice PE installer
now default to no recovery backup. Studio offers unchecked, per-operation backup
options; image, board/layout and write verification remain required. Historical
flash-recovery binaries in this RNBO checkout were removed at the user's request
(63 files, 272.34 MiB); logs and build artifacts were retained. Qualification
runners accept optional existing backups and validate live partition tables.
Computer-only regression tests cover both modes; no hardware was flashed for
this change. All 290 RNBO-side and 12 companion checks pass. See the
[firmware guide](firmware-uploader.md#backup-and-verification) and
[verification record](../evidence/optional-flash-backups.json).

**14 December 2026 — secondary AMOLED native 16 kHz player:** Studio and Max now
offer explicit AMOLED 16 kHz / 256 selections alongside the default 44.1 kHz
player. The isolated firmware retains ES8311 mono output and the normal UI,
touchscreen metadata, OSC/web and uploads. Display CPU/rate labels use the real
rate. Software checks and cross-builds pass; physical AMOLED 16 kHz qualification
is pending. No board was flashed. See the [guide](amoled-native16.md) and
[verification record](../evidence/amoled-native16.json).

**20 November 2026 — XIAO web-server fixes:** Saved patch/drawing JSON now uses
PSRAM from initial startup, preserving internal RAM for Wi-Fi and the HTTP task.
The memory fix starts both services on the connected native-16k XIAO with its
saved patch and 3% volume retained. A subsequent browser test exposed an IPv4 vs
IPv4-mapped IPv6 Host-check bug; that check is corrected with regression coverage.
The user confirms live-page display and parameter control. USB readback records
90 web updates accepted/delivered, no drops/rejections, about 100 KB free internal
RAM, and zero lifetime audio errors/overruns/allocations. Other boards/rates and
sustained traffic remain unqualified. See the [fix record](../evidence/xiao-web-server-fix.json).

**20 November 2026 — OSC reception confirmed on XIAO:** The user confirms that
the OSC receiver works as expected. The preceding device readback showed
16 kHz / 256 frames and an active UDP 1234 listener. This is manual functional
confirmation, not a traffic/performance qualification. The initial parameter
HTTP startup failure and subsequent Host rejection are covered by the web-server fixes above; broader traffic tests remain pending.
See the [OSC guide](osc-parameters.md).

**20 November 2026 — explicit XIAO 16 kHz selection:** Max accepts
`profile xiao-16000-256-v1`, and Studio offers **XIAO ESP32-S3 · 16 kHz / 256**.
The Max export uses the genuine fixed 16000 Hz rate, submits XIAO explicitly and
retains the existing shared package ABI. Examples/help and the installed Library
helper are updated. The regular firmware menu now also offers a checked native-16k XIAO player for
single-runtime factory layouts. Selecting the patch profile does not install it;
use **Update player** separately. Existing SC/RNBO pairs retain their guarded
slot updater. No hardware flash was performed for this change.
See the [profile verification record](../evidence/xiao-native16-profile.json).

**17 November 2026 — XIAO dual boot in Studio:** Explicit XIAO
44.1 and 16 kHz / 256-frame build selections and **SC / RNBO** Instrument section now expose live
inspection, guarded runtime selection, RNBO-only slot updates and validated
Main package handoff. The companion pairing tools and inventory are reused;
initial pairing and rate migration are not exposed. Computer checks pass;
physical qualification of this new Studio workflow is pending. See the
[guide](xiao-dual-boot-studio.md).

**17 November 2026 — OSC and board parameter page:** The shared player now
receives Pi-style parameter messages on UDP 1234 and serves a small page on
HTTP 80, with blue sliders, number inputs and enum choices. Sender pacing,
generation/epoch checks and a fixed eight-update audio-block budget keep the
delivery bounded. Optional native-export metadata retains enum labels, visibility
and input aliases. Five cross-builds and computer checks pass; no board was flashed
for this feature. CPU/RAM, stack margins and two-node operation still need hardware
qualification. The AMOLED paired slot has very little headroom, so admission must
check the exact build. See the [guide](osc-parameters.md) and
[readiness record](../evidence/osc-web-readiness.json).

**16 November 2026 — patch-authored Voice PE LEDs:** `outport led_rgb` now
accepts shared RGB3, indexed RGB4 (0–11, others retained) and full RGB36 frames.
LED packages require envelope v5 and an audited optional ABI 1.1 tail; ordinary
modules retain their original ABI 1.0 prefix. Native Max exports at both rates
compile with zero imports; 1,000 real output changes make no late allocations.
Native-16 hardware readback checks cover formats, invalid-message preservation,
Pause/Resume and ordinary-package replacement. See the [LED guide](voice-pe-leds.md)
and [receipt](../evidence/voice-pe-led-output.json) for optical confirmation and
binary identities. Replacement testing exposed SPIFFS collection limits; reserving
inactive-file space and raising the collection budget resolved the reproduced
failure. Seventeen consecutive loads pass without retries on the final native-16
player, followed by all LED-format and Pause/Resume checks without retries.
Studio Wi-Fi upload passes, and the user subsequently confirms that patch-driven
RGB control is working well on the native-16 board. Native-48 hardware and
long-duration qualification remain pending.

**16 November 2026 — Voice PE USB stress and Wi-Fi:** Twelve alternating
replacements, 288 synthetic parameter updates and twelve Pause/Resume pairs
pass without reported runtime faults. Saved paused startup now verifies two
audio-owner callbacks with PCM forced silent, freezes again, then permits radio
startup. This removes the first build's USB-Resume dependency. An early explicit
Resume consumes the same bounded verification count. Native-16 restart checks,
authenticated wireless uploads/controls and a 44.95-second wireless soak pass;
the soak measured 6.55% mean / 11.69% peak render load. Invalid pairing keys
reject. Binary identities and measurement scopes are kept separate in the
[follow-up receipt](../evidence/voice-pe-wifi-stress-16000.json). No native-48,
physical power-cycle, rapid physical-edge or analog click qualification is
implied. Small internal-RAM variation during repeated loads remains flagged
for a longer soak; PSRAM use stayed stable.

**16 November 2026 — first Voice PE native-16 hardware session:** Protected
application installation and backup/readback passed without changing XMOS,
bootloader, partition table, storage or NVS. The built-in speaker's 440 Hz sine
is user-confirmed clean at 30%; post-volume capture verifies silence at 0% and
Pause, and approximately 440 Hz at 30%. Button/dial/ring and microphone-switch
behaviour are user-confirmed. A 119.94-second idle controls/delay run with USB
polling measured 5.99% mean / 8.26% peak render load, no reported fault counters
and no observed heap loss. Host and device reject a 48 kHz package without
replacing the active/saved native-16 patch. Normal reset restores that patch
paused at 0%; deliberate Resume succeeds. This is initial native-16 evidence,
not full qualification or a native-48 pass. See the
[hardware receipt](../evidence/voice-pe-hardware-16000.json).

**16 November 2026 — Voice PE hardware-test preparation:** Two explicit native
profiles now propagate through Max export settings, host preparation/rendering,
Xtensa modules, package headers, player admission and rate-correct telemetry.
The port reuses the donor's safe GPIO/clock/codec/I²S backend, adds semantic
dial/button/microphone-mute bindings (envelope v4), board status ring, muted
startup, replacement fades/drain, protected ESP-only installation and bounded
digital capture. Genuine Max exports are built at both rates. Hardware audio,
clocks, controls, persistence, loaded Wi-Fi and CPU qualification are pending;
programmable LED output remains unavailable. See the [guide](voice-pe.md) and
[readiness receipt](../evidence/voice-pe-readiness.json).

**13 November 2026 — automatic native delay storage:** Future Studio/Max builds
and default CLI preparation now use Float32 storage for reviewed internal
ordinary `delay~` rings. Unsupported forms and other buffer families retain
native storage, with conversions, fallback reasons and memory savings recorded
in build provenance. Delay sizes, algorithms and scheduler precision are
unchanged. Existing packages/firmware are unchanged; hardware timing and audio
checks remain pending. See the [policy](native-delay-storage.md).

**13 November 2026 — native delay storage research:** A separate computer-only
SawSAHArpy trial changes its reviewed internal delay ring from Double to Float32
storage, saving 128 KiB while preserving its capacity and generated algorithms.
Host numerical comparisons and ESP32-S3 cross-builds are recorded separately
from pending hardware timing/listening checks. Studio defaults and installed
firmware were unchanged during that trial; the later default change is recorded
above. See the [investigation and hardware follow-up](native-delay-storage.md).

**7 November 2026 — AMOLED patch-area parameters:** Inline
`@meta "{'esp32':{'type':'touchscreen','axis':'x'}}"` (also `y` and `pressed`)
now binds parameters to the patch drawing rectangle only. Buttons, output volume
and the Params multisliders retain their own controls. Leaving the rectangle,
changing pages, pause and maintenance cancel held gestures; coordinates hold on
release. Packages require envelope v3 and updated AMOLED capability admission.
Both firmware profiles compile; real Max export/build preserved all three
example bindings. Native gesture/parser, package, upload and regression checks
pass. Physical finger interaction and listening remain pending; no board was
flashed for this change. The example is installed in the Max Library helper
folder and the current firmware ZIPs have been rebuilt. See the
[touchscreen guide](touchscreen-inputs.md) and
[receipt](../evidence/amoled-touchscreen-inputs.json).

**7 November 2026 — current firmware selector:** Studio's **Player firmware**
section now lists current local XIAO and AMOLED USB/Wi-Fi builds. The list checks
source freshness and image integrity; choosing an option stages the exact checked
bundle without building or flashing. Missing/stale builds are marked unavailable,
and the file picker remains available. A real browser selection prepared the
current AMOLED image successfully; no new board write was performed. Server
checks (127) and browser checks (34) pass. See the
[firmware guide](firmware-uploader.md#choose-the-current-player).

**7 November 2026 — firmware ZIP correction:** The initially supplied AMOLED ZIP
was a valid older player build without Wi-Fi. It has been replaced locally with
a current-source build including `player_network` and `esp_wifi`; the XIAO ZIP
already matched current sources. The ZIP builder now refuses stale builds and
requires the network component. Both current bundles pass image validation;
the replacement AMOLED image has not been flashed or functionally checked on
hardware in this correction. See the
[build receipt](../evidence/current-player-firmware-bundles.json).

**7 November 2026:** A Max 9.1.4 session returned no native patcher object to
V8, including in an independent minimal probe (`JS peer class of jspatcher not
found`). The Max helper now stops with an actionable message before export and
drives its panel status without that API. Its 15 helper tests and two package
tests pass. A full Max restart restored the API, and a fresh embedded-sine export
and Studio build completed with its six-node drawing and a verified 48,855-byte
package. No board was touched. This records recovery of that session, not a fix
inside Max. See the [receipt](../evidence/max-patcher-startup.json) and
[troubleshooting](../host/max/README.md#max-patcher-scripting-unavailable).

**6 November 2026:** Cycling ’74’s C++ Minimal Export from Max is now the only
supported patch frontend. Studio accepts complete export folders/ZIPs, validates
and compiles C++, runs a native startup screen and creates `.rnbopkg` for the
existing player. `.rnbopat` is optional drawing data only. See
[export instructions](native-export.md) and the [wrapper review](native-wrapper.md).

The page is now **RNBO ESP32 Studio**. Its visible **Player firmware** section
accepts checked prebuilt player ZIPs without compilation, alongside local builds.
**Update** preserves the existing RNBO layout and saved data; **First install /
replace other firmware** requires an explicit erase acknowledgement, backs up
the complete flash, then installs bootloader/table/player and verifies readback
and startup. It uses the ROM bootloader without requiring old RNBO firmware.
Both paths have simulated-device coverage. A user-initiated physical AMOLED first
install passed full backup, all image readbacks and player startup checks; physical
XIAO first install and listening remain pending. See the
[receipt](../evidence/studio-firmware-uploader.json) and
[firmware guide](firmware-uploader.md).

Retained: the shared module ABI, player, saved Main, package loader, audio drivers,
USB/Wi-Fi, live parameters, physical-input metadata, MIDI infrastructure and
AMOLED drawing/multisliders/meter. The wrapper itself is unchanged. The old
importer/custom visual Gen lowerer is in `archive/importer`; Auto/Trial and
importer-specific rewrites are no longer supported Studio profiles.

The [real Max comparison](native-export-comparison.md) covers eight programs.
Five complete output pairs agree exactly; two share runtime faults. Native Gen
modulo now compiles, with tiny recorded rounding differences against its original
zero-tolerance oracle. Three matched XIAO contexts pass all 12 A–B–B–A runs;
medians are unchanged at 318, 141 and 42 µs. No general performance gain or
complete-object qualification is claimed.

A fresh native Max sine Main also passes the migrated Studio HTTP build and
XIAO load/control/Pause-Resume checks: 31.41 seconds observed without runtime
or deadline faults, 737.5 µs polled median player render (12.70%). Listening
confirmation remains pending; the previous package and controls are restored.
See the [player receipt](../evidence/xiao-native-export-player.json).

The [Max build helper](../host/max/README.md) now exports live embedded RNBO
patches, captures their drawing and submits a Studio build without a separate
`.rnbopat`. An actual unsaved `*~ 0.5` edit produced a checked package and seven-node
drawing while the saved source retained six nodes. All 8,192 captured Float32
words match the original native sine scaled by exact 0.5. This is host integration
evidence; no new hardware upload or listening claim is made. See the
[integration receipt](../evidence/max-embedded-build.json).

The helper also accepts explicit `upload usb` / `upload wifi` messages and
`build_upload usb` / `build_upload wifi` for compile-then-load. Optional USB ports
or paired Wi-Fi IDs select the target; ambiguous boards reject. The extension
uses the existing package upload paths, preserves plain build-only behaviour and
cannot install firmware. An actual Max-triggered USB upload now passes on XIAO,
including parameter readback, Pause/Resume and saved-package persistence across
an actual reboot. A 12.32-second, 24-poll observation records zero faults at zero
output volume; the polled render median is 647.5 µs (11.15%). This is a separate
workflow check, with no listening or captured-output claim. The previous package,
firmware and controls are restored. Wi-Fi upload from Max remains pending because
the saved network is unavailable. See the
[USB receipt](../evidence/max-usb-upload-player.json).

The helper also has a reproducible [Max package ZIP](https://little-scale.github.io/esp32s3-rnbo/downloads/esp32s3-rnbo-max.zip)
with the abstraction, scripts, example and help patch; Studio remains separate.

Actual Max exports also preserve all three inline physical-input bindings in
the example through native package preparation. The native silent MIDI monitor
passes software delivery and UART1 internal loopback on XIAO: 206 delivered
messages, zero drops/overflows/errors, running status, 96 software plus 96 UART
clocks, system messages and note recovery. The original Main, volume, parameters
and UART setting are restored. External MIDI, USB-host and physical input-response
checks remain pending. See the [retained-feature receipt](../evidence/native-retained-features.json).

Remaining wrapper work includes dynamic list allocation and scheduler/ramp
semantics. Native export reproduces the compound curve late allocation and line
ramp platform error; it does not resolve those faults by itself. Runtime version
qualification is still pinned to RNBO 1.4.4.

The [ramp diagnosis](native-ramp-diagnosis.md) now identifies the event-rate `line`
fault as a Float32 clock-endpoint loop exhausting the queue, and compound `curve~`
as active-ramp list growth beyond 16 inline elements. Private candidates complete
both runs; timeline disagreement and reservation bounds remain separate work.
Neither production wrapper nor Studio's arithmetic baseline is changed.

The previous 1,072/1,455 scoped inventory outcomes and optimisation gains remain
historical importer-route evidence. The [public dashboard](https://little-scale.github.io/esp32s3-rnbo/)
links them separately. Previous [status prose](../archive/docs/docs/STATUS.md)
and the complete [`fcef6af` checkpoint](https://github.com/little-scale/esp32s3-rnbo/tree/fcef6af) preserve their context.
The broad testing goal is **paused**, and is not restarted by this migration.
