# Daemon HTTP API

The daemon (`sofa daemon run`) listens on `127.0.0.1:8490` by default. It
is the single owner of the hub connection; the CLI, agents and a future iOS
app are all clients of this API.

To reach it from other devices (e.g. an iPhone), set in
`~/.config/sofa-control/config.json`: `"api_host": "0.0.0.0"` and an
`"api_token"`. The daemon refuses non-loopback binds without a token. Send
`Authorization: Bearer <token>`.

All bodies are JSON. Errors are `{"error": "...", ...}` with a status code:
400 bad input, 403 refused (unsafe raw opcode), 404 name not found (with
`candidates`), 409 hub busy (official app connected) or conflict, 422 plan
refused, 503 hub not connected, 504 timeout.

## Status and catalog

| Method | Path | Notes |
| --- | --- | --- |
| GET | `/v1/health` | no auth |
| GET | `/v1/status` | mode (`control`/`observe`/`disconnected`), firmware, running activity, daemon info |
| GET | `/v1/hub?refresh=1` | model, name, MAC, firmware |
| GET | `/v1/activities?refresh=1` | `[{activity_id, name, active, icon, color_id, ...}]` |
| GET | `/v1/devices?refresh=1` | `[{device_id, name, brand, device_class, power_state, ...}]` |
| GET | `/v1/current` | `{activity: {activity_id, name} | null}` |
| GET | `/v1/targets/{name-or-id}` | resolved target + `buttons`/`macros`/`favorites` (activity) or `commands` (device) |

## Control

| Method | Path | Body |
| --- | --- | --- |
| POST | `/v1/press` | `{target, key, repeat?, gap_ms?}` |
| POST | `/v1/activity/start` | `{target, wait?, timeout?}` |
| POST | `/v1/activity/stop` | `{target?, wait?, timeout?}` |
| POST | `/v1/sequence` | `{script}` or `{steps}`, `gap_ms?`, `dry_run?` (see sequences.md) |
| POST | `/v1/find-remote` | |
| POST | `/v1/ir/play` | `{descriptor}` / `{pronto}` / `{hex}` - emit IR once, nothing saved |
| POST | `/v1/ir/learn` | `{timeout?}` - capture a code from a physical remote |
| POST | `/v1/shutdown` | `{release_hub?: true}` |

## Events

`GET /v1/events` is a Server-Sent Events stream. `?since=<seq>` replays
buffered events; `?frames=1` also streams every protocol frame. Kinds:
`activity_changed`, `hub_state`, `app_state`, `status_changed`,
`catalog_ready`, `snapshot_changed`, `press`, `frame`, `apply_progress`,
`backup_progress`, `ota`.

## Protocol lab

| Method | Path | Notes |
| --- | --- | --- |
| GET | `/v1/frames?since&limit&dir&opcode&family` | ring buffer of the last 20k frames; `dir` = `hub`, `app`, `local` |
| POST | `/v1/raw` | `{opcode | family, payload: hex, wait_ms?, quiet_ms?, unsafe?}` → sent frame + hub replies |
| POST | `/v1/capture/start` | `{name}` - record frames to `~/.local/state/sofa-control/captures/*.jsonl` |
| POST | `/v1/capture/stop` | |

## Configuration

| Method | Path | Body |
| --- | --- | --- |
| GET | `/v1/snapshot` | cached configuration document (no hub traffic) |
| POST | `/v1/refresh` | `{target?}` - re-read one entity, or everything (minutes) |
| POST | `/v1/edit` | `{op, args, base?}` → `{desired, snapshot_id, plan}` |
| POST | `/v1/plan` | `{desired}` → plan items (dry run) |
| POST | `/v1/apply` | `{desired, snapshot_id}` - writes; refused if the hub changed since the plan |
| POST | `/v1/backup` | `{include_blobs?}` - full backup to `~/.local/state/sofa-control/backups/` |
