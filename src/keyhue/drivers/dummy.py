"""In-memory driver for trying the GUI/CLI without hardware.

Enabled with ``KEYHUE_DRIVER=dummy``. Every call is printed to stderr.
"""

from __future__ import annotations

import sys
from typing import List, Optional

from .base import RGB, Driver
from .ite8291r3 import Ite8291r3Driver


class DummyDriver(Driver):
    name = "dummy"
    label = "Dummy keyboard (no hardware)"
    # mirror the ITE feature set so the GUI shows realistic options
    effects = Ite8291r3Driver.effects
    directions = Ite8291r3Driver.directions
    default_calibration = Ite8291r3Driver.default_calibration

    def __init__(self) -> None:
        self.log: List[tuple] = []

    @classmethod
    def probe(cls) -> List[str]:
        return [cls.label]

    @classmethod
    def open(cls) -> "DummyDriver":
        return cls()

    def describe(self) -> str:
        return self.label

    def _record(self, *entry) -> None:
        self.log.append(entry)
        print("keyhue[dummy]:", *entry, file=sys.stderr)

    def set_static(self, rgb: RGB, brightness: int) -> None:
        self._record("static", tuple(rgb), brightness)

    def set_effect(
        self,
        effect: str,
        brightness: int,
        speed: int,
        rgb: Optional[RGB],
        direction: str,
        reactive: bool,
    ) -> None:
        self.effect_spec(effect)
        self._record("effect", effect, brightness, speed, rgb, direction, reactive)

    def off(self) -> None:
        self._record("off")
