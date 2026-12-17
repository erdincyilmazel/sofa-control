"""`sofa` command line. Run `sofa --help` or `sofa <command> --help`."""

from __future__ import annotations

import argparse
import asyncio
import collections
import json
import os
import sys
import time
from pathlib import Path
from typing import Any

from . import config as cfgmod
from .client import ApiError, Client

JSON = False


def out(data: Any, human=None) -> None:
    if JSON or human is None:
        print(json.dumps(data, indent=1, ensure_ascii=False))
    else:
        human(data)


def die(msg: str, code: int = 1) -> None:
    print(f"error: {msg}", file=sys.stderr)
    raise SystemExit(code)


def client(start: bool = True) -> Client:
    c = Client()
    if start:
        c.ensure_daemon()
    return c


def read_json_arg(text: str) -> Any:
    if text == "-":
        return json.load(sys.stdin)
    p = Path(text)
    if p.exists():
        return json.loads(p.read_text())
    return json.loads(text)


# ----------------------------------------------------------------- setup / daemon

def cmd_setup(a):
    cfg = cfgmod.load()
    if a.remote:
        # Client machine: talk to the daemon on another computer.
        cfg.remote_url = a.remote.rstrip("/")
        if a.token:
            cfg.api_token = a.token
        path = cfgmod.save(cfg)
        print(f"saved {path}: client of {cfg.remote_url}")
        c = Client(cfg)
        if c.alive():
            print("daemon reachable; try `sofa status`")
        else:
            print("warning: daemon not reachable yet (is it running with --lan on the host?)")
        return

    from sofabaton import HubConfig, async_discover_hubs

    cfg.remote_url = None
    if a.lan:
        import secrets

        cfg.api_host = "0.0.0.0"
        cfg.api_token = cfg.api_token or secrets.token_urlsafe(24)
    if not a.ip or a.discover:
        print("Scanning for hubs (close the official app first)...")
        hubs = asyncio.run(async_discover_hubs(timeout=a.timeout))
    else:
        hubs = []
    chosen = None
    for h in hubs:
        print(f"  found {h.name} at {h.host}:{h.port} (hub {h.hub_version})")
        if a.ip is None or h.host == a.ip:
            chosen = chosen or h
    ip = a.ip or (chosen.host if chosen else None)
    if not ip:
        die("no hub found; pass --ip <address>")
    cfg.hub_ip = ip
    path = cfgmod.save(cfg)
    if chosen:
        ident = HubConfig.from_discovered(chosen).to_dict()
        cfgmod.state_path("identity.json").write_text(json.dumps(ident, indent=1))
    print(f"saved {path} (hub_ip={ip})")
    if a.lan:
        import socket

        print("\nDaemon will listen on the LAN. On other computers run:")
        print(f"  sofa setup --remote http://{socket.gethostname()}:{cfg.api_port} --token {cfg.api_token}")
        print("Restart the daemon to apply: sofa daemon stop --keep-hub && sofa daemon start")


def cmd_daemon(a):
    c = Client()
    if a.action == "run":
        from .api import serve

        serve(cfgmod.load())
    elif a.action == "start":
        c.ensure_daemon()
        print(f"daemon running at {c.base}")
    elif a.action == "stop":
        if not c.alive():
            print("daemon not running")
            return
        c.post("/v1/shutdown", {"release_hub": not a.keep_hub})
        print("daemon stopping" + ("" if a.keep_hub else "; hub released for the official app"))
    elif a.action == "status":
        print(f"daemon {'running' if c.alive() else 'not running'} at {c.base}")
    elif a.action == "logs":
        os.execvp("tail", ["tail", "-n", "100", *(["-f"] if a.follow else []), str(cfgmod.state_path("daemon.log"))])


# ----------------------------------------------------------------- status / catalog

