# Protocol research log

Goal: support hub features beyond what `sofabaton-x` implements. Each entry
says what we believe, how sure we are, and how it was checked.

## Method

1. `sofa capture start <topic>`, then do the action in the official app
   (connected through the daemon), then `sofa capture stop`.
2. `sofa decode <capture>` lists opcode families per direction; `OP_xxxx`
   are unknown to the library.
3. Re-issue read-only requests with `sofa raw` to vary one byte at a time.
4. Only probe writes with an explicit OK, after `sofa backup`.

Captures land in `~/.local/state/sofa-control/captures/`. Copy the useful
ones into `research/captures/` with a note (they can contain IR codes and
network details, so review before committing).

## Candidate areas (unverified)

- **X2 remote settings**: backlight, screen timeout, button sounds, the
  remote's own firmware. The remote-list row (`0x332F`) contains
  `20250610` (a build date?) and `Remote 1`. Capture: change a remote setting in the app.
- **Long press / hold**: whether the hub supports key-down/key-up (held
  volume, scrubbing) or only discrete presses. Capture: hold a button on
  the app's virtual remote.
- **Adding devices from Sofabaton's code database**: the app fetches IR
  codes from the cloud and writes them to the hub. Capturing the hub side
  would let us provision devices without the app.
- **Bluetooth pairing** (how the Apple device was set up): pairing flow and
  BT HID options.
- **Hub settings**: name (library has it), time/timezone, LED, Wi-Fi and
  MQTT (library has `set_hub_mqtt_broker`), Matter (library reads it only).
- **Activity state push** without polling: which frames the hub sends
  unprompted when an activity changes from the physical remote.

## Findings

- 2026-12-16: connection, banner, catalog, version, remote list and idle
  behaviour confirmed on X2 fw 9 (see protocol.md).
