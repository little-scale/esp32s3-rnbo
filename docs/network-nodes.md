# Network nodes: master volume and patch restart

Open **Network nodes · volume & restart** in Studio's Instrument column.

**Restart N patches** next to global volume reloads each capable node's own
saved patch from its initial state and starts playback at its current master
volume. It requires an updated player and a saved Main patch. Results are
confirmed per node; unavailable/unsupported nodes are skipped. See the
[restart guide](patch-restart.md) for behavior, firmware installation and limits.

1. Choose the network subnet. Studio suggests `/24` ranges from this computer's
   local IPv4 interfaces and saved player addresses. The computer and players
   must be reachable on that network. You can type another private subnet,
   limited to 256 addresses, such as `192.168.1.0/24`.
2. Click **Find network nodes**. The list shows board IDs, addresses, current
   master volumes and availability. Scanning does not change audio.
3. Enter a whole percentage from **0 to 100**, then click
   **Set N nodes to X%**. This changes every ready paired node in that scan.
   Zero sets their master volume to zero. Paused nodes stay paused.

The operation is one action across the found nodes, not a sample-synchronised
change. It changes the player's master volume, not a patch parameter or the
startup volume embedded in a package. It does not upload a package, restart a
node, resume audio or install firmware. Current Wi-Fi-capable player firmware
already supports the commands; no firmware update is required for this feature.

Each node needs its existing USB Wi-Fi pairing with this Studio once. Unpaired
players are listed but cannot be controlled until paired. Only confirmed
players in the selected subnet are targets; saved players on other networks
are excluded. No controls are sent automatically when opening the section,
editing the volume, or changing the subnet.

Results are confirmed per node with authenticated status readback. Unavailable
nodes are reported and skipped. If a reply is lost, a volume may have changed
without confirmation: Studio does not retry it. Find nodes again before another
attempt. After every node confirms, Studio permits another explicit volume
change using a fresh batch identity. A scan expires after five minutes.

The player supports one authenticated command connection at a time. Studio
reuses its own selected Wi-Fi connection for that node. A player occupied by
another application may show as unavailable; disconnect the other application
and scan again.

## Cost and scope

For live control of one node from Max, send
`volume wifi <paired_board_id> <0-100>` to `rnbo.studio` or `rnbo.instrument`.
It needs no build or subnet scan and keeps the selected Studio connection.
See the [Max helper messages](../host/max/README.md#live-node-volume).
The existing firmware's signed volume command and readback are reused.

All discovery runs on the computer, only when requested. It reads the existing
TCP 8789 greeting, then authenticates saved pairings and requests `player-info`.
It uses up to 16 parallel greeting probes and eight parallel authenticated
checks/control operations, with bounded timeouts. There is no continuous network
scan, new firmware task or mDNS dependency. Volume uses existing authenticated
commands. Explicit restart requires the updated player and performs a normal
candidate load outside the audio callback; see its preparation-memory limits
in the [restart guide](patch-restart.md).

Discovery refreshes a saved address only after successful authentication.
Mutations pin the discovered board ID, address, pairing key and firmware identity.
Conflicting IDs are excluded. Pairing keys never appear in the browser's results.
Builds, uploads, single-device controls and node batches share Studio's operation
lock. The selected USB/Wi-Fi connection is retained; the batch does not switch
Studio's selected device or open USB.

The HTTP interface uses the usual localhost/Origin/CSRF rules:

- `GET /api/nodes/options`: suggested subnets; no discovery traffic.
- `POST /api/nodes/scan` with `{"subnet":"192.168.1.0/24"}`: discovery and signed status reads.
- `POST /api/nodes/volume` with `{"scan":"<latest batch identity>","value":10}`:
  apply to that immutable target set. Caller-supplied node addresses or IDs are
  not accepted. A repeated request with a consumed batch identity is rejected.
- `POST /api/nodes/volume-one` with `{"id":"<paired board ID>","value":25}`:
  one explicit node, using only its saved pairing/address; no subnet scan or
  connection switch. Returns `id`, `ip`, `volume` and `confirmed:true` after
  signed readback. Paused state and patch generation must remain unchanged.
- `POST /api/nodes/restart` with `{"scan":"<latest batch identity>"}`:
  restart the capable saved-patch nodes in that immutable target set; retain
  volumes, start playback, report per-node results and never retry uncertain
  writes. Unsupported/unavailable nodes are skipped.

Simulated network tests cover signed framing, current-session reuse, readback,
unpaired/offline nodes, changed credentials/firmware, duplicate IDs and lost
replies. Physical multi-node volume qualification remains pending.