def cmd_status(a):
    def human(s):
        cur = s.get("current_activity")
        print(f"hub {s.get('hub_version')} fw {s.get('firmware_version')}  mode={s.get('mode')}  "
              f"app_connected={s.get('app_connected')}")
        print(f"running activity: {cur['name'] + ' (' + str(cur['activity_id']) + ')' if cur else 'none (off)'}")
        d = s.get("daemon", {})
        print(f"daemon uptime {d.get('uptime_s')}s, frames seen {d.get('frames_seen')}"
              + (f", recording {d['capture_file']}" if d.get("capture_file") else ""))
    out(client().get("/v1/status"), human)


def cmd_ls(a):
    c = client()
    q = "?refresh=1" if a.refresh else ""
    data = {}
    if a.what in ("all", "activities"):
        data["activities"] = c.get("/v1/activities" + q)
    if a.what in ("all", "devices"):
        data["devices"] = c.get("/v1/devices" + q)

    def human(d):
        for act in d.get("activities", []):
            mark = "*" if act.get("active") else " "
            print(f"{mark} activity {act['activity_id']:>3}  {act['name']}")
        for dev in d.get("devices", []):
            power = {0: "off", 1: "on"}.get(dev.get("power_state"), "?")
            print(f"  device   {dev['device_id']:>3}  {dev['name']}  [{dev['device_class']}, {power}]")
    out(data, human)


def cmd_show(a):
    data = client().get("/v1/targets/" + _quote(a.target))

    def human(d):
        t = d["target"]
        print(f"{t['kind']} {t['id']}: {t['name']}")
        if "buttons" in d:
            print("buttons:")
            for b in d["buttons"]:
                lp = f"  (long: dev {b['long_press_device_id']} cmd {b['long_press_command_id']})" if b.get("long_press_device_id") else ""
                print(f"  {b['name']:<10} -> device {b['device_id']} command {b['command_id']}{lp}")
            for m in d.get("macros", []):
                print(f"  macro:{m['label']}  (id {m['command_id']})")
            for f in d.get("favorites", []):
                print(f"  favorite: {f['label']}  (device {f['device_id']} command {f['command_id']})")
        else:
            print("commands:")
            for cmd in d["commands"]:
                print(f"  {cmd['command_id']:>3}  {cmd['label']}")
    out(data, human)


def _quote(s: str) -> str:
    import urllib.parse

    return urllib.parse.quote(s, safe="")


# ----------------------------------------------------------------- control

def cmd_press(a):
    r = client().post("/v1/press", {"target": a.target, "key": " ".join(a.key), "repeat": a.repeat, "gap_ms": a.gap})
    out(r, lambda d: print(f"pressed {d['key']['label']} x{d['repeat']} on {d['target']['name']}"))


def cmd_start(a):
    r = client().post("/v1/activity/start", {"target": a.activity, "wait": a.wait, "timeout": a.timeout})
    out(r, lambda d: print(f"started {d['activity']['name']}" + ("" if d["reached"] is None else f" (confirmed={d['reached']})")))


def cmd_stop(a):
    r = client().post("/v1/activity/stop", {"target": a.activity, "wait": a.wait, "timeout": a.timeout})
    out(r, lambda d: print(f"stopped {d['activity']['name']}" if d.get("activity") else d.get("note")))


def cmd_run(a):
    script = Path(a.file).read_text() if a.file else " ".join(a.script)
    if not script.strip():
        die("give a script or -f FILE")
    r = client().post("/v1/sequence", {"script": script, "dry_run": a.dry_run, "gap_ms": a.gap}, timeout=600)

    def human(d):
        for s in d["steps"]:
            st, t, k = s["step"], s["target"], s["key"]
            if st["op"] == "press":
                print(f"  press {k['label']}{' x' + str(st.get('repeat')) if st.get('repeat') else ''} on {t['name']}")
            elif st["op"] in ("wait", "gap"):
                print(f"  {st['op']} {st['ms']}ms")
            else:
                print(f"  {st['op']} {t['name'] if t else ''}")
        print("dry run: nothing sent" if d.get("dry_run") else f"done: {d['completed']} steps in {d['elapsed_ms']}ms")
    out(r, human)


def cmd_current(a):
    out(client().get("/v1/current"), lambda d: print(d["activity"]["name"] if d["activity"] else "off"))


def cmd_find_remote(a):
    out(client().post("/v1/find-remote"))


