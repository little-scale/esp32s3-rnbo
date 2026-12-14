# Saved Wi-Fi for fresh firmware installs

Studio can install a new XIAO or AMOLED player and configure its Wi-Fi in the
same operation, including when the board starts with unrelated firmware.
This works with the current firmware ZIPs and **Build player from source**.
No firmware modification or special Wi-Fi firmware ZIP is needed.

1. Choose **First install** and your USB device/player firmware.
2. Open **Wi-Fi credentials for new boards**. Enter the SSID and password,
   or explicitly select **Open network (no password)**.
3. Click **Save for fresh installs**. This stores the setup on this computer
   and enables **Connect to saved Wi-Fi and pair this board after flashing**.
4. Acknowledge the erase and click **Erase, install & set up Wi-Fi**.
   Studio verifies firmware/boot first, then sends the saved credentials over
   USB, creates a unique pairing key for that board, and waits for an IP address.
5. Connect the next chip, refresh/select its USB port, acknowledge that chip's
   erase, and repeat. The Wi-Fi choice stays enabled for the next fresh install.

The password field remains blank after saving. Leaving it blank while saving
the same SSID keeps its saved password. Save changed credentials before flashing;
unsaved edits block automatic Wi-Fi setup until saved or explicitly unchecked.

Uncheck the Wi-Fi option to skip it on an installation. **Forget saved setup**
removes only the computer's saved installation credentials. It does not remove
Wi-Fi settings or pairings from boards already programmed. Normal **Update
player** operations keep a board's existing Wi-Fi settings and do not apply
this fresh-install setup.

## Storage and pairing

The credentials are stored as plaintext in the ignored local file
`build/private/studio/install-wifi.json`, restricted to your account (file mode
0600, parent directory 0700). They are not stored in browser local storage,
included in firmware ZIPs/packages, added to the Git repository, or returned by
the settings/status API. Public settings contain only the SSID and whether it
is an open network. Keep the private file when cleaning build caches if you
want to retain the saved setup.

Every board gets its own random 256-bit pairing key; the shared Wi-Fi password
does not become a shared player-control key. Pairings are stored in the existing
private `build/private/studio/pairings.json`. A board's USB/Wi-Fi identity is
checked before credentials are sent. Programming never switches the computer's
Wi-Fi network; it must subsequently be able to reach the boards' network for
Wi-Fi uploads or [network-node volume control](network-nodes.md).

Flash backups remain optional and off by default. The existing image, physical
board, partition, write-readback and startup checks remain required.

## If Wi-Fi does not connect

Firmware installation and Wi-Fi setup have separate outcomes. If credentials,
pairing or the connection cannot be confirmed, Studio reports **Player installed;
Wi-Fi setup needs attention** and keeps the verified firmware installation as
successful. It does not automatically repeat the credential command or reflash.
Keep USB connected, choose **Load & play**, and use its existing **Wi-Fi setup**
section to finish. It shows the board's retry error, last USB check and IP address;
use **Refresh USB status** even when this computer is on a different network.
Reflashing is not necessary. Offline local pairing removal is available under
**Saved Wi-Fi pairings**; see [USB status and unpairing](player-wifi.md).

Studio waits up to 20 seconds for association/DHCP after saving the board's
settings. A board that takes longer can still join afterwards. Saved pairings
without an address are refreshed when USB status or authenticated discovery
subsequently sees the board connected.

## Local API

The endpoints use Studio's usual localhost/Origin/CSRF checks. No endpoint
returns a password.

- `GET /api/install-wifi`: saved metadata only.
- `POST /api/install-wifi/save`: `ssid`, `password`, `keep_password` (boolean).
  Keeping a password requires the same saved SSID and an empty supplied password.
  An explicit empty password with `keep_password:false` selects an open network.
- `POST /api/install-wifi/forget` with `{}`: remove the local saved setup.
- Include `"wifi_setup":true` with the existing **First install** firmware-upload
  or source-install request to use the saved setup. Omission defaults to false.
  An update-mode request cannot use this flag to replace existing board settings.

Simulated-device tests cover flash-before-credentials ordering, distinct pairing
keys across boards, failed flash, lost Wi-Fi setup, DHCP timeout, identity mismatch,
private file permissions and secret-free jobs/responses. The first physical
AMOLED installation passed image/readback/boot checks and subsequently confirmed
saved Wi-Fi settings and a local pairing over USB. Network joining remains
unconfirmed: the visible target network produced retry errors rather than an IP
address. Complete physical enrollment qualification therefore remains pending.
The later [AMOLED RAM fix](amoled-memory.md) joined using those stored settings;
a single fresh-install/automatic-enrollment run with the final firmware has not
yet been repeated.
