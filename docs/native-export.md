# Export from RNBO in Max

**Cycling ’74 C++ Minimal Export is the only supported frontend.** Studio
compiles the exported C++ and packages it for the stable player. It does not
rebuild a `.rnbopat` graph, lower visual Gen or invoke RNBO’s internal generator.

## In Max

Use the RNBO export sidebar, choose the **C++ Source Code** target and configure:

| Setting | Required value |
| --- | --- |
| Minimal Export | On |
| Copy Library | On; include the complete matching `common/` directory |
| Fixed Sample Rate | 44100 by default for XIAO/AMOLED, or 16000 for their matching native16 players ([AMOLED guide](amoled-native16.md)); explicit [Voice PE profiles](voice-pe.md) use 48000 or 16000 |
| Fixed Vector Size | 256 |
| Main audio channels | 0 inputs, 2 outputs |
| Exported class | Any ordinary C++ identifier; Studio detects it |
| Runtime | Recommended minimum RNBO 1.4.4; include the export's matching runtime |
| External assets/services | Not supported by this player yet |

Set voices/polyphony, Gen algorithms, maximum delays and initial parameter values
in Max before export. Include parameter metadata (`@meta`) in the object when
using [physical inputs](physical-inputs.md). MIDI input and parameter metadata
must be present in the generated description, not just a drawing attachment.

Keep the generated header, `description.json`, `dependencies.json` and matching
`common/` together. Studio accepts that **folder or a ZIP containing one export**.
Header names other than `rnbo_source.h` are accepted and normalised without
changing header bytes. Runtime source `.cpp` files copied by Max are accepted;
Minimal compilation uses the header-only runtime units. Preserve generated
licence notices. The pinned runtime MIT notice is supplied if the export lacks it.

