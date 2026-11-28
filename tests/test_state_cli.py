import json

import pytest

from keyhue import cli
from keyhue import state as st


def test_parse_color():
    assert st.parse_color("teal") == "#00ffcc"
    assert st.parse_color("yellow") == "#ffff00"
    assert st.parse_color("ABCDEF") == "#abcdef"
    assert st.parse_color("#00Ffcc") == "#00ffcc"
    with pytest.raises(ValueError):
        st.parse_color("#12345")
    assert st.hex_to_rgb("#0a0b0c") == (10, 11, 12)


@pytest.mark.parametrize("bad", [
    {"mode": "disco"},
    {"brightness": 101},
    {"brightness": "50"},
    {"speed": 0},
    {"color": "nope"},
    {"effect": "../../etc"},
    {"reactive": "yes"},
])
def test_state_validation_rejects(bad):
    with pytest.raises(ValueError):
        st.State.from_dict(bad)


def test_state_roundtrip_and_unknown_keys(tmp_path):
    path = tmp_path / "sub" / "state.json"
    s = st.State(mode="effect", effect="wave", color="#123456", brightness=40, speed=7, direction="left")
    st.save(s, path)
    data = json.loads(path.read_text())
    data["future_field"] = 1
    path.write_text(json.dumps(data))
    assert st.load(path) == s
    assert st.load(tmp_path / "missing.json") is None


def test_state_rejects_huge_and_invalid(tmp_path):
    p = tmp_path / "s.json"
    p.write_text("x" * (st.MAX_STATE_BYTES + 1))
    with pytest.raises(ValueError):
        st.load(p)
    p.write_text("{not json")
    with pytest.raises(ValueError):
        st.load(p)


@pytest.fixture
def dummy(monkeypatch, tmp_path):
    monkeypatch.setenv("KEYHUE_DRIVER", "dummy")
    return tmp_path / "state.json"


def test_cli_static_saves_and_apply(dummy, capsys):
    assert cli.main(["--state", str(dummy), "static", "teal", "-b", "70"]) == 0
    saved = st.load(dummy)
    assert (saved.mode, saved.color, saved.brightness) == ("static", "#00ffcc", 70)
    assert cli.main(["--state", str(dummy), "apply"]) == 0
    assert "static #00ffcc at 70%" in capsys.readouterr().out


def test_cli_effect_keeps_previous_fields(dummy):
    cli.main(["--state", str(dummy), "static", "#ff0000", "-b", "30"])
    cli.main(["--state", str(dummy), "effect", "ripple", "--speed", "8", "--reactive"])
    s = st.load(dummy)
    assert (s.mode, s.effect, s.speed, s.reactive, s.color, s.brightness) == (
        "effect", "ripple", 8, True, "#ff0000", 30)
    cli.main(["--state", str(dummy), "effect", "ripple", "--random", "--no-reactive"])
    s = st.load(dummy)
    assert s.random_color and not s.reactive


def test_cli_no_save(dummy):
    cli.main(["--state", str(dummy), "off", "--no-save"])
    assert st.load(dummy) is None


def test_cli_apply_without_state_is_noop(dummy, capsys):
    assert cli.main(["--state", str(dummy), "apply"]) == 0
    assert "nothing to do" in capsys.readouterr().out


def test_cli_bad_driver_reports_error(monkeypatch, tmp_path, capsys):
    monkeypatch.setenv("KEYHUE_DRIVER", "nope")
    assert cli.main(["--state", str(tmp_path / "s.json"), "off"]) == 1
    assert "unknown KEYHUE_DRIVER" in capsys.readouterr().err


def test_default_path_for_user(monkeypatch):
    import pwd
    me = pwd.getpwuid(__import__("os").getuid())
    assert st.default_path(me.pw_name) == __import__("pathlib").Path(me.pw_dir) / ".config/keyhue/state.json"
    with pytest.raises(ValueError):
        st.default_path("no-such-user-xyz")
