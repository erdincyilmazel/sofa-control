"""HubService: one long-lived hub session shared by the API.

It wraps ``sofabaton.AsyncXProxy`` (the reverse-engineered protocol engine)
and adds what agents and apps need on top:

* name resolution for targets and keys, and timed key sequences;
* a frame tap on every byte the hub, the official app and this process
  exchange, kept in a ring buffer and optionally recorded to a capture
  file (the raw material for extending the protocol);
* raw frame sends for exploring opcodes the library does not cover;
* configuration editing through snapshot -> edit -> plan -> apply.
"""

from __future__ import annotations

import asyncio
import collections
import dataclasses
import enum
import json
import logging
import threading
import time
from pathlib import Path
from typing import Any, AsyncIterator, Callable

from sofabaton import (
    AsyncXProxy,
    HubConfig,
    DocumentError,
    IrPayload,
    build_hub_sync_plan,
    edits,
)
from sofabaton.deframer import Deframer

from . import config as cfgmod
from .protocol import READ_ONLY_OPCODES, build_frame, op_name, text_strings
from .resolve import (
    Entity,
    Key,
    ResolveError,
    resolve_activity_key,
    resolve_device_key,
    resolve_entity,
)
from .sequence import Step, from_json, parse

log = logging.getLogger("sofa_control.hub")

EDIT_OPS = {
    name: getattr(edits, name)
    for name in (
        "add_command", "add_favorite", "bind_button", "clear_button", "remove_favorite",
        "rename_activity", "rename_command", "rename_device", "reorder_favorites",
        "set_activity_appearance", "set_command_payload", "set_device_appearance",
        "set_idle_behavior",
    )
}


class ServiceError(RuntimeError):
    """An error with an HTTP status and optional hints for the caller."""

    def __init__(self, message: str, status: int = 400, **extra: Any):
        super().__init__(message)
        self.status = status
        self.extra = extra


def jsonable(obj: Any) -> Any:
    if obj is None or isinstance(obj, (str, int, float, bool)):
        return obj
    if isinstance(obj, (bytes, bytearray)):
        return obj.hex()
    if isinstance(obj, enum.Enum):
        return obj.value
    if isinstance(obj, dict):
        return {str(k): jsonable(v) for k, v in obj.items()}
    if isinstance(obj, (list, tuple, set, frozenset)):
        return [jsonable(v) for v in obj]
    to_dict = getattr(obj, "to_dict", None)
    if callable(to_dict):
        return jsonable(to_dict())
    if dataclasses.is_dataclass(obj):
        return jsonable({f.name: getattr(obj, f.name) for f in dataclasses.fields(obj)})
    return repr(obj)


# --------------------------------------------------------------------- events


class EventBus:
    """Sequenced fan-out with a replay buffer (for SSE ``?since=``)."""

    def __init__(self, keep: int = 2000):
        self._seq = 0
        self._buf: collections.deque[dict] = collections.deque(maxlen=keep)
        self._subs: set[asyncio.Queue] = set()

    def publish(self, kind: str, **payload: Any) -> dict:
        self._seq += 1
        ev = {"seq": self._seq, "ts": time.time(), "kind": kind, **jsonable(payload)}
        self._buf.append(ev)
        for q in list(self._subs):
            if q.full():
                try:
                    q.get_nowait()
                except asyncio.QueueEmpty:
                    pass
            q.put_nowait(ev)
        return ev

    def since(self, seq: int) -> list[dict]:
        return [e for e in self._buf if e["seq"] > seq]

    async def subscribe(self, since: int | None = None) -> AsyncIterator[dict]:
        q: asyncio.Queue = asyncio.Queue(maxsize=1000)
        self._subs.add(q)
        try:
            if since is not None:
                for e in self.since(since):
                    yield e
            while True:
                yield await q.get()
        finally:
            self._subs.discard(q)


# --------------------------------------------------------------------- frames


