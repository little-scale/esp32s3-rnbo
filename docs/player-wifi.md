# Player Wi-Fi

> **Current intake:** create C++ with Max’s [Minimal Export](native-export.md), then compile/package it in Studio. `.rnbopat` is drawing data only. Hardware interfaces below are retained; earlier patch/compiler measurements apply only to their recorded builds.

RNBO Studio can provision a stable player over USB, then use an authenticated
connection on the local network for package loads and live controls. Player
installation and updates still require USB. There is one self-contained Main
patch; effects stay inside it. See the [Studio instructions](../host/studio/README.md)
for installation, compilation and package loading.

## Setup

1. In Studio, install/update the matching player over USB, then connect using USB.
2. Open **Wi-Fi setup & status · via USB** and choose **Scan nearby networks**. Audio pauses
   during the scan. It returns at most 24 visible, unique UTF-8 network names,
   strongest first. Scanning does not save settings or join a network.
3. Select a personal/open network, enter its password, and choose **Save Wi-Fi &
   pair**. Hidden UTF-8 names can be entered manually. Enterprise, WEP, WAPI and
   other unsupported authentication forms are excluded from scan results;
   unrepresentable/control-character names are skipped.
4. Keep USB connected until the section reports **Wi-Fi connected**, **Confirmed
   over USB**, and an IP address. **Settings saved** confirms credential storage,
   not network association. Select the saved player under
   **Wi-Fi**, then connect. Keep the board powered when disconnecting USB.

Studio generates a random 32-byte pairing key. Network credentials travel over
USB only; the password is cleared from the page after sending. The board saves
its credentials and key in a player-owned NVS blob. Studio keeps the pairing key
and numeric address privately under ignored `build/private/studio/`. Manual
USB setup does not save the network name/password on the computer; the separate
optional [fresh-install setup](first-install-wifi.md) does. Credentials and keys are
not returned in player status or included in public evidence.

The computer and board need a reachable local IPv4 connection. Studio uses the
saved private address; [Network nodes](network-nodes.md) can also explicitly scan
a selected local subnet. If DHCP
changes the address, use **IP address override**, or connect over USB to refresh
the pairing.

## USB confirmation and troubleshooting

The USB setup section sits below the connection controls and remains visible
while USB is selected. It shows connected/disconnected state, the board's retry
error, board ID, last-check time and a selectable Wi-Fi address. **Refresh USB
status** asks the connected board again without changing credentials, restarting
it or switching this computer's network. Normal player polling updates the same
display, including a later DHCP address after **Save Wi-Fi & pair**.

USB confirmation works even when the computer is on a different Wi-Fi network.
Uploading over Wi-Fi still requires reachability from the computer. A pairing
saved in Studio does not prove the board joined the network. Disconnecting USB,
changing the selected board or failing to read status marks the previous report
as **not live**. Cached addresses are not presented as newly confirmed.

The 15 December AMOLED investigation found a visible target at −53 dBm/channel 9,
saved configuration, retry reasons 4/205 and no IP. The user also reports failure
on a second network. Internal free memory was only 479 bytes, with about 7.86 MiB
PSRAM free. The web service recorded 14,451 internal bytes before starting; its
configured task stack is 12,288 bytes, and it starts before association. Memory
pressure was a concrete firmware candidate. The subsequent
[LVGL pool relocation](amoled-memory.md) freed about 64 KiB of internal capacity;
the same board joined and served its parameter page without resending credentials.

Current firmware additionally reports the saved `ssid` and `password_set` boolean
over USB/authenticated player status. These confirm what the board stored, rather
than merely what the editable form contains. Password bytes and pairing keys are
never returned. The UI displays **Saved on board** separately from editable fields.
It requires a password or the explicit **open network** checkbox before manual
setup; a scanned secured network cannot be saved as open. Password clearing after
submission does not mean the board lost its password.