def cmd_events(a):
    import urllib.request

    c = client()
    q = []
    if a.frames:
        q.append("frames=1")
    if a.since is not None:
        q.append(f"since={a.since}")
    req = urllib.request.Request(c.base + "/v1/events" + ("?" + "&".join(q) if q else ""))
    if c.cfg.api_token:
        req.add_header("Authorization", f"Bearer {c.cfg.api_token}")
    end = time.time() + a.duration if a.duration else None
    with urllib.request.urlopen(req, timeout=a.duration or None) as resp:
        for raw in resp:
            line = raw.decode().strip()
            if line.startswith("data: "):
                ev = json.loads(line[6:])
                if JSON:
                    print(json.dumps(ev), flush=True)
                else:
                    f = ev.get("frame")
                    if f:
                        print(f"#{f['seq']} {f['dir']:<5} {f['opcode']} {f['name']:<24} {f['payload'][:96]}", flush=True)
                    else:
                        rest = {k: v for k, v in ev.items() if k not in ("seq", "ts", "kind")}
                        print(f"{time.strftime('%H:%M:%S', time.localtime(ev['ts']))} {ev['kind']} {json.dumps(rest)}", flush=True)
            if end and time.time() > end:
                break


# ----------------------------------------------------------------- protocol lab

def cmd_raw(a):
    body = {"payload": a.payload or "", "wait_ms": a.wait, "quiet_ms": a.quiet, "unsafe": a.unsafe}
    if a.family is not None:
        body["family"] = a.family
    else:
        body["opcode"] = a.opcode
    r = client().post("/v1/raw", body)

    def human(d):
        print(f"sent {d['sent']}  ({d['name']})")
        for f in d["replies"]:
            print(f"  <- {f['opcode']} {f['name']:<24} len={f['len']:<4} {f['payload'][:120]}")
            if f.get("text"):
                print(f"     text: {f['text']}")
        if not d["replies"]:
            print("  (no reply)")
    out(r, human)


def cmd_frames(a):
    params = [f"since={a.since}", f"limit={a.limit}"]
    for k in ("dir", "opcode", "family"):
        v = getattr(a, k)
        if v is not None:
            params.append(f"{k}={v}")
    r = client().get("/v1/frames?" + "&".join(params))

    def human(d):
        for f in d["frames"]:
            print(f"#{f['seq']:<6} {f['dir']:<5} {f['opcode']} {f['name']:<24} len={f['len']:<4} {f['payload'][:100]}")
        print(f"(last seq {d['last_seq']})")
    out(r, human)


def cmd_capture(a):
    c = client()
    if a.action == "start":
        out(c.post("/v1/capture/start", {"name": a.name or "capture"}), lambda d: print(f"recording to {d['recording']}"))
    else:
        out(c.post("/v1/capture/stop"), lambda d: print(f"saved {d['saved']}"))


def cmd_decode(a):
    """Summarize a capture file: opcode counts per direction, unknown ones first."""

    from .protocol import text_strings

    counts: collections.Counter = collections.Counter()
    samples: dict = {}
    for line in Path(a.file).read_text().splitlines():
        f = json.loads(line)
        key = (f["dir"], f["opcode"], f["name"])
        counts[key] += 1
        samples.setdefault(key, f["payload"])
    rows = sorted(counts.items(), key=lambda kv: (not kv[0][2].startswith("OP_") and not kv[0][2].endswith("?"), kv[0][0], kv[0][1]))
    for (d, op, name), n in rows:
        text = text_strings(bytes.fromhex(samples[(d, op, name)]))
        print(f"{d:<5} {op} {name:<26} x{n:<4} e.g. {samples[(d, op, name)][:80]}" + (f"  {text[:3]}" if text else ""))


# ----------------------------------------------------------------- configuration

def cmd_snapshot(a):
    snap = client().get("/v1/snapshot")
    if a.output:
        Path(a.output).write_text(json.dumps(snap, indent=1, ensure_ascii=False))
        print(f"wrote {a.output} (snapshot_id {snap.get('snapshot_id')}, complete={snap.get('complete')})")
    else:
        out(snap)


