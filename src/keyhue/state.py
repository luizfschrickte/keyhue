"""Saved lighting state (~/.config/keyhue/state.json) and how to apply it."""

from __future__ import annotations

import json
import os
import pwd
import re
import subprocess
import tempfile
from dataclasses import asdict, dataclass, fields
from pathlib import Path
from typing import Optional

from .color import Calibration
from .drivers.base import RGB, Driver, DriverError

MODES = ("static", "effect", "off")
MAX_STATE_BYTES = 64 * 1024

# Screen colours (sRGB). The driver's calibration converts them for the LEDs.
NAMED_COLORS = {
    "red": "#ff0000",
    "orange": "#ff8000",
    "yellow": "#ffff00",
    "green": "#00ff00",
    "teal": "#00ffcc",
    "cyan": "#00ffff",
    "blue": "#0000ff",
    "purple": "#8000ff",
    "magenta": "#ff00ff",
    "pink": "#ff4080",
    "white": "#ffffff",
}

_HEX = re.compile(r"^#?([0-9a-fA-F]{6})$")


def parse_color(value: str) -> str:
    """Normalise ``#rrggbb``, ``rrggbb`` or a colour name to ``#rrggbb``."""
    value = value.strip()
    if value.lower() in NAMED_COLORS:
        return NAMED_COLORS[value.lower()]
    m = _HEX.match(value)
    if not m:
        raise ValueError(
            f"invalid colour {value!r}: use #rrggbb or one of {', '.join(NAMED_COLORS)}"
        )
    return "#" + m.group(1).lower()


def hex_to_rgb(value: str) -> RGB:
    h = parse_color(value)[1:]
    return int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)


@dataclass
class State:
    mode: str = "static"
    color: str = "#00ffcc"
    brightness: int = 60  # percent
    effect: str = "wave"
    speed: int = 5  # 1 = slowest .. 10 = fastest
    direction: str = "right"
    reactive: bool = False
    random_color: bool = False

    def validated(self) -> "State":
        """Return a normalised copy or raise ValueError."""
        if self.mode not in MODES:
            raise ValueError(f"mode must be one of {MODES}")
        if not isinstance(self.brightness, int) or not 0 <= self.brightness <= 100:
            raise ValueError("brightness must be an integer 0-100")
        if not isinstance(self.speed, int) or not 1 <= self.speed <= 10:
            raise ValueError("speed must be an integer 1-10")
        for name in ("effect", "direction"):
            v = getattr(self, name)
            if not isinstance(v, str) or not re.fullmatch(r"[a-z]{1,32}", v):
                raise ValueError(f"{name} must be a short lowercase word")
        for name in ("reactive", "random_color"):
            if not isinstance(getattr(self, name), bool):
                raise ValueError(f"{name} must be true or false")
        return State(**{**asdict(self), "color": parse_color(self.color)})

    @classmethod
    def from_dict(cls, data: dict) -> "State":
        if not isinstance(data, dict):
            raise ValueError("state file must contain a JSON object")
        known = {f.name for f in fields(cls)}
        return cls(**{k: v for k, v in data.items() if k in known}).validated()

    def to_dict(self) -> dict:
        return asdict(self)


# -- locations ---------------------------------------------------------------

def default_path(user: Optional[str] = None) -> Path:
    """State file for the current user, or for ``user`` (used by the root service).

    For another user XDG_CONFIG_HOME is not knowable, so ~/.config is assumed.
    """
    if user:
        try:
            home = Path(pwd.getpwnam(user).pw_dir)
        except KeyError as exc:
            raise ValueError(f"unknown user {user!r}") from exc
        return home / ".config" / "keyhue" / "state.json"
    base = os.environ.get("XDG_CONFIG_HOME") or str(Path.home() / ".config")
    return Path(base) / "keyhue" / "state.json"


def _parse_props(text: str) -> dict:
    props = {}
    for line in text.splitlines():
        key, sep, value = line.partition("=")
        if sep:
            props[key.strip()] = value.strip()
    return props


def active_seat_user(seat: str = "seat0", run=subprocess.run) -> Optional[str]:
    """Name of the user whose local graphical session is active on ``seat``.

    Used by the resume service so the package needs no per-user setup. Returns
    ``None`` when nobody is logged in locally (e.g. at the login screen) or when
    systemd-logind is unavailable.
    """
    try:
        out = run(["loginctl", "list-sessions", "--no-legend"],
                  capture_output=True, text=True, timeout=5, check=True).stdout
    except (OSError, subprocess.SubprocessError):
        return None
    for line in out.splitlines():
        fields = line.split()
        if not fields:
            continue
        try:
            props = _parse_props(run(
                ["loginctl", "show-session", fields[0],
                 "-p", "Name", "-p", "Active", "-p", "Seat", "-p", "Class", "-p", "Remote"],
                capture_output=True, text=True, timeout=5, check=True).stdout)
        except (OSError, subprocess.SubprocessError):
            continue
        if (props.get("Active") == "yes" and props.get("Seat") == seat
                and props.get("Class") == "user" and props.get("Remote") != "yes"
                and props.get("Name")):
            return props["Name"]
    return None


def load(path: Path) -> Optional[State]:
    """Load state; ``None`` if the file does not exist."""
    try:
        with open(path, "rb") as fh:
            raw = fh.read(MAX_STATE_BYTES + 1)
    except FileNotFoundError:
        return None
    if len(raw) > MAX_STATE_BYTES:
        raise ValueError(f"{path} is too large to be a keyhue state file")
    try:
        data = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ValueError(f"{path} is not valid JSON ({exc.__class__.__name__})") from exc
    return State.from_dict(data)


def save(state: State, path: Path) -> None:
    """Atomically write the state file."""
    state = state.validated()
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=".state-", suffix=".json", dir=str(path.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            json.dump(state.to_dict(), fh, indent=2)
            fh.write("\n")
        os.replace(tmp, path)
    except BaseException:
        try:
            os.unlink(tmp)
        except FileNotFoundError:
            pass
        raise


# -- applying ----------------------------------------------------------------

def apply(driver: Driver, state: State, calibration: Optional[Calibration] = None) -> None:
    """Send ``state`` to the device. Colours are corrected with ``calibration``
    (the user's, if saved) or the driver's default."""
    state = state.validated()
    cal = calibration or driver.default_calibration
    if state.mode == "off":
        driver.off()
    elif state.mode == "static":
        driver.set_static(cal.correct(hex_to_rgb(state.color)), state.brightness)
    else:
        spec = driver.effect_spec(state.effect)
        rgb = None if (state.random_color or not spec.color) else cal.correct(hex_to_rgb(state.color))
        driver.set_effect(
            state.effect,
            state.brightness,
            state.speed,
            rgb,
            state.direction,
            state.reactive,
        )


def summary(state: State) -> str:
    if state.mode == "off":
        return "off"
    if state.mode == "static":
        return f"static {state.color} at {state.brightness}%"
    colour = "random colour" if state.random_color else state.color
    return f"effect {state.effect} ({colour}, speed {state.speed}) at {state.brightness}%"


__all__ = [
    "State",
    "MODES",
    "NAMED_COLORS",
    "parse_color",
    "hex_to_rgb",
    "default_path",
    "load",
    "save",
    "apply",
    "summary",
    "DriverError",
]
