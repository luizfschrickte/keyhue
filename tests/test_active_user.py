import subprocess

from keyhue import cli
from keyhue import state as st

SESSIONS = {
    "2": "Name=gdm\nActive=no\nSeat=seat0\nClass=greeter\nRemote=no\n",
    "5": "Name=bob\nActive=yes\nSeat=\nClass=user\nRemote=yes\n",
    "7": "Name=alice\nActive=yes\nSeat=seat0\nClass=user\nRemote=no\n",
}


def fake_run(sessions):
    def run(cmd, **kw):
        if cmd[:2] == ["loginctl", "list-sessions"]:
            out = "".join(f"{sid} 1000 x seat0 tty2\n" for sid in sessions)
        else:
            out = sessions[cmd[2]]
        return subprocess.CompletedProcess(cmd, 0, stdout=out, stderr="")
    return run


def test_picks_active_local_seat0_user():
    assert st.active_seat_user(run=fake_run(SESSIONS)) == "alice"


def test_none_at_login_screen_or_remote_only():
    only = {k: SESSIONS[k] for k in ("2", "5")}
    assert st.active_seat_user(run=fake_run(only)) is None


def test_none_without_logind():
    def boom(cmd, **kw):
        raise FileNotFoundError("loginctl")
    assert st.active_seat_user(run=boom) is None


def test_cli_apply_active_user_noop_when_nobody(monkeypatch, capsys):
    monkeypatch.setenv("KEYHUE_DRIVER", "dummy")
    monkeypatch.setattr(st, "active_seat_user", lambda: None)
    assert cli.main(["apply", "--active-user"]) == 0
    assert "no active local session" in capsys.readouterr().out
