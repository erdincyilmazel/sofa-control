# Configuration documents

`sofa snapshot -o base.json` writes the hub's structure as one JSON
document (the `sofabaton-x` "hub bundle"). Edit a copy and hand it to
`sofa plan` / `sofa apply`. The library diffs the two and writes only what
changed, gated on hub acknowledgements; there is no rollback.

```text
{
  "kind": "hub_bundle", "schema_version": 5, "payload_profile": "structural",
  "hub": {"name": "X2 HUB", "version": "X2", ...},
  "devices": [ <device_backup>, ... ],        # array order = display order
  "activities": [ <activity_backup>, ... ],
  "snapshot_id": "...", "engine_generation": N   # header; ignored on plan/apply
}
```

**device_backup**: `device` (id, name, brand, device_class, icon,
color_id, power/input settings...), `commands` (`[{command_id, label, ...}]`),
`button_bindings`, `macros`, `input_record`, `editable`.

**activity_backup**: `device` (the activity record: `device_id` is the
activity id 101+, `name`, `icon`, `color_id`, ...), `button_bindings`
(`[{button_id, button_name, device_id, command_id, long_press_device_id,
long_press_command_id}]`), `favorite_slots`, `macros` (`[{button_id, name,
steps: [{device_id, command_id, button_code, duration, delay}]}]`; the
`POWER_ON` (198) / `POWER_OFF` (199) macros are the activity's power
sequences), `referenced_source_device_ids` (member devices), `editable`.

Rules (enforced by the planner):

- An entity must be `editable` (read in full) before it can change:
  `sofa refresh <name>` first.
- New devices/activities use a **negative placeholder id** (e.g. `-1`), and
  every reference to them uses the same negative id.
- Removing a device means removing it from every activity in the same document.
- Command payload blobs are not in the snapshot; a full `sofa backup` has them.

Button codes: `UP 174 LEFT 175 OK 176 RIGHT 177 DOWN 178 BACK 179 HOME 180
MENU 181 VOL_UP 182 CH_UP 183 MUTE 184 VOL_DOWN 185 CH_DOWN 186 REW 187
PAUSE 188 FWD 189 RED 190 GREEN 191 YELLOW 192 BLUE 193 POWER_ON 198
POWER_OFF 199`; X2 extras `C 151 B 152 A 153 EXIT 154 DVR 155 PLAY 156
GUIDE 157`, number pad `NUM_1..9 169..161 NUM_0 159 NUM_DASH 160 NUM_ENTER 158`.

Upstream reference for the format and write flows:
https://github.com/m3tac0de/home-assistant-sofabaton-x1s/tree/main/docs/protocol
