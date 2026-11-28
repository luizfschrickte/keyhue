"""Driver interface.

A driver turns a normalised request (RGB tuple, brightness in percent, effect
name and parameters) into whatever its hardware needs. Adding support for a new
controller means adding one module that subclasses :class:`Driver` and listing
it in :data:`keyhue.drivers.DRIVERS`.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass
from typing import List, Optional, Tuple

from ..color import Calibration

RGB = Tuple[int, int, int]


class DriverError(RuntimeError):
    """A device problem the user can act on (shown verbatim in CLI and GUI)."""


@dataclass(frozen=True)
class EffectSpec:
    """Describes one hardware effect and which parameters it understands."""

    name: str
    label: str
    speed: bool = False
    color: bool = False
    direction: bool = False
    reactive: bool = False


class Driver(ABC):
    #: short id used on the command line and in logs
    name: str = ""
    #: human readable description of the hardware family
    label: str = ""
    effects: Tuple[EffectSpec, ...] = ()
    directions: Tuple[str, ...] = ()
    #: speed range exposed to users, 1 = slowest
    speed_range: Tuple[int, int] = (1, 10)
    #: screen -> LED colour correction used when the user has not calibrated
    default_calibration: Calibration = Calibration()

    # -- discovery ---------------------------------------------------------
    @classmethod
    @abstractmethod
    def probe(cls) -> List[str]:
        """Return a description for each matching device present (no I/O to it)."""

    @classmethod
    @abstractmethod
    def open(cls) -> "Driver":
        """Open the first matching device or raise :class:`DriverError`."""

    # -- operations --------------------------------------------------------
    @abstractmethod
    def describe(self) -> str:
        """One-line description of the opened device."""

    @abstractmethod
    def set_static(self, rgb: RGB, brightness: int) -> None:
        """Whole keyboard one colour. ``brightness`` is 0-100.

        ``rgb`` is already LED-corrected (see :mod:`keyhue.color`)."""

    @abstractmethod
    def set_effect(
        self,
        effect: str,
        brightness: int,
        speed: int,
        rgb: Optional[RGB],
        direction: str,
        reactive: bool,
    ) -> None:
        """Start a built-in effect. ``rgb=None`` means the effect's random colour mode.

        Parameters the effect does not support are ignored.
        """

    @abstractmethod
    def off(self) -> None:
        """Turn the backlight off."""

    def close(self) -> None:  # pragma: no cover - optional
        pass

    # -- helpers -----------------------------------------------------------
    def effect_spec(self, name: str) -> EffectSpec:
        for spec in self.effects:
            if spec.name == name:
                return spec
        raise DriverError(
            f"effect {name!r} is not supported by {self.label}; "
            f"choose one of: {', '.join(e.name for e in self.effects)}"
        )
