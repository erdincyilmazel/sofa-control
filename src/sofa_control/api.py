"""HTTP API of the daemon (aiohttp). See docs/api.md."""

from __future__ import annotations

import asyncio
import hmac
import json
import logging
import os
import signal
from typing import Any

from aiohttp import web

from . import __version__
from .config import Config
from .hub import HubService, ServiceError, jsonable
from .protocol import opcode_for, parse_hex, parse_int
from .sequence import SequenceError

log = logging.getLogger("sofa_control.api")
routes = web.RouteTableDef()
SERVICE = web.AppKey("service", HubService)
CONFIG = web.AppKey("config", Config)
RELEASE = web.AppKey("release", list)


def ok(data: Any, status: int = 200) -> web.Response:
    return web.json_response(jsonable(data), status=status, dumps=lambda o: json.dumps(o, indent=1))


async def body(request: web.Request) -> dict:
    if not request.can_read_body:
        return {}
    try:
        data = await request.json()
    except json.JSONDecodeError as err:
        raise ServiceError(f"invalid JSON body: {err}") from None
    if not isinstance(data, dict):
        raise ServiceError("JSON body must be an object")
    return data


def svc(request: web.Request) -> HubService:
    return request.app[SERVICE]


def flag(request: web.Request, name: str) -> bool:
    return request.query.get(name, "").lower() in ("1", "true", "yes")


@web.middleware
async def errors_and_auth(request: web.Request, handler):
    cfg = request.app[CONFIG]
    if cfg.api_token and request.path != "/v1/health":
        sent = request.headers.get("Authorization", "").removeprefix("Bearer ").strip()
        if not hmac.compare_digest(sent, cfg.api_token):
            return ok({"error": "unauthorized"}, 401)
    try:
        return await handler(request)
    except ServiceError as err:
        return ok({"error": str(err), **err.extra}, err.status)
    except SequenceError as err:
        return ok({"error": str(err)}, 400)
    except (ValueError, KeyError) as err:
        return ok({"error": f"{type(err).__name__}: {err}"}, 400)
    except asyncio.TimeoutError:
        return ok({"error": "timed out waiting for the hub"}, 504)
    except web.HTTPException:
        raise
    except Exception as err:  # surface library errors with their type
        log.exception("handler failed")
        return ok({"error": f"{type(err).__name__}: {err}"}, 500)


# ----------------------------------------------------------------- status

@routes.get("/v1/health")
async def health(request):
    return ok({"ok": True, "version": __version__})


@routes.get("/v1/status")
async def status(request):
    return ok(await svc(request).status())


@routes.get("/v1/hub")
async def hub(request):
    s = svc(request)
    return ok(await s.proxy.hub_info(refresh=flag(request, "refresh")))


@routes.post("/v1/shutdown")
async def shutdown(request):
    """Stop the daemon. With release_hub (default) the hub is let go so the
    official app can connect to it directly again."""

    data = await body(request)
    release = bool(data.get("release_hub", True))
    request.app[RELEASE][0] = release
    asyncio.get_running_loop().call_later(0.2, os.kill, os.getpid(), signal.SIGINT)
    return ok({"stopping": True, "release_hub": release})


# ----------------------------------------------------------------- catalog

@routes.get("/v1/activities")
async def activities(request):
    s = svc(request)
    await s.wait_ready()
    return ok(await s.proxy.activities(refresh=flag(request, "refresh")))


@routes.get("/v1/devices")
async def devices(request):
    s = svc(request)
    await s.wait_ready()
    return ok(await s.proxy.devices(refresh=flag(request, "refresh")))


@routes.get("/v1/current")
async def current(request):
    return ok({"activity": await svc(request).proxy.current_activity()})


@routes.get("/v1/targets/{target}")
async def target(request):
    s = svc(request)
    ent = await s.resolve(request.match_info["target"])
    return ok({"target": ent, **(await s.keys_for(ent))})


# ----------------------------------------------------------------- control

@routes.post("/v1/press")
async def press(request):
    d = await body(request)
    return ok(await svc(request).press(d["target"], d["key"], int(d.get("repeat", 1)), d.get("gap_ms")))


@routes.post("/v1/activity/start")
async def act_start(request):
    d = await body(request)
    return ok(await svc(request).start_activity(d["target"], bool(d.get("wait")), float(d.get("timeout", 45))))


@routes.post("/v1/activity/stop")
async def act_stop(request):
    d = await body(request)
    return ok(await svc(request).stop_activity(d.get("target"), bool(d.get("wait")), float(d.get("timeout", 45))))