class FrameTap:
    """Deframes the three byte streams and stores decoded frames.

    Directions: ``hub`` (hub -> us), ``app`` (official app -> hub, when the
    app is connected through our proxy), ``local`` (this process -> hub).
    Callbacks arrive on the engine's threads; we hop to the loop.
    """

    def __init__(self, loop: asyncio.AbstractEventLoop, bus: EventBus, keep: int = 20000):
        self.loop = loop
        self.bus = bus
        self.frames: collections.deque[dict] = collections.deque(maxlen=keep)
        self.seq = 0
        self._lock = threading.Lock()
        self._deframers = {d: Deframer() for d in ("hub", "app", "local")}
        self._waiters: list[Callable[[dict], None]] = []
        self.capture_file: Path | None = None
        self._capture_fh = None
        self.publish_frames = False

    def reset(self, direction: str) -> None:
        with self._lock:
            self._deframers[direction].reset()

    def feed(self, direction: str, data: bytes) -> None:
        with self._lock:
            frames = self._deframers[direction].feed(bytes(data), 0)
            now = time.time()
            recs = []
            for opcode, raw, payload, *_ in frames:
                self.seq += 1
                recs.append({
                    "seq": self.seq,
                    "ts": round(now, 4),
                    "dir": direction,
                    "opcode": f"0x{opcode:04X}",
                    "family": f"0x{opcode & 0xFF:02X}",
                    "name": op_name(opcode),
                    "len": len(payload),
                    "payload": payload.hex(),
                })
            for r in recs:
                self.frames.append(r)
                if self._capture_fh:
                    self._capture_fh.write(json.dumps(r) + "\n")
                    self._capture_fh.flush()
        if recs:
            self.loop.call_soon_threadsafe(self._deliver, recs)

    def _deliver(self, recs: list[dict]) -> None:
        for r in recs:
            for w in list(self._waiters):
                w(r)
            if self.publish_frames:
                self.bus.publish("frame", frame=r)

    def watch(self, cb: Callable[[dict], None]) -> Callable[[], None]:
        self._waiters.append(cb)
        return lambda: self._waiters.remove(cb) if cb in self._waiters else None

    def query(self, since: int = 0, limit: int = 500, direction: str | None = None,
              opcode: int | None = None, family: int | None = None) -> list[dict]:
        with self._lock:
            out = [f for f in self.frames if f["seq"] > since]
        if direction:
            out = [f for f in out if f["dir"] == direction]
        if opcode is not None:
            out = [f for f in out if int(f["opcode"], 16) == opcode]
        if family is not None:
            out = [f for f in out if int(f["family"], 16) == family]
        return out[-limit:] if limit else out

    def start_capture(self, name: str) -> Path:
        self.stop_capture()
        safe = "".join(c if c.isalnum() or c in "-_." else "_" for c in name) or "capture"
        path = cfgmod.state_path("captures", f"{time.strftime('%Y%m%d-%H%M%S')}-{safe}.jsonl")
        with self._lock:
            self._capture_fh = path.open("a")
            self.capture_file = path
        return path

    def stop_capture(self) -> Path | None:
        with self._lock:
            path, fh = self.capture_file, self._capture_fh
            self._capture_fh = None
            self.capture_file = None
        if fh:
            fh.close()
        return path


# --------------------------------------------------------------------- service


