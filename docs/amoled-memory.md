# AMOLED internal RAM headroom

The AMOLED player now allocates LVGL's fixed 64 KiB object/style pool in PSRAM.
It retains LVGL's TLSF allocator, pool size and UI; the SPI DMA draw buffer,
audio/control task stacks and other internal-only allocations stay internal.
The hook reuses its allocation across LVGL reinitialization and fails explicitly
if PSRAM allocation fails, rather than consuming the internal reserve.

This is automatic for both current AMOLED players, 44.1 kHz and 16 kHz. The build
configures the pinned LVGL component from project CMake; vendor sources and
existing cached sdkconfig files need no edits. XIAO has no LVGL pool to relocate.

On 15 December 2026, the connected AMOLED reported approximately 451–479 internal
bytes free while Wi-Fi repeatedly failed. After an application-only update:

| Check | Result |
| --- | --- |
| Firmware rate / block | 44,100 Hz / 256 |
| Static 64 KiB LVGL BSS pool | Absent from both new AMOLED memory maps |
| Free internal RAM, empty player joined | 59,107–59,143 bytes over 16 samples |
| Largest free internal block | 51,200 bytes |
| Saved Wi-Fi | Joined without resending credentials; DHCP address confirmed over USB |
| Parameter web service | Page, schema and values returned HTTP 200 |
| With corrected SawChords running | Approximately 57,700–58,700 internal bytes free |
| Web / OSC input | Both delivered the existing frequency value; zero dropped/rejected updates |
| Authenticated Wi-Fi player status | Correct board/firmware and advancing playback |
| Display / touch | Confirmed working by the user |

The flash receipt verifies application readback, running firmware identity and
audio progress. It used Update mode with backups off and retained NVS, pairing
and stored patch regions. Studio was returned to USB after the Wi-Fi test.

The initial joined observation lasted about 30 seconds; this is not an exhaustive
soak or a qualification of every router. The user subsequently selected another
network, which reported reason 201 (target access point not found), while internal
RAM remained healthy. A diagnostic update confirmed that the second SSID and a
password were saved, and joined that second network after restarting. A subsequent
retry/configuration race correction is built and tested with driver stubs;
switching networks on that final image has not been hardware-qualified because
the user replaced the connected board and asked to leave it alone. The user
subsequently reported all working, without an additional controlled switch test.
The 16 kHz image builds with the same change but was not flashed in this trial.

See the [sanitized evidence](../evidence/amoled-psram-pool.json),
[Wi-Fi guide](player-wifi.md) and [lores~ correction](lores-cache.md).
