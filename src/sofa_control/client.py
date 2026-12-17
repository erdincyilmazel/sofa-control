"""Small stdlib HTTP client for the daemon, with auto-start."""

from __future__ import annotations

import json
import os
import subprocess
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from typing import Any

from . import config as cfgmod


class ApiError(RuntimeError):
    def __init__(self, status: int, data: dict):
        super().__init__(data.get("error", f"HTTP {status}"))
        self.status = status
        self.data = data


class Client:
    def __init__(self, cfg: cfgmod.Config | None = None):
        self.cfg = cfg or cfgmod.load()
        self.base = self.cfg.api_url

    @property
    def is_local(self) -> bool:
        host = urllib.parse.urlsplit(self.base).hostname or ""
        return host in ("127.0.0.1", "localhost", "::1")

    def request(self, method: str, path: str, data: Any = None, timeout: float = 120) -> Any:
        body = None if data is None else json.dumps(data).encode()
        req = urllib.request.Request(self.base + path, data=body, method=method)
        req.add_header("Content-Type", "application/json")
        if self.cfg.api_token:
            req.add_header("Authorization", f"Bearer {self.cfg.api_token}")
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                return json.loads(resp.read() or b"null")
        except urllib.error.HTTPError as err:
            try:
                payload = json.loads(err.read())
            except Exception:
                payload = {"error": f"HTTP {err.code}"}
            raise ApiError(err.code, payload) from None

    def get(self, path: str, **kw) -> Any:
        return self.request("GET", path, **kw)

    def post(self, path: str, data: Any = None, **kw) -> Any:
        return self.request("POST", path, data if data is not None else {}, **kw)

    def alive(self) -> bool:
        try:
            self.request("GET", "/v1/health", timeout=1.5)
            return True
        except (urllib.error.URLError, ConnectionError, TimeoutError, ApiError, OSError):
            return False

    def ensure_daemon(self, wait: float = 20.0) -> None:
        """Start the daemon in the background if it is not running."""

        if self.alive():
            return
        if not self.is_local:
            raise SystemExit(
                f"cannot reach the sofa daemon at {self.base}. Is the daemon host on and "
                "running `sofa daemon start`? (This machine is a client; it never starts its own.)"
            )
        if not self.cfg.hub_ip:
            raise SystemExit("No hub configured. Run `sofa setup` first.")
        logf = cfgmod.state_path("daemon.log")
        with open(logf, "ab") as fh:
            subprocess.Popen(
                [sys.executable, "-m", "sofa_control", "daemon", "run"],
                stdout=fh, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL,
                start_new_session=True,
            )
        end = time.time() + wait
        while time.time() < end:
            if self.alive():
                return
            time.sleep(0.3)
        raise SystemExit(f"daemon did not come up; see {logf}")
