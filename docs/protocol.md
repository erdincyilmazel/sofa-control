# Sofabaton hub protocol: working notes

Reverse-engineered by the community, mainly
[m3tac0de/home-assistant-sofabaton-x1s](https://github.com/m3tac0de/home-assistant-sofabaton-x1s)
(MIT; detailed docs in its `docs/protocol/`). This page is the short
version plus what we confirm on our own hub. **Read this first when porting
to Swift for the iOS app.**

## Reference hub

Findings below were confirmed on an X2 running firmware 9. It advertises mDNS
service `_sofabaton_hub._udp`, instance `X1-HUB-<last 6 MAC hex>`, TXT
`MAC NAME=X2 HUB AVER=9 NO=<batch> HVER=3` (HVER 1 = X1, 2 = X1S, 3 = X2).

## Connection

The hub listens on **no TCP ports**. A client:

1. sends `CALL_ME` over **UDP to hub:8102**: frame `0x0CC3`, payload
   `00×6 | client IPv4 (4 bytes) | client TCP port (2 bytes, BE)`;
2. listens on that TCP port; the hub **connects back** (we use 8200);
3. talks frames over that TCP stream.

The hub serves **one client at a time**. While the official app holds it, the
hub stops advertising. The daemon also advertises itself as a hub
(`_x1hub._udp`) so the official app can connect *through* it. In that case
the daemon is in "observe" mode and cannot send.

## Frames

```
A5 5A  <op_hi> <op_lo>  <payload: op_hi bytes>  <sum8 of all previous bytes>
```

The opcode's high byte **is** the payload length, so a frame is `5 + op_hi`
bytes. The low byte is the request/reply *family*. `sofa raw --family 0xNN
<hex>` derives the opcode from the payload.

## Confirmed on our hub

| Opcode | Dir | Meaning | Reply |
| --- | --- | --- | --- |
| `0x0001` | → | banner | `0x1502`: MAC, production batch, fw, hub name |
| `0x003A` | → | list activities | `0xD53B` rows (213 B; UTF-16BE names) |
| `0x000A` | → | list devices | `0xD50B` rows |
| `0x0058` | → | version | `0x0359` WIFI_FW `01 02 12` |
| `0x012E [00]` | → | X2 remote list | `0x332F` row incl. `"Remote 1"` |
| `0x0140 [dev]` | → | idle behaviour | `0x0242 [dev, mode]` |
| `0x023F [id, key]` | → | press: activity id + button code, or device id + command id | status ack |

Everything else the library knows is in
`sofabaton/protocol_const.py` in the `sofabaton-x` package (`OPNAMES`).
`sofa decode` labels known opcodes and flags unknown ones as `OP_xxxx`.
