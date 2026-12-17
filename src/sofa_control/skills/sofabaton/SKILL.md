---
name: sofabaton
description: Control a home theater through a Sofabaton X1/X1S/X2 hub with the `sofa` CLI. Send remote-control key presses to TVs, streaming boxes (Apple TV, Android players), projectors and amps; run timed key sequences to test TV apps; start and stop activities; read and edit hub configuration (activities, button mappings, macros, favorites, devices); and explore the hub's undocumented protocol. Use when the user asks to press remote buttons, drive or test an app on a TV device, change what their Sofabaton remote does, or work on the Sofabaton protocol.
---

# Sofabaton hub control

The `sofa` CLI talks to a daemon that holds the hub connection. On the machine
that runs the daemon, any command starts it on demand. On other machines `sofa` is
set up as a client of that daemon. Project and docs:
https://github.com/erdincyilmazel/sofa-control

## First: check the hub is reachable and controllable

```bash
sofa status
```

- `mode=control`: ready.
- "official Sofabaton app is connected": the user's phone app owns the hub. Ask them
  to close the app fully. Do not try to work around it.
- "cannot reach the sofa daemon": this machine is a client and the daemon host is
  down or unreachable. Tell the user. Do not start a second daemon here: the hub
  serves one connection at a time.
- `sofa daemon logs` (daemon host only) shows daemon output.

## Find names before pressing

```bash
sofa ls                     # activities (ids 101+) and devices (ids 1-99)
sofa show "<activity name>" # its button map, macros, favorites
sofa show <device name>     # the device's full command list
```

Targets resolve by name, case-insensitively, by prefix or substring. An exact
device name wins over an activity containing it. Use `activity:<name>` or
`device:<name>` to force one, or pass the numeric id.

Keys:
- **Device target**: any command label from `sofa show <device>`, or an alias:
  `up down left right ok/select back home menu play pause "play pause" power
  "vol up" "vol down" mute "ch up" "ch down" ffwd rew`. Aliases map to each
  vendor's label, for example `up` → "Arrowup" or "Navigate up".
- **Activity target**: physical button names (`UP OK BACK HOME MENU VOL_UP PAUSE
  FWD REW RED`…, aliases like `select`, `volume up`), `macro:<label>`, or a raw
  code. A button only works if the activity binds it; the error lists what is bound.

## Pressing keys

```bash
sofa press <device> down              # one press
sofa press <device> "Navigate down" -n 3 --gap 400
sofa start "<activity>" --wait        # powers the activity's devices on; waits for it
sofa stop --wait                      # turn off the running activity
sofa current
```

For more than a couple of keys, use a sequence. It is resolved completely before
anything is sent, so a typo fails without half-running:

```bash
sofa run --dry-run '<device>: home, down x2, right, select; wait 2s; back'
sofa run '<device>: home, down x2, right, select; wait 2s; back'
sofa run -f flows/smoke-test.sofa
```

Grammar: `target: key` switches the target, then presses. A bare `key` presses on
the current target. `key x3` or `key*3` repeats. `wait 500ms|2s`. `gap 250ms` sets
the pause between presses (default 350ms). `start "<activity>" --wait`, `stop`.
Separate steps with `,`, `;` or newlines, and quote names containing `:`, `,` or
`;`. `#` starts a comment.

## Testing apps on TV devices

- Address the **device** directly for navigation. It must be on, so start its
  activity first if everything is off.
- Bluetooth-controlled devices (such as an Apple TV) wake on any key. IR devices
  ignore most keys while off.
- The hub gives no feedback about what is on screen. Verify through the app: its
  logs (Xcode console or `xcrun devicectl` for tvOS, `adb logcat` for Android TV
  boxes), its debug endpoints, or by asking the user.
- Leave time for UI animations: about `gap 400ms` for focus moves and `wait 1-3s`
  after launching or opening a screen.
- Keep reusable flows as `.sofa` files in the app's repository.

## Safety rules

- Presses switch on real equipment in the user's home. If the user hasn't asked
  for a test run right now, or may be away, ask before starting activities or
  powering devices.
- **Configuration writes change the user's remote. Always:** plan first, show the
  user the plan, get an explicit yes, then apply. Before the first write in a
  session, suggest `sofa backup` (takes minutes; saves every IR code).
- `sofa raw` refuses opcodes not known to be read-only. Never pass `--unsafe`
  without the user's explicit approval of that specific opcode and payload.
- Never erase or restore the hub, or trigger firmware updates.

## Editing hub configuration

```bash
sofa refresh "<activity>"           # read the entity in full first (a few seconds)
sofa edit bind_button --args '{"activity_id":102,"button":182,"device_id":2,"command_id":43}' -o desired.json
#   prints the plan; desired.json is the whole new configuration document
sofa apply desired.json             # re-plans, shows it, asks y/N (--yes only after the user said yes)
```

Edit ops: `rename_activity rename_device rename_command bind_button clear_button
add_favorite remove_favorite reorder_favorites set_idle_behavior
set_activity_appearance set_device_appearance set_command_payload add_command`.
For larger changes (new activities or devices, macros, membership, power sequences),
run `sofa snapshot -o base.json`, edit a copy, then `sofa plan new.json` and
`sofa apply new.json`. New entities use negative placeholder ids. Format and
button codes: `docs/configuration.md` in the project.

## Protocol research (beyond the library)

1. `sofa capture start <topic>`, then have the user do the action in the official
   app. The app connects *through* the daemon, which records both directions.
2. `sofa capture stop`, then `sofa decode <file>`. Unknown opcodes show as `OP_xxxx`.
3. Probe read-only hypotheses with `sofa raw --family 0xNN <payload hex>`.
4. Record findings in the project's `docs/research.md`.

`sofa frames --dir hub --limit 50` shows recent traffic. `sofa events --frames` streams it.
