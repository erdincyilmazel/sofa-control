import pytest

from sofa_control.protocol import build_frame, opcode_for, parse_hex, text_strings


def test_frames():
    assert build_frame(0x0001).hex() == "a55a000100"
    assert build_frame(0x023F, bytes([3, 38])).hex() == "a55a023f0326" + format((0xA5 + 0x5A + 2 + 0x3F + 3 + 38) & 0xFF, "02x")
    with pytest.raises(ValueError):
        build_frame(0x0999)
    assert opcode_for(0x2E, b"\x00") == 0x012E


def test_text():
    assert parse_hex("0x0a, ff 01") == b"\x0a\xff\x01"
    assert "Remote 1" in text_strings(bytes.fromhex("000b1252656d6f7465203100000000"))
    assert "Watch" in text_strings("Watch".encode("utf-16-be"))
