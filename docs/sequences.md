# Key sequences

`sofa run` (and `POST /v1/sequence`) runs a small script. The whole script
is parsed and every target/key is resolved **before** the first press, so a
typo fails without leaving the TV half-way through a flow.

```text
# comments start with #
start "watch apple tv" --wait     # start an activity, wait until the hub reports it
wait 3s
gap 400ms                         # pause between presses from here on (default 350ms)
apple: home                       # switch target to the "Apple" device and press Home
down, right x2, select            # bare keys go to the current target
wait 1.5
"watch zidoo": VOL_UP*3           # activity target: physical button names
stop --wait                       # stop the running activity
```

| Step | Meaning |
| --- | --- |
| `target: key` | switch the current target, then press `key` |
| `key` | press on the current target |
| `key x3`, `key*3` | repeat (1-100) |
| `wait 500ms`, `wait 2s`, `wait 1.5` | sleep (bare numbers are seconds) |
| `gap 250ms` | set the pause inserted after every press |
| `start <activity> [--wait]` | start an activity |
| `stop [<activity>] [--wait]` | stop the given or the running activity |

Steps are separated by newlines, `,` or `;`. Quote names that contain
`:`, `,` or `;`, for example `"Hue Bridge(10.0.0.20)": on`.
`macro:<label>` on an activity runs one of its macros.

Keys are resolved as described in the skill (`src/sofa_control/skills/sofabaton/SKILL.md`):
device command labels or aliases (`up`, `select`, `back`, `play pause`,
`vol up`, ...), or activity button names (`OK`, `VOL_UP`, `RED`, ...).

JSON form (for apps): `{"steps": [{"op": "press", "target": "apple", "key": "down", "repeat": 2}, {"op": "wait", "ms": 500}]}`.
