import pytest

from sofa_control.resolve import (
    Entity, ResolveError, resolve_activity_key, resolve_device_key, resolve_entity,
)

ACTS = [Entity("activity", 101, "Watch Blu-Ray"), Entity("activity", 102, "Watch Zidoo"),
        Entity("activity", 103, "Watch Apple TV"), Entity("activity", 104, "PC")]
DEVS = [Entity("device", 3, "ZIDOO"), Entity("device", 6, "Apple"), Entity("device", 2, "NAD")]
CMDS = [(26, "Back"), (31, "Home"), (34, "Navigate down"), (38, "Ok"), (43, "Volume up"), (1, "Power toggle")]


def test_entities():
    assert resolve_entity("zidoo", ACTS, DEVS).id == 3  # device wins over "Watch Zidoo"
    assert resolve_entity("watch zidoo", ACTS, DEVS).id == 102
    assert resolve_entity("apple tv", ACTS, DEVS).id == 103
    assert resolve_entity("activity:zidoo", ACTS, DEVS).id == 102
    assert resolve_entity("101", ACTS, DEVS).id == 101
    with pytest.raises(ResolveError):
        resolve_entity("watch", ACTS, DEVS)


def test_device_keys():
    assert resolve_device_key("down", CMDS).code == 34
    assert resolve_device_key("select", CMDS).code == 38
    assert resolve_device_key("vol_up", CMDS).code == 43
    assert resolve_device_key("Navigate down", CMDS).code == 34
    assert resolve_device_key(31, CMDS).label == "Home"
    assert resolve_device_key("power", CMDS).code == 1
    with pytest.raises(ResolveError):
        resolve_device_key("subtitle", CMDS)


def test_activity_keys():
    buttons = [(176, "OK"), (178, "DOWN"), (182, "VOL_UP")]
    macros = [(5, "Lights dim")]
    assert resolve_activity_key("ok", buttons).code == 176
    assert resolve_activity_key("volume up", buttons).code == 182
    assert resolve_activity_key("lights", buttons, macros).source == "macro"
    assert resolve_activity_key("0xB0", buttons).code == 176
    with pytest.raises(ResolveError):
        resolve_activity_key("menu", buttons)


APPLE = [(12, "Play"), (13, "Pause"), (32, "Play/pause"), (36, "Volume_up"), (37, "Menu"),
         (38, "Homepage"), (39, "Back"), (40, "Arrowdown"), (42, "Ok"), (44, "Arrowup"), (29, "Pageup")]


def test_apple_style_labels():
    assert resolve_device_key("up", APPLE).code == 44
    assert resolve_device_key("down", APPLE).code == 40
    assert resolve_device_key("home", APPLE).code == 38
    assert resolve_device_key("select", APPLE).code == 42
    assert resolve_device_key("vol up", APPLE).code == 36
    assert resolve_device_key("play pause", APPLE).code == 32
    assert resolve_device_key("play", APPLE).code == 12
    assert resolve_device_key("ch up", APPLE).code == 29
