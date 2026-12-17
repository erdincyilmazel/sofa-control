# sofa-control

Python 3.13 project managed with uv. Controls the user's Sofabaton X2 hub
through a daemon + `sofa` CLI. See README.md.

## Commands

- `uv run pytest -q`: unit tests (resolver, sequence parser, frames). No hub needed.
- `uv run sofa ...` or `sofa ...` (installed with `uv tool install -e .`).
- After changing code in `src/`, restart the daemon: `sofa daemon stop --keep-hub && sofa status`.

## Layout

- `src/sofa_control/hub.py`: HubService (wraps `sofabaton.AsyncXProxy`; frame tap, raw sends, sequences, config edits)
- `api.py`: aiohttp routes · `cli.py`: argparse CLI · `client.py`: HTTP client + daemon auto-start
- `resolve.py`: name → id resolution · `sequence.py`: script language · `protocol.py`: frame helpers
- `src/sofa_control/skills/sofabaton/`: agent skill (installed into agent skill folders by `sofa skill install`)
- `docs/`: api, sequences, configuration, protocol notes, research log

## Rules

- The hub is real equipment in the user's home. Ask before starting activities or
  pressing keys unless the user asked for that test now.
- Never apply configuration writes, `raw --unsafe`, restore or erase without the
  user's explicit approval of the specific change. Plan/dry-run first.
- Reach into `sofabaton` internals (`proxy.sync`, `transport`) only in `hub.py`,
  and note it. They are not semver-stable.
- Record protocol discoveries in `docs/research.md` (what, how sure, how verified).
