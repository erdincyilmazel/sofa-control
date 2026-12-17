from sofa_control.sequence import parse, parse_duration


def ops(script):
    return [s.to_dict() for s in parse(script)]


def test_basic():
    assert ops("zidoo: home, down x3, ok") == [
        {"op": "press", "target": "zidoo", "key": "home", "line": 1},
        {"op": "press", "key": "down", "repeat": 3, "line": 1},
        {"op": "press", "key": "ok", "line": 1},
    ]


def test_wait_gap_start_stop_comments():
    s = parse('start "Watch Apple TV" --wait\n# comment\nwait 2s; gap 200ms\napple: menu*2  # trailing\nstop')
    assert [x.op for x in s] == ["start", "wait", "gap", "press", "stop"]
    assert s[0].target == "Watch Apple TV" and s[0].wait
    assert s[1].ms == 2000 and s[2].ms == 200
    assert s[3].repeat == 2 and s[3].target == "apple"


def test_quotes_and_macro_prefix():
    s = parse('"Hue Bridge(10.0.0.20)": "Navigate up"; macro:Lights x2')
    assert s[0].target == "Hue Bridge(10.0.0.20)" and s[0].key == "Navigate up"
    assert s[1].target is None and s[1].key == "macro:Lights" and s[1].repeat == 2


def test_durations():
    assert parse_duration("500ms") == 500
    assert parse_duration("1.5") == 1500
    assert parse_duration("2 s") == 2000
