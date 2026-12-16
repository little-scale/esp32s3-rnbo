# Restart a saved RNBO patch

**Restart patch** creates a fresh instance of the saved Main package and starts
playback again at the node's current master volume. Parameters return to their
authored initial values, delay buffers and other DSP state are rebuilt, timers
start again and `loadbang` fires again. Unseeded random choices can change.
Normal startup warmup and candidate checks still apply.
Physical bindings, MIDI and OSC can then change the new instance's parameters
as usual; physical controls resume supplying their current input values.

## One player

Connect by USB or paired Wi-Fi in Studio's **Load & play** section. Under
**Live controls**, click **Restart patch**. A paused patch also starts playing.
The current volume is retained; the package's startup-volume setting is not
changed. No build or package transfer is required.

The installed player must report `patch_restart_version: 1` and have a saved
Main patch. Older firmware shows an update message and disables restart. Install
the current matching board/rate firmware over USB using **Update player**;
stored packages and Wi-Fi settings are retained. This is a player update, not
a patch recompilation.

## Network nodes

Open **Network nodes · volume & restart**, choose the subnet and click **Find
network nodes**. **Restart N patches** beside global volume operates on the
restart-capable, paired nodes found in that scan. Each node reloads its own saved
patch at its own current volume. Nodes restart independently; this does not
establish a shared musical clock or simultaneous sample boundary.

Scanning does not change playback. Older firmware, unpaired/offline nodes and
nodes without a saved patch are skipped. Results report confirmed, unconfirmed
and skipped counts. The selected connection remains in place, including when it
is reused for one target. There is no USB fallback for network batches.

## Confirmation and failure handling

The firmware accepts `player-restart <generation> <package_sha256>` over the
existing command transports. It verifies the active identity, refuses an upload
or maintenance conflict, parks audio and reads the current saved package. The
saved bytes must match the active package. A new candidate passes the ordinary
load checks before activation; preparation failures keep the previous instance.
An audio-driver resume failure is reported and leaves playback paused.

The saved package is not rewritten. The ordinary native-startup recovery guard
still applies. Restart uses the same candidate memory/admission path as a normal
package load, so insufficient preparation memory can prevent a restart.

Studio confirms one generation advance, the same package, retained volume and
playing state by reading status back. A restart write is never automatically
retried: a missing reply can mean the patch already restarted. Scan/refresh before
an explicit retry. Network batch review tokens expire after five minutes and
are consumed before writes; partial failures require a fresh scan.

## Verification

All four XIAO/AMOLED 44.1/16 kHz player builds compile. Portable tests exercise
the actual firmware transaction, including stale/busy checks, ownership and
rollback, under UndefinedBehaviorSanitizer. USB and authenticated Wi-Fi doubles
check one-write/readback behavior, lost replies, generation changes, retained
volume and old-player refusal. Browser tests cover selected/global controls and
partial results. Hardware validation of restart remains pending; no live nodes
were restarted during implementation. See [evidence](../evidence/patch-restart.json).