class HubService:
    def __init__(self, cfg: cfgmod.Config):
        if not cfg.hub_ip:
            raise ServiceError("no hub configured: run `sofa setup` or set SOFA_HUB_IP", 503)
        self.cfg = cfg
        self.bus = EventBus()
        self.proxy: AsyncXProxy | None = None
        self.tap: FrameTap | None = None
        self._keys_cache: dict[int, Any] = {}
        self._seq_lock = asyncio.Lock()
        self._event_task: asyncio.Task | None = None
        self.started_at = time.time()

    # ------------------------------------------------------------ lifecycle

    async def start(self) -> None:
        loop = asyncio.get_running_loop()
        overrides: dict[str, Any] = dict(
            hub_ip=self.cfg.hub_ip,
            hub_listen_port=self.cfg.hub_listen_port,
            app_discovery_port=self.cfg.app_discovery_port,
            proxy_enabled=self.cfg.proxy_enabled,
        )
        ident = self._load_identity()
        if ident and ident.get("host") == self.cfg.hub_ip:
            # Discovered identity: the proxy advertises as this hub so the
            # official app can connect through the daemon.
            self.proxy = AsyncXProxy.from_config(HubConfig.from_dict(ident), **overrides)
        else:
            self.proxy = AsyncXProxy(**overrides)
        state_file = cfgmod.state_path("cache.json")
        if state_file.exists():
            try:
                await self.proxy.import_state(json.loads(state_file.read_text()))
            except Exception as exc:  # a stale cache is not fatal
                log.warning("ignoring cache %s: %s", state_file, exc)

        self.tap = FrameTap(loop, self.bus)
        engine = self.proxy.sync
        transport = engine.transport
        transport.on_hub_frame(lambda data, _cid: self.tap.feed("hub", data))
        transport.on_app_frame(lambda data, _cid: self.tap.feed("app", data))
        original_send = transport.send_local

        def tapped_send(frame: bytes) -> None:
            self.tap.feed("local", frame)
            original_send(frame)

        transport.send_local = tapped_send  # instance attribute shadows the method

        await self.proxy.start()
        self._event_task = asyncio.create_task(self._pump_events())

    async def stop(self, release_hub: bool = False) -> None:
        if self._event_task:
            self._event_task.cancel()
        if self.tap:
            self.tap.stop_capture()
        if self.proxy:
            await self._save_cache()
            await self.proxy.stop(release_hub=release_hub)

    def _load_identity(self) -> dict | None:
        p = cfgmod.state_path("identity.json")
        return json.loads(p.read_text()) if p.exists() else None

    async def _save_cache(self) -> None:
        try:
            doc = await self.proxy.export_state()
            cfgmod.state_path("cache.json").write_text(json.dumps(doc))
        except Exception as exc:
            log.debug("cache export failed: %s", exc)

    async def _pump_events(self) -> None:
        async for ev in self.proxy.events():
            d = jsonable(ev)
            kind = d.get("kind", "event")
            if kind in ("snapshot_changed", "activity_list_updated", "catalog_ready"):
                self._keys_cache.clear()
                asyncio.create_task(self._save_cache())
            self.bus.publish(kind, payload=d.get("payload"))

    # ------------------------------------------------------------ status/catalog

    async def status(self) -> dict:
        # Right after start the hub has not dialled back yet; give it a moment
        # so callers don't mistake startup for a failure.
        if time.time() - self.started_at < 15:
            await self.proxy.wait_connected(5)
        st = jsonable(await self.proxy.status())
        st["daemon"] = {
            "uptime_s": round(time.time() - self.started_at),
            "hub_ip": self.cfg.hub_ip,
            "capture_file": str(self.tap.capture_file) if self.tap and self.tap.capture_file else None,
            "frames_seen": self.tap.seq if self.tap else 0,
        }
        st["current_activity"] = await self.proxy.current_activity()
        return st

    def _require(self, write: bool = True) -> None:
        if not self.proxy:
            raise ServiceError("daemon not started", 503)

    async def wait_ready(self, timeout: float = 20.0) -> None:
        if not await self.proxy.wait_until_controllable(timeout):
            st = await self.proxy.status()
            if st.app_connected:
                raise ServiceError(
                    "the official Sofabaton app is connected and owns the hub; close it to regain control",
                    409, mode=st.mode,
                )
            raise ServiceError(
                f"hub not controllable (mode={st.mode}). If the official Sofabaton app is open on a "
                "phone or tablet it holds the hub directly; close it and the daemon reconnects within seconds.",
                503, mode=st.mode,
            )
        await self.proxy.wait_until_ready(timeout)

    async def entities(self, refresh: bool = False) -> tuple[list[Entity], list[Entity]]:
        await self.wait_ready()
        acts = await self.proxy.activities(refresh=refresh)
        devs = await self.proxy.devices(refresh=refresh)
        return (
            [Entity("activity", a.activity_id, a.name) for a in acts],
            [Entity("device", d.device_id, d.name) for d in devs],
        )

    async def resolve(self, target: str | int) -> Entity:
        acts, devs = await self.entities()
        try:
            return resolve_entity(target, acts, devs)
        except ResolveError as err:
            raise ServiceError(str(err), 404, candidates=err.candidates) from None

    async def keys_for(self, ent: Entity) -> dict:
        """Buttons+macros for an activity, commands for a device (cached)."""

        if ent.id in self._keys_cache:
            return self._keys_cache[ent.id]
        await self.wait_ready()
        if ent.kind == "activity":
            buttons = await self.proxy.buttons(ent.id)
            try:
                macros = await self.proxy.macros(ent.id)
            except Exception:
                macros = []
            try:
                favorites = await self.proxy.favorites(ent.id)
            except Exception:
                favorites = []
            out = {
                "buttons": [jsonable(b) for b in buttons],
                "macros": [jsonable(m) for m in macros],
                "favorites": [jsonable(f) for f in favorites],
            }
        else:
            out = {"commands": [jsonable(c) for c in await self.proxy.commands(ent.id)]}
        self._keys_cache[ent.id] = out
        return out

    async def resolve_key(self, ent: Entity, key: str | int) -> Key:
        keys = await self.keys_for(ent)
        try:
            if ent.kind == "activity":
                return resolve_activity_key(
                    key,
                    [(b["button_code"], b["name"]) for b in keys["buttons"]],
                    [(m["command_id"], m["label"]) for m in keys["macros"]],
                )
            return resolve_device_key(key, [(c["command_id"], c["label"]) for c in keys["commands"]])
        except ResolveError as err:
            raise ServiceError(
                f"{ent.kind} '{ent.name}': {err}", 404, candidates=err.candidates
            ) from None

    # ------------------------------------------------------------ control

    async def press(self, target: str | int, key: str | int, repeat: int = 1, gap_ms: int | None = None) -> dict:
        ent = await self.resolve(target)
        k = await self.resolve_key(ent, key)
        gap = (self.cfg.default_gap_ms if gap_ms is None else gap_ms) / 1000
        for i in range(repeat):
            ok = await self.proxy.send(ent.id, k.code)
            if not ok:
                st = await self.proxy.status()
                raise ServiceError(f"hub refused the press (mode={st.mode})", 409, mode=st.mode)
            self.bus.publish("press", target={"kind": ent.kind, "id": ent.id, "name": ent.name},
                             key={"code": k.code, "label": k.label, "source": k.source})
            if i < repeat - 1:
                await asyncio.sleep(gap)
        return {"target": jsonable(ent), "key": jsonable(k), "repeat": repeat}

    async def _wait_activity(self, want: int | None, timeout: float) -> bool:
        end = time.monotonic() + timeout
        while time.monotonic() < end:
            cur = await self.proxy.current_activity()
            cur_id = cur.get("activity_id") if cur else None
            if cur_id == want:
                return True
            await asyncio.sleep(0.25)
        return False

    async def start_activity(self, target: str | int, wait: bool = False, timeout: float = 45) -> dict:
        ent = await self.resolve(target)
        if ent.kind != "activity":
            raise ServiceError(f"'{ent.name}' is a device, not an activity")
        if not await self.proxy.start_activity(ent.id):
            raise ServiceError("hub refused to start the activity", 409)
        reached = await self._wait_activity(ent.id, timeout) if wait else None
        return {"activity": jsonable(ent), "reached": reached}

    async def stop_activity(self, target: str | int | None = None, wait: bool = False, timeout: float = 45) -> dict:
        if target is None:
            cur = await self.proxy.current_activity()
            if not cur:
                return {"activity": None, "note": "nothing running"}
            act_id = cur["activity_id"]
            ent = Entity("activity", act_id, cur.get("name") or str(act_id))
        else:
            ent = await self.resolve(target)
        if not await self.proxy.stop_activity(ent.id):
            raise ServiceError("hub refused to stop the activity", 409)
        reached = await self._wait_activity(None, timeout) if wait else None
        return {"activity": jsonable(ent), "reached": reached}

    async def run_sequence(self, script: str | None = None, steps: list[dict] | None = None,
                           gap_ms: int | None = None, dry_run: bool = False) -> dict:
        parsed: list[Step] = parse(script) if script is not None else from_json(steps or [])
        gap = self.cfg.default_gap_ms if gap_ms is None else gap_ms
        # Resolve everything first so a typo fails before anything is pressed.
        plan: list[tuple[Step, Entity | None, Key | None]] = []
        current: Entity | None = None
        for st in parsed:
            if st.op in ("press", "target"):
                if st.target:
                    current = await self.resolve(st.target)
                if st.op == "target":
                    continue
                if current is None:
                    raise ServiceError(f"line {st.line}: no target yet (write 'name: key')")
                plan.append((st, current, await self.resolve_key(current, st.key)))
            elif st.op == "start":
                ent = await self.resolve(st.target)
                if ent.kind != "activity":
                    raise ServiceError(f"line {st.line}: '{ent.name}' is not an activity")
                plan.append((st, ent, None))
            else:
                plan.append((st, await self.resolve(st.target) if st.target else None, None))
        resolved = [
            {"step": s.to_dict(), "target": jsonable(e) if e else None, "key": jsonable(k) if k else None}
            for s, e, k in plan
        ]
        if dry_run:
            return {"dry_run": True, "steps": resolved}

        async with self._seq_lock:
            t0 = time.monotonic()
            done = 0
            for st, ent, key in plan:
                if st.op == "press":
                    for _ in range(st.repeat):
                        if not await self.proxy.send(ent.id, key.code):
                            raise ServiceError(f"line {st.line}: hub refused the press", 409, completed=done)
                        self.bus.publish("press", target=jsonable(ent), key=jsonable(key))
                        await asyncio.sleep(gap / 1000)
                elif st.op == "wait":
                    await asyncio.sleep(st.ms / 1000)
                elif st.op == "gap":
                    gap = st.ms
                elif st.op == "start":
                    await self.start_activity(ent.id, wait=st.wait)
                elif st.op == "stop":
                    await self.stop_activity(ent.id if ent else None, wait=st.wait)
                done += 1
        return {"steps": resolved, "completed": done, "elapsed_ms": int((time.monotonic() - t0) * 1000)}

    async def find_remote(self) -> dict:
        await self.wait_ready()
        return {"ok": await self.proxy.find_remote()}

    # ------------------------------------------------------------ raw protocol

    async def raw(self, opcode: int, payload: bytes, wait_ms: int = 1500, quiet_ms: int = 400,
                  unsafe: bool = False) -> dict:
        """Send one frame and collect what the hub answers.

        Collection stops ``quiet_ms`` after the last hub frame, or at
        ``wait_ms`` at the latest.
        """

        if (opcode >> 8) != len(payload):
            raise ServiceError(
                f"opcode 0x{opcode:04X} implies a {opcode >> 8}-byte payload; got {len(payload)}. "
                "Pass the family (low byte) with --family to derive the opcode."
            )
        if opcode not in READ_ONLY_OPCODES and not unsafe:
            raise ServiceError(
                f"0x{opcode:04X} is not a known read-only opcode; it may change hub configuration. "
                "Re-send with unsafe=true only if you accept that risk.",
                403,
            )
        await self.wait_ready()
        replies: list[dict] = []
        last = asyncio.get_running_loop().time()
        start = last

        def on_frame(rec: dict) -> None:
            nonlocal last
            if rec["dir"] == "hub":
                replies.append(rec)
                last = asyncio.get_running_loop().time()

        unwatch = self.tap.watch(on_frame)
        try:
            frame = build_frame(opcode, payload)
            sent = await self.proxy.run(self.proxy.sync.enqueue_cmd, opcode, payload)
            if not sent:
                raise ServiceError("engine refused to send (app connected?)", 409)
            loop = asyncio.get_running_loop()
            while True:
                now = loop.time()
                if now - start >= wait_ms / 1000:
                    break
                if replies and now - last >= quiet_ms / 1000:
                    break
                await asyncio.sleep(0.05)
        finally:
            unwatch()
        for r in replies:
            data = bytes.fromhex(r["payload"])
            strings = text_strings(data)
            if strings:
                r["text"] = strings
        return {"sent": frame.hex(), "opcode": f"0x{opcode:04X}", "name": op_name(opcode), "replies": replies}

    # ------------------------------------------------------------ configuration

    async def snapshot(self) -> dict:
        snap = await self.proxy.snapshot()
        return jsonable(snap)

    async def refresh(self, target: str | int | None = None) -> dict:
        await self.wait_ready()
        if target is None:
            snap = await self.proxy.refresh()
        else:
            ent = await self.resolve(target)
            kw = {"activity_id": ent.id} if ent.kind == "activity" else {"device_id": ent.id}
            snap = await self.proxy.refresh(**kw)
        self._keys_cache.clear()
        return {"snapshot_id": snap.snapshot_id, "complete": snap.complete}

    async def edit(self, op: str, args: dict, base: dict | None = None) -> dict:
        fn = EDIT_OPS.get(op)
        if fn is None:
            raise ServiceError(f"unknown edit op '{op}'", candidates=sorted(EDIT_OPS))
        snap = await self.proxy.snapshot()
        bundle = base or snap.bundle
        try:
            result = fn(bundle, **args)
        except (TypeError, ValueError, KeyError) as err:
            raise ServiceError(f"{op}: {err}") from None
        extra = {}
        if isinstance(result, tuple):  # add_command returns (bundle, command_id)
            result, extra["command_id"] = result[0], result[1]
        plan = await self.plan(result)
        return {"desired": result, "snapshot_id": snap.snapshot_id, "plan": plan, **extra}

    @staticmethod
    def _as_bundle(doc: dict) -> dict:
        """Accept a saved snapshot document as a desired bundle."""

        return {k: v for k, v in doc.items() if k not in ("snapshot_id", "engine_generation")}

    async def plan(self, desired: dict) -> dict:
        desired = self._as_bundle(desired)
        snap = await self.proxy.snapshot()
        st = await self.proxy.status()
        try:
            plan = build_hub_sync_plan(snap.bundle, desired, hub_version=st.hub_version)
        except DocumentError as err:
            hint = None
            if "refresh" in str(err) or getattr(err, "code", None) in ("not_editable", "incomplete"):
                hint = "read the entity in full first: `sofa refresh <activity or device>`"
            raise ServiceError(str(err), 422, code=getattr(err, "code", None), hint=hint) from None
        return {"snapshot_id": snap.snapshot_id, **jsonable(plan)}

    async def apply(self, desired: dict, snapshot_id: str) -> dict:
        desired = self._as_bundle(desired)
        await self.wait_ready()
        snap = await self.proxy.snapshot()
        if snap.snapshot_id != snapshot_id:
            raise ServiceError("hub configuration changed since that plan; re-plan", 409,
                               current_snapshot_id=snap.snapshot_id)
        ckpt = cfgmod.state_path("applies", f"{time.strftime('%Y%m%d-%H%M%S')}.json")

        def on_state(state: Any) -> None:
            ckpt.write_text(json.dumps(jsonable(state), indent=1))

        result = await self.proxy.sync_hub(
            baseline=snap.bundle, desired=desired, snapshot_id=snapshot_id,
            on_state=on_state,
            progress=lambda p: self.bus.publish("apply_progress", progress=p),
        )
        self._keys_cache.clear()
        out = jsonable(result)
        out["checkpoint"] = str(ckpt)
        return out

    async def backup(self, include_blobs: bool = True) -> dict:
        await self.wait_ready()
        bundle = await self.proxy.backup(
            include_blobs=include_blobs,
            progress=lambda p: self.bus.publish("backup_progress", progress=p),
        )
        path = cfgmod.state_path("backups", f"{time.strftime('%Y%m%d-%H%M%S')}.json")
        path.write_text(json.dumps(jsonable(bundle)))
        return {"path": str(path), "devices": len(bundle.get("devices", [])),
                "activities": len(bundle.get("activities", []))}

    # ------------------------------------------------------------ IR

    async def ir_play(self, descriptor: str | None = None, pronto: str | None = None,
                      hex_: str | None = None) -> dict:
        await self.wait_ready()
        if descriptor:
            p = IrPayload.from_descriptor(descriptor)
        elif pronto:
            p = IrPayload.from_pronto(pronto)
        elif hex_:
            p = IrPayload.from_hex(hex_)
        else:
            raise ServiceError("give descriptor, pronto or hex")
        await self.proxy.play(p)
        return {"played": True}

    async def ir_learn(self, timeout: float = 30) -> dict:
        await self.wait_ready()
        p = await self.proxy.learn_ir(timeout=timeout)
        return {"payload": jsonable(p)}