Reason **201** means the connection scan did not find the target access point;
it is not a specific wrong-password diagnosis. It can also accompany an open/
secured-network configuration mismatch. See the
[ESP-IDF reason-code table](https://docs.espressif.com/projects/esp-idf/en/v5.5/esp32s3/api-guides/wifi.html#wi-fi-reason-code).
The user's second network was visible to the board and had a password saved;
it joined after the diagnostic firmware restart. Current builds therefore also
stop the station before changing configuration and block retry attempts during
that transition. Issuing a retry is serialized with the configuration state
transition, preventing a reconnect using the old settings. The real functions
pass driver-stub tests including failed stop/set/start paths; final hardware
network-switch testing remains pending after the user changed boards.

## Remove a pairing or clear board settings

**Saved Wi-Fi pairings** is available in the Instrument column for either
transport, including with no connected board. Each entry shows its name, plain
selectable board ID, saved address and **Remove pairing** button. Removal works
when the unit is offline or on a different network. It deletes this computer's
saved pairing key only; it leaves the board's Wi-Fi settings, saved Main and
other computers' pairings unchanged. Pair over USB again to restore access.

Removing the active Wi-Fi player's pairing closes that connection. It never
opens USB or chooses a different Wi-Fi player automatically. An existing USB
connection is retained. Reviewed network-node volume batches are invalidated;
find nodes again before applying a bulk change. Removal is blocked during
builds, uploads and other exclusive operations.

**Clear board Wi-Fi & unpair** is the separate USB-only action that removes the
connected board's network credentials/key and its local pairing. This does not
erase Main packages or the computer's optional fresh-install credentials.
An offline local removal cannot remotely revoke a key held by another client.

The local `GET /api/wifi` response includes `wifi`, public `paired` entries and
`observation` (`observed_at` in Unix seconds, `transport`, `device_id`, `live`).
Player snapshots carry the same report metadata as `wifi_observation`.
`POST /api/wifi/unpair` accepts exactly `{"id":"<12 lowercase hex digits>"}`
and uses the existing localhost/Origin/CSRF checks. It performs no board I/O and
returns the removed ID, whether a Wi-Fi session was closed, and updated public
pairings/status. Repeating removal of an absent ID is harmless.

## Transport and security

The player listens on TCP port **8789**, serving one client at a time. This is
station mode only: there is no setup access point or Internet service. HMAC-SHA256
authenticates commands and replies and binds them to fresh server/client nonces
and ordered sequence numbers. It provides integrity and replay protection,
**not encryption**. Package contents, metadata and controls remain observable to
someone able to inspect network traffic. Use a trusted LAN; do not expose the
port to the Internet. Native packages remain trusted executable code, without
memory isolation.

Each connection begins with a JSON hello containing `protocol:"rnbo-wifi-v1"`,
`nonce` and `device_id`. The server nonce is 32 random bytes expressed as 64
lowercase hex characters. The client supplies its own fresh nonce:

```text
{client_nonce, auth}
auth = HMAC-SHA256(key, UTF8("RNBO-WIFI1 AUTH " + server_nonce + " " + client_nonce))
```

After `{"authenticated":true}`, requests use `{seq,command,mac}` with consecutive
integer sequences starting at 1. Replies use `{seq,response,mac}`; `response` is
the exact JSON reply text carried as a JSON string. MACs cover these exact UTF-8
messages and are encoded as lowercase hex:

```text
RNBO-WIFI1 REQUEST <server_nonce> <client_nonce> <decimal_seq> <command>
RNBO-WIFI1 RESPONSE <server_nonce> <client_nonce> <decimal_seq> <response>
```

Commands are printable ASCII, at most 8,191 bytes before the newline. Framing,
JSON fields, sequences and MACs are checked before dispatch. Invalid input closes
the connection. Nonce and sequence binding prevents reuse of an earlier session;
the fresh client nonce also prevents replaying an entire old server transcript
to the host. MAC comparisons use a constant-time digest comparison.

Wi-Fi scan, setup and forget are USB-only commands. Package transfers retain
their transport/session owner until completion, abort or timeout. The network
task queues commands to the control owner; it does not run DSP or manipulate a
live image. A timed-out mutating command is not automatically repeated. Reconnect
and inspect the saved/running identity before deciding to retry.

## Audio and recovery

Credential writes, scans, driver startup and package maintenance occur while the
audio/DMA owner is parked. Wi-Fi driver storage is RAM, driver NVS is disabled,
and PHY calibration storage is disabled. Only the explicit provisioning operation
writes the credential blob. Unconfigured boot loads no radio driver or TCP task.
When boot is verifying a Main, saved Wi-Fi waits until that preparation guard
clears through healthy audio blocks; an empty player has no Main verification to
wait for. Radio startup is kept outside the unverified Main's guard window.
Voice PE deliberately restores paused. Its audio owner verifies two callbacks
with PCM forced silent, then freezes the patch again; a healthy check can clear
the guard and permit saved Wi-Fi without an initial USB Resume. Input events
remain disabled during that check. This does not resume audible playback.
Reconnect attempts use a bounded backoff. Network work is on core 0; it does not
establish real-time audio headroom or gapless replacement.

An early configured-player trial repeatedly overflowed the **2,304-byte
`sys_evt` stack** while retrying a disconnected network. That fault is retained.
The correction reduces the application Wi-Fi event callback to a small scalar
mailbox update, moves formatting/socket work out of the event task, and reserves
**8,192 bytes** for the system event task. The compiled application callback has
a 32-byte local frame and only critical-section entry/exit calls; this is not a
bound on the complete system handler chain.

The corrected XIAO image has complete application readback and running-identity
verification. A 35-sample, 34.5-second observation of repeated connection failures
recorded no reboot or DSP fault, and the temporary test settings were removed.
Actual on-board scans succeeded, with three networks visible in the final Studio
trial. The running package remained active through maintenance. The AMOLED image
compiles; its device trial remains pending.

A real network association and pairing subsequently passed. The current `bbb`
package was reloaded using authenticated Wi-Fi with **no USB serial handles
open**: its generation advanced, package/source identity matched, audio frames
advanced and player firmware identity stayed unchanged. The USB cable supplied
power; physically disconnecting that power cable was not part of this test.
Wireless volume and state-preserving Pause/Resume passed, and an incorrect
pairing key was rejected. Audio was left muted for overnight work.

The sanitized [Wi-Fi evidence](../evidence/player-wifi.json) records these gates
separately. No AMOLED network execution, encrypted transport or exhaustive
power-interruption claim is made.