@routes.post("/v1/sequence")
async def sequence(request):
    d = await body(request)
    return ok(await svc(request).run_sequence(
        d.get("script"), d.get("steps"), d.get("gap_ms"), bool(d.get("dry_run")),
    ))


@routes.post("/v1/find-remote")
async def find_remote(request):
    return ok(await svc(request).find_remote())


# ----------------------------------------------------------------- events (SSE)

@routes.get("/v1/events")
async def events(request):
    s = svc(request)
    since = request.query.get("since")
    s.tap.publish_frames = s.tap.publish_frames or flag(request, "frames")
    resp = web.StreamResponse(headers={"Content-Type": "text/event-stream", "Cache-Control": "no-cache"})
    await resp.prepare(request)
    try:
        async for ev in s.bus.subscribe(int(since) if since else None):
            await resp.write(f"id: {ev['seq']}\nevent: {ev['kind']}\ndata: {json.dumps(ev)}\n\n".encode())
    except (ConnectionResetError, asyncio.CancelledError):
        pass
    return resp


# ----------------------------------------------------------------- protocol lab

@routes.get("/v1/frames")
async def frames(request):
    q = request.query
    s = svc(request)
    return ok({
        "last_seq": s.tap.seq,
        "frames": s.tap.query(
            since=int(q.get("since", 0)),
            limit=int(q.get("limit", 500)),
            direction=q.get("dir"),
            opcode=parse_int(q["opcode"]) if "opcode" in q else None,
            family=parse_int(q["family"]) if "family" in q else None,
        ),
    })


@routes.post("/v1/raw")
async def raw(request):
    d = await body(request)
    payload = parse_hex(d.get("payload", ""))
    if "family" in d:
        opcode = opcode_for(parse_int(d["family"]), payload)
    else:
        opcode = parse_int(d["opcode"])
    return ok(await svc(request).raw(
        opcode, payload, int(d.get("wait_ms", 1500)), int(d.get("quiet_ms", 400)), bool(d.get("unsafe")),
    ))


@routes.post("/v1/capture/start")
async def capture_start(request):
    d = await body(request)
    path = svc(request).tap.start_capture(d.get("name", "capture"))
    return ok({"recording": str(path)})


@routes.post("/v1/capture/stop")
async def capture_stop(request):
    path = svc(request).tap.stop_capture()
    return ok({"saved": str(path) if path else None})


# ----------------------------------------------------------------- configuration

@routes.get("/v1/snapshot")
async def snapshot(request):
    return ok(await svc(request).snapshot())


@routes.post("/v1/refresh")
async def refresh(request):
    d = await body(request)
    return ok(await svc(request).refresh(d.get("target")))


@routes.post("/v1/edit")
async def edit(request):
    d = await body(request)
    return ok(await svc(request).edit(d["op"], d.get("args", {}), d.get("base")))


@routes.post("/v1/plan")
async def plan(request):
    d = await body(request)
    return ok(await svc(request).plan(d["desired"]))


@routes.post("/v1/apply")
async def apply(request):
    d = await body(request)
    if not d.get("snapshot_id"):
        raise ServiceError("snapshot_id is required (from /v1/plan)")
    return ok(await svc(request).apply(d["desired"], d["snapshot_id"]))


@routes.post("/v1/backup")
async def backup(request):
    d = await body(request)
    return ok(await svc(request).backup(bool(d.get("include_blobs", True))))


@routes.post("/v1/ir/play")
async def ir_play(request):
    d = await body(request)
    return ok(await svc(request).ir_play(d.get("descriptor"), d.get("pronto"), d.get("hex")))


@routes.post("/v1/ir/learn")
async def ir_learn(request):
    d = await body(request)
    return ok(await svc(request).ir_learn(float(d.get("timeout", 30))))


# ----------------------------------------------------------------- app

def build_app(cfg: Config) -> web.Application:
    app = web.Application(middlewares=[errors_and_auth])
    app[CONFIG] = cfg
    app[SERVICE] = HubService(cfg)
    app[RELEASE] = [False]
    app.add_routes(routes)

    async def on_startup(app):
        await app[SERVICE].start()

    async def on_cleanup(app):
        await app[SERVICE].stop(release_hub=app[RELEASE][0])

    app.on_startup.append(on_startup)
    app.on_cleanup.append(on_cleanup)
    return app


def serve(cfg: Config) -> None:
    loopback = cfg.api_host in ("127.0.0.1", "localhost", "::1")
    if not loopback and not cfg.api_token:
        raise SystemExit("refusing to listen on a non-loopback address without api_token set")
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    logging.getLogger("sofabaton").setLevel(logging.WARNING)
    web.run_app(build_app(cfg), host=cfg.api_host, port=cfg.api_port, print=None)
