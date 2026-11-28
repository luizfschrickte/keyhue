"""Screen colour -> LED colour correction.

Colours in keyhue are what you see on screen (sRGB, gamma-encoded). Keyboard
LEDs are driven by PWM, so their light output is linear in the value sent, and
the three dies are not equally bright (green usually dominates). Sending screen
values unchanged makes yellow look green and orange look yellow.

Correction per channel::

    led = 255 * scale_channel * (screen / 255) ** gamma

``gamma`` (~2.2) converts gamma-encoded screen values to linear light;
``scale_*`` balances the dies. Each driver ships defaults, and a user can
calibrate by eye (GUI: Calibrate...), saved next to the state file.
"""

from __future__ import annotations

import json
import os
import tempfile
from dataclasses import asdict, dataclass, fields
from pathlib import Path
from typing import Optional, Tuple

RGB = Tuple[int, int, int]
MAX_FILE_BYTES = 4096
GAMMA_RANGE = (1.0, 3.0)
SCALE_RANGE = (0.05, 1.0)


@dataclass(frozen=True)
class Calibration:
    gamma: float = 1.0
    red: float = 1.0
    green: float = 1.0
    blue: float = 1.0

    def validated(self) -> "Calibration":
        def num(name, lo, hi):
            v = getattr(self, name)
            if isinstance(v, bool) or not isinstance(v, (int, float)):
                raise ValueError(f"{name} must be a number")
            if not lo <= v <= hi:
                raise ValueError(f"{name} must be between {lo} and {hi}")
            return float(v)

        return Calibration(
            gamma=num("gamma", *GAMMA_RANGE),
            red=num("red", *SCALE_RANGE),
            green=num("green", *SCALE_RANGE),
            blue=num("blue", *SCALE_RANGE),
        )

    def correct(self, rgb: RGB) -> RGB:
        scales = (self.red, self.green, self.blue)
        out = []
        for v, s in zip(rgb, scales):
            v = max(0, min(255, int(v)))
            out.append(max(0, min(255, round(255 * s * (v / 255) ** self.gamma))))
        return out[0], out[1], out[2]

    @classmethod
    def from_dict(cls, data: dict) -> "Calibration":
        if not isinstance(data, dict):
            raise ValueError("calibration file must contain a JSON object")
        known = {f.name for f in fields(cls)}
        return cls(**{k: v for k, v in data.items() if k in known}).validated()

    def to_dict(self) -> dict:
        return asdict(self)


def calibration_path(state_path: Path) -> Path:
    """Calibration lives next to the state file (same user, same directory)."""
    return state_path.with_name("calibration.json")


def load(path: Path) -> Optional[Calibration]:
    """Load a saved calibration; ``None`` if the file does not exist."""
    try:
        with open(path, "rb") as fh:
            raw = fh.read(MAX_FILE_BYTES + 1)
    except FileNotFoundError:
        return None
    if len(raw) > MAX_FILE_BYTES:
        raise ValueError(f"{path} is too large to be a keyhue calibration file")
    try:
        data = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ValueError(f"{path} is not valid JSON ({exc.__class__.__name__})") from exc
    return Calibration.from_dict(data)


def save(cal: Calibration, path: Path) -> None:
    cal = cal.validated()
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=".calibration-", suffix=".json", dir=str(path.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            json.dump({k: round(v, 3) for k, v in cal.to_dict().items()}, fh, indent=2)
            fh.write("\n")
        os.replace(tmp, path)
    except BaseException:
        try:
            os.unlink(tmp)
        except FileNotFoundError:
            pass
        raise


def remove(path: Path) -> None:
    try:
        path.unlink()
    except FileNotFoundError:
        pass
