# Installing on more than one computer

The hub accepts **one** connection at a time, so exactly one machine runs
the daemon (the *host*). Every other computer is a *client* that sends
its commands to the host's daemon over your LAN. Don't run a second daemon
against the same hub: the two would keep taking the connection from each other.

```
 laptop (client) ──┐
 desktop (client) ─┼──► host: sofa daemon (HTTP :8490, token) ──► hub
 agents on host ───┘
```

You need [uv](https://docs.astral.sh/uv/getting-started/installation/) on every machine:

```bash
curl -LsSf https://astral.sh/uv/install.sh | sh
```

## 1. The host (an always-on Mac, mini PC or NAS on the hub's network)

```bash
uv tool install git+https://github.com/erdincyilmazel/sofa-control
sofa setup --lan          # finds the hub, makes an API token, prints the client command
sofa daemon start
sofa status               # mode=control
```

`--lan` makes the daemon listen on all interfaces and requires the token on
every request. The token is stored in `~/.config/sofa-control/config.json`.
Treat it like a password: anyone with it on your network can operate your
equipment. Without `--lan` the API is reachable only from the host itself.

The host's firewall must allow inbound TCP **8490** (API, from your
computers) and **8200** (the hub connecting back). On macOS, allow
Python when it asks to accept incoming connections.

To keep the daemon running after a reboot on macOS, add a LaunchAgent that
runs `sofa daemon run` (path from `which sofa`), or start it at login with
`sofa daemon start`.

## 2. Each client computer

```bash
uv tool install git+https://github.com/erdincyilmazel/sofa-control
sofa setup --remote http://<host-name-or-ip>:8490 --token <token from the host>
sofa status
```

Clients don't need to be on the hub's network segment, only able to reach
the host on port 8490. For use away from home, put the host on a VPN such
as Tailscale or WireGuard and use its VPN address. Don't expose port 8490 to
the internet: the token is sent over plain HTTP.

The same settings work as environment variables, which is handy in CI or
containers: `SOFA_API_URL=http://host:8490 SOFA_API_TOKEN=... sofa status`.

## 3. The agent skill

The skill (`SKILL.md`, the open [Agent Skills](https://agentskills.io) format)
ships inside the package. Install it for the agent tools on each machine:

```bash
sofa skill install                    # Claude Code   -> ~/.claude/skills/sofabaton
sofa skill install --agent codex      # OpenAI Codex  -> ~/.codex/skills/sofabaton
sofa skill install --agent gemini     # Gemini CLI    -> ~/.gemini/skills/sofabaton
sofa skill install --agent cursor     # Cursor        -> ~/.cursor/skills/sofabaton
sofa skill install --agent copilot    # GitHub Copilot -> ~/.copilot/skills/sofabaton
sofa skill install --agent agents     # shared folder  -> ~/.agents/skills/sofabaton
sofa skill install --agent all        # every tool above whose config folder exists
sofa skill install --dir <folder>     # any other skills folder, e.g. a project's .claude/skills
```

These folders are each tool's personal skills location as documented at the
time of writing. Tools change them, so if an agent doesn't pick the skill up,
check that tool's docs for its skills folder and use `--dir`.

By default the skill is symlinked, so `uv tool upgrade sofa-control` updates
it everywhere. Use `--copy` where a tool doesn't follow symlinks, or to commit
the skill into a repository (for example `--dir .claude/skills --copy` in an
app repo, so cloud agents get it too).

**Agents without skill support** (or a plain chat model): put the
instructions into whatever the tool reads for project or system
instructions, such as `AGENTS.md`, `.cursorrules` or a custom prompt:

```bash
sofa skill print >> AGENTS.md
```

Any agent that can run shell commands can then use `sofa`. Tools that can only
make HTTP requests can call the daemon directly: see `docs/api.md`.

## Updating

```bash
uv tool upgrade sofa-control
sofa daemon stop --keep-hub && sofa daemon start   # host only
```
