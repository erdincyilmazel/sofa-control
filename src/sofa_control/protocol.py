"""Wire-level helpers: frame building, parsing and naming.

Frame: ``A5 5A <op_hi> <op_lo> <payload: op_hi bytes> <sum8>``. The high
byte of the opcode is the payload length, so a frame is ``5 + op_hi``
bytes. See docs/protocol.md.
"""

from __future__ import annotations

import re

from sofabaton.protocol_const import OPNAMES

SYNC = b"\xa5\x5a"


def sum8(data: bytes) -> int:
    return sum(data) & 0xFF


def build_frame(opcode: int, payload: bytes = b"") -> bytes:
    """Build a frame. The opcode's high byte must equal ``len(payload)``."""

    if not 0 <= opcode <= 0xFFFF:
        raise ValueError("opcode must be 0..0xFFFF")
    if (opcode >> 8) != len(payload):
        raise ValueError(
            f"opcode 0x{opcode:04X} implies a {opcode >> 8}-byte payload, got {len(payload)}"
        )
    head = SYNC + bytes([opcode >> 8, opcode & 0xFF]) + payload
    return head + bytes([sum8(head)])


def opcode_for(family: int, payload: bytes) -> int:
    """Combine an opcode family (low byte) with the payload length."""

    return (len(payload) << 8) | (family & 0xFF)


def op_name(opcode: int) -> str:
    name = OPNAMES.get(opcode)
    if name:
        return name
    fam = OPNAMES_BY_FAMILY.get(opcode & 0xFF)
    return f"{fam}?" if fam else f"OP_{opcode:04X}"


# Best-effort family names: the low byte identifies a request/reply family.
OPNAMES_BY_FAMILY: dict[int, str] = {}
for _op, _name in OPNAMES.items():
    OPNAMES_BY_FAMILY.setdefault(_op & 0xFF, _name)


def parse_hex(text: str) -> bytes:
    """Accept '0a ff', '0aff', '0x0a,0xff' etc."""

    tokens = text.replace(",", " ").split()
    cleaned = "".join(t[2:] if t.lower().startswith("0x") else t for t in tokens)
    return bytes.fromhex(cleaned)


def parse_int(text: str | int) -> int:
    if isinstance(text, int):
        return text
    t = text.strip().lower()
    return int(t, 16) if t.startswith("0x") else int(t)


def printable(payload: bytes) -> str:
    """ASCII view; also collapses UTF-16BE text (the hub's name encoding)."""

    return "".join(chr(c) if 32 <= c < 127 else "." for c in payload)


def utf16_strings(payload: bytes, min_len: int = 3) -> list[str]:
    """Pull UTF-16BE ASCII-range strings out of a payload (the hub stores names so)."""

    found: list[str] = []
    for start in (0, 1):
        cur: list[str] = []
        for i in range(start, len(payload) - 1, 2):
            hi, lo = payload[i], payload[i + 1]
            if hi == 0 and 32 <= lo < 127:
                cur.append(chr(lo))
                continue
            if len(cur) >= min_len:
                found.append("".join(cur))
            cur = []
        if len(cur) >= min_len:
            found.append("".join(cur))
    return list(dict.fromkeys(found))


def text_strings(payload: bytes, min_len: int = 4) -> list[str]:
    """Readable strings in a payload: ASCII/UTF-8 runs and UTF-16BE runs."""

    found = [m.decode() for m in re.findall(rb"[\x20-\x7e]{%d,}" % min_len, payload)]
    found += utf16_strings(payload, min_len)
    return list(dict.fromkeys(s.strip() for s in found if s.strip()))


# Opcodes we know only read. Raw sends of anything else need an explicit
# unsafe flag because unknown opcodes may write configuration.
READ_ONLY_OPCODES: set[int] = {
    0x0001,  # REQ_BANNER
    0x000A,  # REQ_DEVICES
    0x003A,  # REQ_ACTIVITIES
    0x023C,  # REQ_BUTTONS [act, 0xFF]
    0x025C,  # REQ_COMMANDS [dev, cmd|0xFF]
    0x024D,  # REQ_MACRO_LABELS [act, 0xFF]
    0x0058,  # REQ_VERSION
    0x0140,  # REQ_IDLE_BEHAVIOR [dev]
    0x0148,  # REQ_ACTIVITY_INPUTS
    0x012E,  # X2_REMOTE_LIST [0x00]
    0x020C,  # IR dump [dev, cmd|0xFF]
}
