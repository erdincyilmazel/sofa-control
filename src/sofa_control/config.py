"""Configuration and on-disk locations.

Config lives in ``~/.config/sofa-control/config.json``; every key can be
overridden with an environment variable (``SOFA_HUB_IP`` etc.).
"""

from __future__ import annotations

import json
import os
from dataclasses import asdict, dataclass, fields
from pathlib import Path

CONFIG_DIR = Path(os.environ.get("SOFA_CONFIG_DIR", Path.home() / ".config" / "sofa-control"))
STATE_DIR = Path(os.environ.get("SOFA_STATE_DIR", Path.home() / ".local" / "state" / "sofa-control"))
CONFIG_FILE = CONFIG_DIR / "config.json"


@dataclass
class Config:
    hub_ip: str | None = None
    # TCP port on this machine that the hub dials back to.
    hub_listen_port: int = 8200
    # UDP port the official app uses to find the proxy (keep 8102 for iOS).
    app_discovery_port: int = 8102
    # Advertise the daemon as a hub so the official app can connect through it.
    proxy_enabled: bool = True
    # HTTP API of the daemon.
    api_host: str = "127.0.0.1"
    api_port: int = 8490
    # Required when api_host is not loopback (Bearer token).
    api_token: str | None = None
    # Default pause between key presses in sequences, in milliseconds.
    default_gap_ms: int = 350
    # Client mode: the daemon runs on another machine (e.g. http://mac.local:8490).
    # When set, this machine never starts a daemon of its own.
    remote_url: str | None = None

    @property
    def api_url(self) -> str:
        if self.remote_url:
            return self.remote_url.rstrip("/")
        host = "127.0.0.1" if self.api_host in ("0.0.0.0", "::") else self.api_host
        return f"http://{host}:{self.api_port}"


_ENV = {
    "hub_ip": "SOFA_HUB_IP",
    "hub_listen_port": "SOFA_HUB_LISTEN_PORT",
    "app_discovery_port": "SOFA_APP_DISCOVERY_PORT",
    "proxy_enabled": "SOFA_PROXY_ENABLED",
    "api_host": "SOFA_API_HOST",
    "api_port": "SOFA_API_PORT",
    "api_token": "SOFA_API_TOKEN",
    "default_gap_ms": "SOFA_DEFAULT_GAP_MS",
    "remote_url": "SOFA_API_URL",
}


def _coerce(kind: type | str, raw: str):
    k = kind if isinstance(kind, str) else kind.__name__
    if "bool" in k:
        return raw.strip().lower() in ("1", "true", "yes", "on")
    if "int" in k:
        return int(raw)
    return raw


def load() -> Config:
    data: dict = {}
    if CONFIG_FILE.exists():
        data = json.loads(CONFIG_FILE.read_text())
    cfg = Config(**{f.name: data[f.name] for f in fields(Config) if f.name in data})
    for f in fields(Config):
        env = os.environ.get(_ENV[f.name])
        if env is not None:
            setattr(cfg, f.name, _coerce(f.type, env))
    return cfg


def save(cfg: Config) -> Path:
    CONFIG_DIR.mkdir(parents=True, exist_ok=True)
    CONFIG_FILE.write_text(json.dumps(asdict(cfg), indent=2) + "\n")
    return CONFIG_FILE


def state_path(*parts: str) -> Path:
    p = STATE_DIR.joinpath(*parts)
    p.parent.mkdir(parents=True, exist_ok=True)
    return p