def cmd_refresh(a):
    out(client().post("/v1/refresh", {"target": a.target}, timeout=900))


def cmd_edit(a):
    args = read_json_arg(a.args) if a.args else {}
    r = client().post("/v1/edit", {"op": a.op, "args": args})
    if a.output:
        Path(a.output).write_text(json.dumps(r["desired"], indent=1, ensure_ascii=False))
        print(f"wrote {a.output}; snapshot_id {r['snapshot_id']}")
    _print_plan(r["plan"])


def _print_plan(p):
    if JSON:
        print(json.dumps(p, indent=1))
        return
    items = p.get("items", [])
    print(f"plan against snapshot {p.get('snapshot_id')}: {len(items)} item(s)")
    for it in items:
        print(f"  [{it['index']}] {it['kind']}: {it['label']}  ({len(it.get('steps') or [])} write steps)")
    for n in p.get("notes") or []:
        print(f"  note: {n}")


def cmd_plan(a):
    p = client().post("/v1/plan", {"desired": read_json_arg(a.desired)})
    _print_plan(p)


def cmd_apply(a):
    c = client()
    desired = read_json_arg(a.desired)
    plan = c.post("/v1/plan", {"desired": desired})
    _print_plan(plan)
    if a.snapshot_id and a.snapshot_id != plan["snapshot_id"]:
        die(f"hub changed since you planned (now {plan['snapshot_id']}); review the plan again")
    if not plan.get("items"):
        print("nothing to apply")
        return
    if not a.yes:
        if not sys.stdin.isatty():
            die("refusing to write without --yes (non-interactive)")
        if input("Apply these changes to the hub? [y/N] ").strip().lower() != "y":
            die("aborted")
    r = c.post("/v1/apply", {"desired": desired, "snapshot_id": plan["snapshot_id"]}, timeout=1800)
    out(r, lambda d: print(f"status: {d.get('status')}  message: {d.get('message')}  checkpoint: {d.get('checkpoint')}"))


def cmd_backup(a):
    out(client().post("/v1/backup", {"include_blobs": not a.no_blobs}, timeout=1800),
        lambda d: print(f"backup saved to {d['path']} ({d['devices']} devices, {d['activities']} activities)"))


def cmd_ir(a):
    c = client()
    if a.action == "play":
        out(c.post("/v1/ir/play", {"descriptor": a.descriptor, "pronto": a.pronto, "hex": a.hex}))
    else:
        out(c.post("/v1/ir/learn", {"timeout": a.timeout}, timeout=a.timeout + 15))


def cmd_api(a):
    data = read_json_arg(a.data) if a.data else None
    out(client().request(a.method.upper(), a.path, data))


SKILL_DIRS = {
    # Personal (user-level) skill folders. Agent tools change these; check
    # your tool's docs if one is not picked up. See docs/install.md.
    "claude": "~/.claude/skills",
    "codex": "~/.codex/skills",
    "gemini": "~/.gemini/skills",
    "cursor": "~/.cursor/skills",
    "copilot": "~/.copilot/skills",
    "agents": "~/.agents/skills",
}


def skill_source() -> Path:
    return Path(__file__).resolve().parent / "skills" / "sofabaton"


def cmd_skill(a):
    import shutil

    src = skill_source()
    if a.action == "print":
        print((src / "SKILL.md").read_text())
        return
    if a.action == "path":
        print(src)
        return
    if a.dir:
        bases = [Path(a.dir).expanduser()]
    elif a.agent == "all":
        # Only tools that look installed (their config folder exists).
        bases = [Path(d).expanduser() for d in SKILL_DIRS.values() if Path(d).expanduser().parent.exists()]
    else:
        bases = [Path(SKILL_DIRS[a.agent]).expanduser()]
    for base in bases:
        dest = base / "sofabaton"
        if a.action == "uninstall":
            if dest.is_symlink():
                dest.unlink()
                print(f"removed {dest}")
            elif dest.is_dir() and (dest / "SKILL.md").exists():
                shutil.rmtree(dest)
                print(f"removed {dest}")
            continue
        base.mkdir(parents=True, exist_ok=True)
        if dest.is_symlink() and not dest.exists():
            dest.unlink()  # dangling link from an older install location
        if dest.is_symlink() and dest.resolve() == src:
            print(f"already linked: {dest}")
            continue
        if dest.is_symlink() or dest.exists():
            if not a.force:
                print(f"skip {dest}: exists (use --force to replace)")
                continue
            dest.unlink() if dest.is_symlink() else shutil.rmtree(dest)
        if a.copy:
            shutil.copytree(src, dest)
            print(f"copied skill to {dest}")
        else:
            dest.symlink_to(src)
            print(f"linked {dest} -> {src}")


