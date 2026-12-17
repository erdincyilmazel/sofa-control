"""A tiny script language for key sequences.

Examples::

    zidoo: home, down x3, ok
    wait 2s
    apple: menu; select*2; wait 500ms; "Navigate up"
    start "watch apple tv" --wait
    stop

Rules:

* Steps are separated by commas, semicolons or newlines. ``#`` starts a comment.
* ``<target>: <key>`` switches the current target, then presses ``key``.
  A bare ``<key>`` presses on the current target.
* ``<key> xN`` or ``<key>*N`` repeats a press N times.
* ``wait 500ms`` / ``wait 2s`` / ``wait 1.5`` (seconds) pauses.
* ``gap 200ms`` changes the pause inserted between presses.
* ``start <activity>`` / ``stop [<activity>]`` switch activities; add
  ``--wait`` to block until the hub reports the change.
* Quote names that contain ``,`` ``;`` or ``:`` with double quotes.
"""

from __future__ import annotations

import re
from dataclasses import asdict, dataclass
from typing import Any


class SequenceError(ValueError):
    pass


@dataclass
class Step:
    op: str  # press | wait | gap | start | stop
    target: str | None = None
    key: str | None = None
    repeat: int = 1
    ms: int | None = None
    wait: bool = False
    line: int = 0

    def to_dict(self) -> dict[str, Any]:
        return {k: v for k, v in asdict(self).items() if v not in (None, False) and not (k == "repeat" and v == 1)}


_DUR = re.compile(r"^(\d+(?:\.\d+)?)\s*(ms|s|sec|secs|seconds?)?$", re.I)
_REPEAT = re.compile(r"^(.*?)\s*(?:\*|\bx)\s*(\d+)$", re.I)


def parse_duration(text: str) -> int:
    m = _DUR.match(text.strip())
    if not m:
        raise SequenceError(f"bad duration '{text}' (use 500ms, 2s or 1.5)")
    value, unit = float(m.group(1)), (m.group(2) or "s").lower()
    return int(value if unit == "ms" else value * 1000)


def _split(script: str) -> list[tuple[int, str]]:
    """Split on , ; newline outside double quotes; strip comments."""

    out: list[tuple[int, str]] = []
    cur, quoted, line = [], False, 1
    for ch in script + "\n":
        if ch == '"':
            quoted = not quoted
            cur.append(ch)
        elif ch == "#" and not quoted:
            quoted = None  # comment until newline
        elif ch == "\n":
            if quoted is True:
                raise SequenceError(f"line {line}: unterminated quote")
            quoted = False
            out.append((line, "".join(cur)))
            cur = []
            line += 1
        elif quoted is None:
            continue
        elif ch in ",;" and not quoted:
            out.append((line, "".join(cur)))
            cur = []
        else:
            cur.append(ch)
    return [(ln, s.strip()) for ln, s in out if s.strip()]


def _unquote(s: str) -> str:
    s = s.strip()
    return s[1:-1] if len(s) >= 2 and s[0] == s[-1] == '"' else s


def _split_target(chunk: str) -> tuple[str | None, str]:
    """'zidoo: ok' -> ('zidoo', 'ok'); respects quotes."""

    quoted = False
    for i, ch in enumerate(chunk):
        if ch == '"':
            quoted = not quoted
        elif ch == ":" and not quoted:
            head = chunk[:i].strip()
            if head.lower() in ("macro", "activity", "device"):
                continue  # resolver prefixes, not a target switch
            return _unquote(head), chunk[i + 1 :].strip()
    return None, chunk


def parse(script: str) -> list[Step]:
    steps: list[Step] = []
    for line, chunk in _split(script):
        word, _, rest = chunk.partition(" ")
        word = word.lower()
        if word in ("wait", "sleep", "pause") and rest and _DUR.match(rest.strip()):
            steps.append(Step("wait", ms=parse_duration(rest), line=line))
            continue
        if word == "gap":
            steps.append(Step("gap", ms=parse_duration(rest), line=line))
            continue
        if word in ("start", "stop"):
            wait = "--wait" in rest
            name = _unquote(rest.replace("--wait", "").strip()) or None
            if word == "start" and not name:
                raise SequenceError(f"line {line}: start needs an activity")
            steps.append(Step(word, target=name, wait=wait, line=line))
            continue
        target, keypart = _split_target(chunk)
        if not keypart:
            if target is None:
                raise SequenceError(f"line {line}: empty step")
            steps.append(Step("target", target=target, line=line))
            continue
        repeat = 1
        m = _REPEAT.match(keypart)
        if m:
            keypart, repeat = m.group(1), int(m.group(2))
        if repeat < 1 or repeat > 100:
            raise SequenceError(f"line {line}: repeat must be 1..100")
        steps.append(Step("press", target=target, key=_unquote(keypart), repeat=repeat, line=line))
    return steps


def from_json(items: list[dict[str, Any]]) -> list[Step]:
    steps = []
    for i, it in enumerate(items):
        if not isinstance(it, dict) or "op" not in it:
            raise SequenceError(f"step {i}: need an object with 'op'")
        allowed = {f for f in Step.__dataclass_fields__}
        steps.append(Step(**{k: v for k, v in it.items() if k in allowed}))
    return steps
