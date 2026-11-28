"""ITE 8291 rev 0.03 RGB keyboard controller (USB 048d:6004/6006/600b/ce00).

Found in Tongfang barebones sold as Avell, XMG, Eluktronics, PCSpecialist and
others. The wire protocol comes from the ``ite8291r3-ctl`` project
(https://github.com/pobrn/ite8291r3-ctl, GPL-2.0-only), bundled unmodified in
``keyhue._vendor``; this module only maps keyhue's normalised parameters onto it.
"""

from __future__ import annotations

import errno
from typing import List, Optional

from ..color import Calibration
from .base import RGB, Driver, DriverError, EffectSpec

# Hardware brightness is 0..50.
HW_BRIGHTNESS_MAX = 50
# Hardware speed: 1 = fastest .. 10 = slowest (11 freezes the animation).
HW_SPEED_FASTEST, HW_SPEED_SLOWEST = 1, 10
# Palette slot used to give colour-capable effects an arbitrary RGB colour.
CUSTOM_PALETTE_SLOT = 1
HW_COLOR_RANDOM = 8

_EFFECTS = (
    EffectSpec("breathing", "Breathing", speed=True, color=True),
    EffectSpec("wave", "Wave", speed=True, direction=True),
    EffectSpec("rainbow", "Rainbow"),
    EffectSpec("marquee", "Marquee", speed=True),
    EffectSpec("raindrop", "Raindrop", speed=True, color=True),
    EffectSpec("aurora", "Aurora", speed=True, color=True, reactive=True),
    EffectSpec("ripple", "Ripple", speed=True, color=True, reactive=True),
    EffectSpec("random", "Random", speed=True, color=True, reactive=True),
    EffectSpec("fireworks", "Fireworks", speed=True, color=True, reactive=True),
)


def _lib():
    try:
        from .._vendor import ite8291r3 as lib
    except ImportError as exc:  # pragma: no cover - depends on environment
        raise DriverError(
            "the 'pyusb' Python package is required for ITE 8291 keyboards "
            f"(Debian/Ubuntu: python3-usb) ({exc})"
        ) from exc
    return lib


def _hw_brightness(pct: int) -> int:
    pct = max(0, min(100, int(pct)))
    return round(pct * HW_BRIGHTNESS_MAX / 100)


def _hw_speed(speed: int) -> int:
    # user scale: 1 = slowest .. 10 = fastest
    speed = max(1, min(10, int(speed)))
    return HW_SPEED_SLOWEST + HW_SPEED_FASTEST - speed


def _explain_usb_error(exc: Exception) -> DriverError:
    code = getattr(exc, "errno", None) or getattr(exc, "backend_error_code", None)
    if code in (errno.EACCES, errno.EPERM, -3):  # -3 = LIBUSB_ERROR_ACCESS
        return DriverError(
            "permission denied opening the keyboard controller. Install the udev "
            "rule (70-keyhue.rules), then log out and back in, or run as root."
        )
    if code in (errno.EBUSY, -6):  # -6 = LIBUSB_ERROR_BUSY
        return DriverError(
            "the keyboard controller is busy: a kernel driver (hid-ite8291r3 or "
            "tuxedo-drivers) or another tool has claimed it."
        )
    return DriverError(f"USB error talking to the keyboard controller: {exc}")


class Ite8291r3Driver(Driver):
    name = "ite8291r3"
    label = "ITE 8291 rev 0.03"
    effects = _EFFECTS
    directions = ("right", "left", "up", "down")
    # Derived from aucc's hand-tuned colours on this controller: its "yellow"
    # #ff7700 and "orange" #ff1c00 fit green scale ~0.47 with gamma ~2.2.
    # Blue is uncalibrated; users can adjust it with Calibrate...
    default_calibration = Calibration(gamma=2.2, red=1.0, green=0.47, blue=1.0)

    def __init__(self, dev, description: str = "") -> None:
        self._dev = dev
        self._description = description or self.label

    # -- discovery ---------------------------------------------------------
    @classmethod
    def probe(cls) -> List[str]:
        lib = _lib()
        try:
            found = list(lib.get_all())
        except Exception as exc:  # backend missing, etc.
            raise DriverError(f"cannot enumerate USB devices: {exc}") from exc
        return [
            f"{cls.label} (USB {d.idVendor:04x}:{d.idProduct:04x}, bus {d.bus} addr {d.address})"
            for d in found
        ]

    @classmethod
    def open(cls) -> "Ite8291r3Driver":
        lib = _lib()
        found = cls.probe()
        if not found:
            raise DriverError("no ITE 8291 rev 0.03 keyboard controller found")
        try:
            dev = lib.get(None, None)
        except FileNotFoundError as exc:
            raise DriverError("no ITE 8291 rev 0.03 keyboard controller found") from exc
        except Exception as exc:
            raise _explain_usb_error(exc) from exc
        return cls(dev, found[0])

    # -- operations --------------------------------------------------------
    def describe(self) -> str:
        return self._description

    def _call(self, fn, *args, **kwargs):
        try:
            return fn(*args, **kwargs)
        except DriverError:
            raise
        except Exception as exc:
            raise _explain_usb_error(exc) from exc

    def set_static(self, rgb: RGB, brightness: int) -> None:
        self._call(self._dev.set_color, tuple(rgb), brightness=_hw_brightness(brightness))

    def set_effect(
        self,
        effect: str,
        brightness: int,
        speed: int,
        rgb: Optional[RGB],
        direction: str,
        reactive: bool,
    ) -> None:
        spec = self.effect_spec(effect)
        lib = _lib()
        kwargs = {"brightness": _hw_brightness(brightness)}
        if spec.speed:
            kwargs["speed"] = _hw_speed(speed)
        if spec.color:
            if rgb is None:
                kwargs["color"] = HW_COLOR_RANDOM
            else:
                self._call(self._dev.set_palette_color, CUSTOM_PALETTE_SLOT, tuple(rgb))
                kwargs["color"] = CUSTOM_PALETTE_SLOT
        if spec.direction:
            if direction not in lib.directions or direction == "none":
                raise DriverError(f"direction must be one of: {', '.join(self.directions)}")
            kwargs["direction"] = lib.directions[direction]
        if spec.reactive:
            kwargs["reactive"] = 1 if reactive else 0
        data = lib.effects[spec.name](**kwargs)
        self._call(self._dev.set_effect, data)

    def off(self) -> None:
        self._call(self._dev.turn_off)

    def close(self) -> None:
        """Release the USB interface so other processes (e.g. the restore
        service on resume) can use the device. pyusb reopens it lazily."""
        try:
            import usb.util

            usb.util.dispose_resources(self._dev.usb_dev)
        except Exception:
            pass