RNBO 1.4.6 is supported after the Max 9.2.2 update. Its copied runtime headers
were compared with 1.4.4: the version header and three exceptional-value math
checks changed; other header contents matched. The adapter retains these
upstream changes and records the actual runtime version in the manifest. The
integer-wrap correction checks the actual required kernels and compile-time
types for native exports. Header/version differences produce advisories; they
do not prove an actual incompatibility. Existing correction names containing `1.4.4` identify the original
algorithm review and do not relabel the supplied runtime. See the
[compatibility record](../evidence/rnbo-runtime-146.json) and
[upstream release notes](https://cycling74.com/releases/rnbo/1.4.6).

Version checks are **advisory**. Versions below the recommended minimum 1.4.4,
and versions outside the reviewed 1.4.4/1.4.6 set, warn and proceed. Studio shows
the warning beside the build, keeps it in the job/output and prepared manifest,
and sends a `warning` status through the Max helper. Compatible exports can
still compile and upload. Unknown versions are not automatically qualified.
Missing/malformed runtime identity, required source/type incompatibilities,
compiler errors and module ABI failures can still stop the build with their
specific cause. Historical importer research retains its exact fingerprints.
See the [advisory policy record](../evidence/rnbo-advisory-version-policy.json).

This compatibility update runs on the computer. Restart Studio after updating
its source and retry `build` or `build_upload` in Max. Board firmware and saved
packages do not need updating for this change. Physical performance/listening
with 1.4.6 remains a separate check.

Native Max exports receive the reviewed constant-bound list-constructor fix.
This makes the copy loops use their fixed initializer count, retaining checked
destination indexing. It prevents GCC 14 from rejecting messages such as
`1 0 0 100` with `-Werror=array-bounds`. The same fix previously applied only to
Voice PE LED lists; it now applies to native exports for every supported board.
Original export files and DSP algorithms remain unchanged. Archived importer
qualification fixtures retain their separately pinned runtime fingerprints.

Native preparation also corrects the [lores~ constant-resonance cache](lores-cache.md)
when its compared Double literal cannot exactly match the stored Float32 value.
Only that comparison is cast to the cache's `number` type. Coefficient math and
filter state retain their exported expressions; unrecognised forms are retained.
This is automatic for new builds from Studio or Max. Existing packages need a
rebuild; no special option or object substitution is required.

## In Studio

Run `./host/studio.sh`, then open [RNBO Studio](http://127.0.0.1:8788).
Choose **Open export folder** or **Open export ZIP**, set startup volume/arena,
and **Compile export**. Optionally attach the same `.rnbopat` using **Add patch
drawing**. Drawings are display-only; changing one cannot change the DSP. They
are not checked for semantic equality with the C++ export. Re-export in Max after
changing the audio patch.

The build records raw and prepared source identities, runs a native startup
screen, builds a board-independent module, and produces `.rnbopkg`. Install a
player once, then upload packages by USB or paired Wi-Fi. Packages from previous
builds remain loadable if their ABI and admission checks still pass.

## Current limits

The adapter supports numeric parameters (Studio/player maximum 32), one MIDI
input port and stereo Main output. External data/files, signal parameters,
arbitrary message ports and MIDI transmission are not implemented.
Voice PE has one explicit message-output extension: [outport led_rgb](voice-pe-leds.md)
accepts RGB3, indexed RGB4 and full RGB36 lists through envelope v5. Other message
ports remain unsupported. Exporting
successfully in Max does not prove support for those services. Low-level FX
modules remain useful for qualification but are not a separate player patch slot.
MIDI output rejects by default; the low-level preparer has an explicit discard
policy when deliberately required.

Audio uses `RNBO_USE_FLOAT32`; scheduler time stays Float64. New Studio builds,
including builds submitted from Max, automatically convert reviewed internal
ordinary `delay~` rings to Float32 storage. Unrecognised forms and other buffer
families retain their native storage. The manifest/provenance records conversions,
fallback reasons and bytes saved; Studio shows the memory saving in build results.
Delay capacity and interpolation algorithms are unchanged. This default follows
the computer-side [storage trial](native-delay-storage.md); target timing and
audio checks remain pending. Low-level preparation accepts
`--delay-storage float64` for a native-storage comparison build.

Studio otherwise uses `float32-strict` and existing recorded compatibility fixes.
Previous Auto/Trial/kernel rewrites, comb caps and source regeneration are
historical research options, not current Studio modes. Their measured benefits
must be requalified on native exports before reintroduction. A patch that needed
Auto/Trial to meet its deadline may be too slow when rebuilt with the baseline;
its existing admitted package remains loadable.

The runtime/allocator/scheduler are still our responsibility. Read the
[wrapper review](native-wrapper.md) and [comparison evidence](native-export-comparison.md).
RNBO upgrades require a separate adapter/version check; do not mix runtime headers
from different exports. Nothing in this migration automatically updates Max.

Primary references: Cycling ’74’s [Minimal Export guide](https://rnbo.cycling74.com/learn/minimal-export)
and [C++ target overview](https://rnbo.cycling74.com/learn/the-cpp-source-code-target-overview).
The complete command-line sequence is in [host tools](../host/README.md).

## Build the live patch from Max

Use the [Max build helper](../host/max/README.md), or open
[embedded-sine.maxpat](../host/max/embedded-sine.maxpat) as an example.
It exports the live `rnbo~` directly, captures its drawing from memory and submits
both to Studio. The RNBO patch stays embedded; no standalone `.rnbopat` is needed,
and unsaved edits can be included. `build` compiles only; `upload usb` /
`upload wifi` loads the completed package. `build_upload usb` / `build_upload wifi`
exports, compiles and then loads on success. An optional port or paired device ID
selects a specific board. An optional trailing percentage sets the package's
startup master volume, for example `build_upload usb 25` or
`upload wifi 001122aabbcc 25`. Wi-Fi pairing is still set up in Studio first.

The helper is placed in the surrounding Max patch, alongside `rnbo~`. It uses
Cycling ’74’s documented export message and export-status reporting, plus Max
scripting for drawing capture. Its Node for Max client submits to the existing
local Studio API and returns a link to that exact job. It does not interpret
RNBO/Gen objects for DSP. See the helper guide for installation, controls,
drawing limitations and the real in-memory-edit integration check.

The local API remains available to other clients: get `/api/status` for the
current session token; post exported files to `/api/build` with `X-Studio-Token`;
poll `/api/job?id=...` until ready/failed. Folder payloads contain `export_files`
entries with `path` and `data_base64`, plus a `name` and optional `visual_patch`.
`/?job=<id>` opens an existing job in Studio without recompiling or uploading it.

Primary references: [RNBO export messages](https://docs.cycling74.com/legacy/max8/refpages/rnbo~),
[Max object/subpatcher scripting](https://docs.cycling74.com/apiref/js/maxobj/),
and [Node for Max](https://docs.cycling74.com/reference/node.script).
