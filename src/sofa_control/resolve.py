"""Turn human/agent-friendly names into hub ids.

Targets are activities (ids 101+) or devices (ids 1-99, plus 51 for the
X2 Matter device). Keys are:

* on an **activity**: a physical button name (``OK``, ``VOL_UP``, ``up``),
  a macro label, or a raw button code;
* on a **device**: a command label (``"Navigate down"``), an alias such as
  ``down`` / ``ok`` / ``back`` that maps to common labels, or a command id.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Iterable, Sequence

from sofabaton import BUTTONNAME_BY_CODE


class ResolveError(ValueError):
    def __init__(self, message: str, candidates: Sequence[str] = ()):
        super().__init__(message)
        self.candidates = list(candidates)


def norm(text: str) -> str:
    t = text.lower().replace("+", " plus ").replace("&", " and ")
    t = re.sub(r"[^a-z0-9]+", " ", t)
    return " ".join(t.split())


@dataclass(frozen=True)
class Entity:
    kind: str  # "activity" | "device"
    id: int
    name: str


@dataclass(frozen=True)
class Key:
    code: int  # button code (activity) or command id (device)
    label: str
    source: str  # "button" | "macro" | "command" | "raw"


def _match(query: str, items: Iterable[tuple[str, object]], what: str):
    """Exact (normalized) > prefix > word-subset > substring; unique or error."""

    items = list(items)
    q = norm(query)
    if not q:
        raise ResolveError(f"empty {what}")
    tiers = [
        [o for n, o in items if norm(n) == q],
        [o for n, o in items if norm(n).startswith(q)],
        [o for n, o in items if set(q.split()) <= set(norm(n).split())],
        [o for n, o in items if q in norm(n)],
    ]
    for tier in tiers:
        uniq = list(dict.fromkeys(tier))
        if len(uniq) == 1:
            return uniq[0]
        if len(uniq) > 1:
            names = [n for n, o in items if o in uniq]
            raise ResolveError(f"'{query}' is ambiguous for {what}", names)
    raise ResolveError(f"no {what} matches '{query}'", [n for n, _ in items])


def resolve_entity(query: str | int, activities: Sequence[Entity], devices: Sequence[Entity]) -> Entity:
    every = list(activities) + list(devices)
    if isinstance(query, int) or (isinstance(query, str) and query.strip().isdigit()):
        i = int(query)
        for e in every:
            if e.id == i:
                return e
        raise ResolveError(f"no activity or device with id {i}", [f"{e.id}: {e.name}" for e in every])
    q = str(query)
    kind = None
    if q.lower().startswith(("activity:", "device:")):
        kind, q = q.split(":", 1)
        kind = kind.lower()
    pool = [e for e in every if kind is None or e.kind == kind]
    names = [(e.name, e) for e in pool]
    # "zidoo" should find the device before "Watch Zidoo"; an exact name wins.
    try:
        return _match(q, names, "target")
    except ResolveError as err:
        if "ambiguous" not in str(err):
            raise
        exact_dev = [e for e in pool if e.kind == "device" and norm(q) in norm(e.name)]
        if len(exact_dev) == 1:
            return exact_dev[0]
        raise


# ---------------------------------------------------------------- buttons

BUTTON_ALIASES: dict[str, str] = {
    "select": "OK", "enter": "OK", "center": "OK", "confirm": "OK",
    "return": "BACK",
    "volume up": "VOL_UP", "vol plus": "VOL_UP", "volup": "VOL_UP",
    "volume down": "VOL_DOWN", "vol minus": "VOL_DOWN", "voldown": "VOL_DOWN",
    "channel up": "CH_UP", "chup": "CH_UP", "page up": "CH_UP",
    "channel down": "CH_DOWN", "chdown": "CH_DOWN", "page down": "CH_DOWN",
    "rewind": "REW", "fast forward": "FWD", "forward": "FWD", "ff": "FWD",
    "play pause": "PAUSE", "playpause": "PAUSE",
    "on": "POWER_ON", "power on": "POWER_ON", "off": "POWER_OFF", "power off": "POWER_OFF",
    "yellow": "YELLOW", "dash": "NUM_DASH",
}
for _d in range(10):
    BUTTON_ALIASES[str(_d)] = f"NUM_{_d}"

CODE_BY_BUTTON = {name: code for code, name in BUTTONNAME_BY_CODE.items()}


def button_code(query: str) -> int | None:
    q = norm(query)
    alias = BUTTON_ALIASES.get(q)
    if alias:
        return CODE_BY_BUTTON[alias]
    up = q.upper().replace(" ", "_")
    return CODE_BY_BUTTON.get(up)


# ---------------------------------------------------------------- device commands

COMMAND_ALIASES: dict[str, list[str]] = {
    "up": ["navigate up", "up", "cursor up", "direction up", "arrow up", "dpad up"],
    "down": ["navigate down", "down", "cursor down", "direction down", "arrow down", "dpad down"],
    "left": ["navigate left", "left", "cursor left", "direction left", "arrow left", "dpad left"],
    "right": ["navigate right", "right", "cursor right", "direction right", "arrow right", "dpad right"],
    "ok": ["ok", "select", "enter", "confirm", "center"],
    "back": ["back", "return", "exit"],
    "home": ["home", "homepage", "home screen", "tv"],
    "menu": ["menu", "pop menu", "options"],
    "play": ["play", "play pause"],
    "pause": ["pause", "play pause"],
    "play pause": ["play pause", "play", "pause"],
    "power": ["power toggle", "power"],
    "power on": ["power on", "on"],
    "power off": ["power off", "off", "standby"],
    "vol up": ["volume up", "vol up"],
    "vol down": ["volume down", "vol down"],
    "mute": ["mute", "mute toggle"],
    "ch up": ["channel up", "page up"],
    "ch down": ["channel down", "page down"],
    "ffwd": ["forward", "fast forward", "skip forward"],
    "rew": ["reverse", "rewind", "skip backward"],
}
COMMAND_ALIASES["select"] = COMMAND_ALIASES["ok"]
COMMAND_ALIASES["enter"] = COMMAND_ALIASES["ok"]
COMMAND_ALIASES["volume up"] = COMMAND_ALIASES["vol up"]
COMMAND_ALIASES["volume down"] = COMMAND_ALIASES["vol down"]
COMMAND_ALIASES["fwd"] = COMMAND_ALIASES["ffwd"]
COMMAND_ALIASES["fast forward"] = COMMAND_ALIASES["ffwd"]
COMMAND_ALIASES["rewind"] = COMMAND_ALIASES["rew"]


def resolve_device_key(query: str | int, commands: Sequence[tuple[int, str]]) -> Key:
    """``commands`` is ``[(command_id, label)]`` for one device."""

    if isinstance(query, int) or str(query).strip().lstrip("#").isdigit():
        cid = int(str(query).strip().lstrip("#"))
        for i, label in commands:
            if i == cid:
                return Key(cid, label, "command")
        raise ResolveError(f"device has no command id {cid}", [f"{i}: {l}" for i, l in commands])
    q = norm(str(query).replace("_", " "))
    # Compare without spaces: vendors write "Navigate up", "Arrowup", "Volume_up".
    squash = lambda t: norm(t).replace(" ", "")  # noqa: E731
    by_norm: dict[str, tuple[int, str]] = {}
    for i, label in commands:
        by_norm.setdefault(squash(label), (i, label))
    if squash(q) in by_norm:
        i, label = by_norm[squash(q)]
        return Key(i, label, "command")
    for cand in COMMAND_ALIASES.get(q, COMMAND_ALIASES.get(q.replace(" ", ""), [])):
        if squash(cand) in by_norm:
            i, label = by_norm[squash(cand)]
            return Key(i, label, "command")
    obj = _match(str(query), [(label, (i, label)) for i, label in commands], "command")
    return Key(obj[0], obj[1], "command")


def resolve_activity_key(
    query: str | int,
    buttons: Sequence[tuple[int, str]],
    macros: Sequence[tuple[int, str]] = (),
) -> Key:
    """``buttons`` is ``[(button_code, name)]`` bound in the activity,
    ``macros`` is ``[(command_id, label)]``."""

    if isinstance(query, int) or str(query).strip().lower().startswith("0x") or str(query).strip().isdigit():
        code = int(str(query), 0)
        name = BUTTONNAME_BY_CODE.get(code, f"0x{code:02X}")
        return Key(code, name, "raw")
    q = str(query)
    if q.lower().startswith("macro:"):
        obj = _match(q.split(":", 1)[1], [(l, (i, l)) for i, l in macros], "macro")
        return Key(obj[0], obj[1], "macro")
    code = button_code(q)
    bound = {c for c, _ in buttons}
    if code is not None:
        if bound and code not in bound:
            raise ResolveError(
                f"button {BUTTONNAME_BY_CODE.get(code)} is not bound in this activity",
                [n for _, n in buttons] + [f"macro:{l}" for _, l in macros],
            )
        return Key(code, BUTTONNAME_BY_CODE.get(code, q), "button")
    try:
        obj = _match(q, [(l, (i, l)) for i, l in macros], "macro")
        return Key(obj[0], obj[1], "macro")
    except ResolveError:
        raise ResolveError(
            f"'{q}' is not a button or macro of this activity",
            [n for _, n in buttons] + [f"macro:{l}" for _, l in macros],
        ) from None
