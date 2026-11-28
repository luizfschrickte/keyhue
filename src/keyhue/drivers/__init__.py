"""Driver registry and device discovery."""

from __future__ import annotations

import os
import time
from typing import List, Optional, Tuple, Type

from .base import Driver, DriverError, EffectSpec
from .dummy import DummyDriver
from .ite8291r3 import Ite8291r3Driver

#: real hardware drivers, tried in order
DRIVERS: Tuple[Type[Driver], ...] = (Ite8291r3Driver,)
_ALL = {d.name: d for d in DRIVERS + (DummyDriver,)}

__all__ = ["Driver", "DriverError", "EffectSpec", "DRIVERS", "probe_all", "open_device"]


def _selected() -> Tuple[Type[Driver], ...]:
    """Honour ``KEYHUE_DRIVER=<name>`` (e.g. ``dummy``) if set."""
    wanted = os.environ.get("KEYHUE_DRIVER", "").strip()
    if not wanted:
        return DRIVERS
    if wanted not in _ALL:
        raise DriverError(f"unknown KEYHUE_DRIVER={wanted!r}; known: {', '.join(sorted(_ALL))}")
    return (_ALL[wanted],)


def probe_all() -> List[Tuple[str, str]]:
    """Return ``(driver_name, device_description)`` for every device found."""
    result = []
    for drv in _selected():
        try:
            result.extend((drv.name, desc) for desc in drv.probe())
        except DriverError:
            continue
    return result


def open_device(wait: float = 0.0) -> Driver:
    """Open the first supported device, retrying for up to ``wait`` seconds.

    Waiting matters at boot and right after resume, when the USB controller may
    not have (re-)enumerated yet.
    """
    deadline = time.monotonic() + max(0.0, wait)
    last: Optional[DriverError] = None
    while True:
        for drv in _selected():
            try:
                return drv.open()
            except DriverError as exc:
                last = exc
        if time.monotonic() >= deadline:
            break
        time.sleep(0.5)
    raise last or DriverError("no supported RGB keyboard found")
