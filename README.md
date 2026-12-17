# sofa-control

Control a Sofabaton X2 hub from scripts, AI agents and (later) an iOS app,
without the official app.

```
 agents / scripts ──► sofa CLI ─┐
 iOS app (later) ───────────────┼─► daemon (HTTP :8490) ──► sofabaton-x engine ──► hub (UDP 8102 / TCP 8200)
 official app ─► mDNS proxy ────┘          └─ frame tap, captures, raw frames
```

- **Daemon** (`sofa daemon run`, auto-started by any command): owns the
  one-client hub session, resolves names, runs key sequences, records
  protocol frames, and exposes an HTTP API (`docs/api.md`).
- **CLI** `sofa`: press keys, run sequences, start/stop activities, edit
  configuration, and explore the protocol.
- **Agent skill** [`SKILL.md`](src/sofa_control/skills/sofabaton/SKILL.md)
  (open Agent Skills format): teaches agents (Claude Code, Codex, Gemini CLI, ...)
  to use the CLI safely.
- Built on [`sofabaton-x`](https://pypi.org/project/sofabaton-x/) (MIT) for
  the reverse-engineered protocol. Anything it lacks we add through the raw
  frame layer (`docs/research.md`).

## Install

```bash
uv tool install git+https://github.com/erdincyilmazel/sofa-control
sofa setup                   # discover the hub, write ~/.config/sofa-control/config.json
sofa skill install           # Claude Code; --agent codex|gemini|cursor|copilot|agents|all
```

Close the official Sofabaton app before `setup` and the first connection.

**Several computers:** run the daemon on one machine (`sofa setup --lan`)
and point the others at it (`sofa setup --remote http://host:8490 --token ...`).
The hub takes one connection at a time. Skill setup for Claude Code, Codex,
Gemini CLI, Cursor, Copilot and agents without skill support:
[docs/install.md](docs/install.md).

Development: `git clone`, then `uv sync`, `uv run pytest -q`, and
`uv tool install -e .` to put your checkout's `sofa` on PATH.

## Quick tour

```bash
sofa status
sofa ls
sofa show "watch apple tv"
sofa start "watch apple tv" --wait
sofa press apple down -n 2
sofa run 'apple: home, right x2, select; wait 2s; menu'
sofa run -f flows/apple-tv-smoke.sofa --dry-run
sofa stop --wait
sofa events                  # live activity changes, presses
```

Protocol lab:

```bash
sofa raw --opcode 0x0058             # version
sofa raw --family 0x2E 00            # X2 remote list
sofa capture start remote-settings   # then use the official app through the proxy
sofa capture stop && sofa decode ~/.local/state/sofa-control/captures/<file>.jsonl
```

Configuration (always dry-run first):

```bash
sofa backup
sofa refresh "watch zidoo"
sofa edit rename_activity --args '{"activity_id":104,"name":"PC Gaming"}' -o desired.json
sofa apply desired.json
```

`sofa daemon stop` releases the hub so the official app can connect to it
directly again. While the daemon runs, the official app can also connect
*through* it, but the daemon then can only watch, not send.

## Files

| Path | What |
| --- | --- |
| `~/.config/sofa-control/config.json` | hub IP, ports, API bind/token, default key gap |
| `~/.local/state/sofa-control/` | `daemon.log`, `cache.json`, `identity.json`, `captures/`, `backups/`, `applies/` |

## Docs

`docs/install.md` (multi-computer and skill setup), `docs/api.md` (HTTP API), `docs/sequences.md` (script language),
`docs/configuration.md` (config documents), `docs/protocol.md` (wire
notes, Swift-port starting point), `docs/research.md` (protocol research log).

## iOS app (later)

Two routes, both prepared for here:

1. **Client of the daemon**: bind the API to the LAN with a token and call
   `docs/api.md` from Swift. Fastest; needs the Mac running.
2. **Native protocol in Swift**: port `docs/protocol.md` (UDP CALL_ME + TCP
   connect-back + frames). No server, but the phone is then the hub's single client.

## Credits and disclaimer

The hub protocol was reverse-engineered by the community, above all
[m3tac0de/home-assistant-sofabaton-x1s](https://github.com/m3tac0de/home-assistant-sofabaton-x1s)
and its [`sofabaton-x`](https://pypi.org/project/sofabaton-x/) library (MIT), which this
project builds on. Not affiliated with or endorsed by Sofabaton. Firmware
updates may break things; configuration writes have no rollback, so take a
`sofa backup` first.

MIT licensed; see [LICENSE](LICENSE).