# ----------------------------------------------------------------- parser

def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="sofa", description="Control a Sofabaton hub (daemon auto-starts).")
    p.add_argument("--json", action="store_true", help="print raw JSON")
    sub = p.add_subparsers(dest="cmd", required=True)

    s = sub.add_parser("setup", help="configure this machine as the daemon host, or as a client (--remote)")
    s.add_argument("--ip", help="hub address (skips discovery unless --discover)")
    s.add_argument("--discover", action="store_true")
    s.add_argument("--timeout", type=float, default=5.0)
    s.add_argument("--lan", action="store_true", help="daemon host: serve the API on the LAN with a token")
    s.add_argument("--remote", metavar="URL", help="client: use the daemon at URL, e.g. http://mac.local:8490")
    s.add_argument("--token", help="client: the host's API token")
    s.set_defaults(fn=cmd_setup)

    s = sub.add_parser("daemon", help="run/start/stop the background daemon")
    s.add_argument("action", choices=["run", "start", "stop", "status", "logs"])
    s.add_argument("--keep-hub", action="store_true", help="on stop: don't release the hub")
    s.add_argument("-f", "--follow", action="store_true")
    s.set_defaults(fn=cmd_daemon)

    sub.add_parser("status", help="hub + daemon status").set_defaults(fn=cmd_status)
    s = sub.add_parser("ls", help="list activities and devices")
    s.add_argument("what", nargs="?", default="all", choices=["all", "activities", "devices"])
    s.add_argument("--refresh", action="store_true")
    s.set_defaults(fn=cmd_ls)
    s = sub.add_parser("show", help="buttons/macros of an activity or commands of a device")
    s.add_argument("target"); s.set_defaults(fn=cmd_show)

    s = sub.add_parser("press", help="press a key: sofa press zidoo down -n 3")
    s.add_argument("target"); s.add_argument("key", nargs="+")
    s.add_argument("-n", "--repeat", type=int, default=1); s.add_argument("--gap", type=int, help="ms between repeats")
    s.set_defaults(fn=cmd_press)
    s = sub.add_parser("start", help="start an activity")
    s.add_argument("activity"); s.add_argument("--wait", action="store_true"); s.add_argument("--timeout", type=float, default=45)
    s.set_defaults(fn=cmd_start)
    s = sub.add_parser("stop", help="stop an activity (default: the running one)")
    s.add_argument("activity", nargs="?"); s.add_argument("--wait", action="store_true"); s.add_argument("--timeout", type=float, default=45)
    s.set_defaults(fn=cmd_stop)
    s = sub.add_parser("run", help="run a key sequence script (see docs/sequences.md)")
    s.add_argument("script", nargs="*"); s.add_argument("-f", "--file")
    s.add_argument("--dry-run", action="store_true"); s.add_argument("--gap", type=int)
    s.set_defaults(fn=cmd_run)
    sub.add_parser("current", help="running activity").set_defaults(fn=cmd_current)
    sub.add_parser("find-remote", help="make the remote beep").set_defaults(fn=cmd_find_remote)
    s = sub.add_parser("events", help="stream hub events")
    s.add_argument("--frames", action="store_true", help="include every protocol frame")
    s.add_argument("--since", type=int); s.add_argument("--duration", type=float, help="stop after N seconds")
    s.set_defaults(fn=cmd_events)

    s = sub.add_parser("raw", help="send a raw protocol frame and show replies")
    g = s.add_mutually_exclusive_group(required=True)
    g.add_argument("--opcode"); g.add_argument("--family", help="low byte; length is derived from the payload")
    s.add_argument("payload", nargs="?", help="hex bytes")
    s.add_argument("--wait", type=int, default=1500); s.add_argument("--quiet", type=int, default=400)
    s.add_argument("--unsafe", action="store_true", help="allow opcodes not known to be read-only")
    s.set_defaults(fn=cmd_raw)
    s = sub.add_parser("frames", help="recent protocol frames")
    s.add_argument("--since", type=int, default=0); s.add_argument("--limit", type=int, default=100)
    s.add_argument("--dir", choices=["hub", "app", "local"]); s.add_argument("--opcode"); s.add_argument("--family")
    s.set_defaults(fn=cmd_frames)
    s = sub.add_parser("capture", help="record frames to a file")
    s.add_argument("action", choices=["start", "stop"]); s.add_argument("name", nargs="?")
    s.set_defaults(fn=cmd_capture)
    s = sub.add_parser("decode", help="summarize a capture file")
    s.add_argument("file"); s.set_defaults(fn=cmd_decode)

    s = sub.add_parser("snapshot", help="hub configuration document")
    s.add_argument("-o", "--output"); s.set_defaults(fn=cmd_snapshot)
    s = sub.add_parser("refresh", help="re-read config from the hub (one target, or everything: slow)")
    s.add_argument("target", nargs="?"); s.set_defaults(fn=cmd_refresh)
    s = sub.add_parser("edit", help="apply an edit helper to the snapshot and show the plan")
    s.add_argument("op"); s.add_argument("--args", help="JSON object, file, or -"); s.add_argument("-o", "--output")
    s.set_defaults(fn=cmd_edit)
    s = sub.add_parser("plan", help="dry-run: what would applying DESIRED write")
    s.add_argument("desired"); s.set_defaults(fn=cmd_plan)
    s = sub.add_parser("apply", help="write DESIRED to the hub (asks for confirmation)")
    s.add_argument("desired"); s.add_argument("--snapshot-id"); s.add_argument("--yes", action="store_true")
    s.set_defaults(fn=cmd_apply)
    s = sub.add_parser("backup", help="full backup incl. IR codes (takes minutes)")
    s.add_argument("--no-blobs", action="store_true"); s.set_defaults(fn=cmd_backup)
    s = sub.add_parser("ir", help="play or learn IR codes")
    s.add_argument("action", choices=["play", "learn"])
    s.add_argument("--descriptor"); s.add_argument("--pronto"); s.add_argument("--hex")
    s.add_argument("--timeout", type=float, default=30)
    s.set_defaults(fn=cmd_ir)
    s = sub.add_parser("api", help="call any API endpoint: sofa api GET /v1/status")
    s.add_argument("method"); s.add_argument("path"); s.add_argument("data", nargs="?")
    s.set_defaults(fn=cmd_api)
    s = sub.add_parser("skill", help="install the agent skill for Claude Code, Codex and other agents")
    s.add_argument("action", choices=["install", "uninstall", "print", "path"])
    s.add_argument("--agent", default="claude", choices=[*SKILL_DIRS, "all"])
    s.add_argument("--dir", help="install into this skills folder instead")
    s.add_argument("--copy", action="store_true", help="copy instead of symlink")
    s.add_argument("--force", action="store_true", help="replace an existing install")
    s.set_defaults(fn=cmd_skill)
    return p


def main(argv: list[str] | None = None) -> None:
    global JSON
    args = build_parser().parse_args(argv)
    JSON = args.json
    try:
        args.fn(args)
    except ApiError as err:
        print(f"error: {err}", file=sys.stderr)
        cands = err.data.get("candidates")
        if cands:
            print("candidates: " + ", ".join(map(str, cands[:40])), file=sys.stderr)
        if JSON:
            print(json.dumps(err.data, indent=1))
        raise SystemExit(2)
    except KeyboardInterrupt:
        raise SystemExit(130)
