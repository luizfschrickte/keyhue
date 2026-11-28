"""Test helpers: a fake pyusb (if the real one is absent) and a fake USB device
that records every transfer, so protocol bytes can be checked without hardware."""

import sys
import types

import pytest

sys.path.insert(0, __import__("os").path.join(__import__("os").path.dirname(__file__), "..", "src"))


def _install_fake_pyusb():
    usb = types.ModuleType("usb")
    core = types.ModuleType("usb.core")
    util = types.ModuleType("usb.util")

    class USBError(IOError):
        def __init__(self, strerror, error_code=None, errno=None):
            super().__init__(errno, strerror)
            self.backend_error_code = error_code

    core.USBError = USBError
    core.find = lambda **kw: [] if kw.get("find_all") else None
    util.CTRL_OUT, util.CTRL_IN = 0x00, 0x80
    util.CTRL_TYPE_CLASS = 0x20
    util.CTRL_RECIPIENT_INTERFACE = 0x01
    util.ENDPOINT_OUT, util.ENDPOINT_IN = 0x00, 0x80
    util.build_request_type = lambda d, t, r: d | t | r
    util.endpoint_direction = lambda addr: addr & 0x80
    util.find_descriptor = lambda *a, **k: None
    usb.core, usb.util = core, util
    sys.modules.update({"usb": usb, "usb.core": core, "usb.util": util})


try:
    import usb.core  # noqa: F401
except ImportError:
    _install_fake_pyusb()


class FakeUsbDevice:
    def __init__(self):
        self.ctrl = []   # (bmRequestType, bRequest, wValue, wIndex, payload)
        self.data = []   # bulk/interrupt OUT payloads
        self.effect_reply = [0x88, 0x02, 0x33, 0x00, 25, 0, 0, 0]

    def ctrl_transfer(self, bm, req, wval, widx, data_or_len):
        if isinstance(data_or_len, int):  # IN (get_report)
            return bytes(self.effect_reply[:data_or_len])
        self.ctrl.append((bm, req, wval, widx, tuple(data_or_len)))
        return len(data_or_len)

    def write(self, ep, payload):
        self.data.append(bytes(payload))
        return len(payload)


@pytest.fixture
def ite_driver(monkeypatch):
    lib = pytest.importorskip("ite8291r3_ctl.ite8291r3")
    from keyhue.drivers.ite8291r3 import Ite8291r3Driver

    fake = FakeUsbDevice()
    monkeypatch.setattr(lib, "get", lambda loc, cb: lib.ite8291r3(fake, "EP_OUT", None))
    monkeypatch.setattr(Ite8291r3Driver, "probe", classmethod(lambda cls: ["fake ITE"]))
    return Ite8291r3Driver.open(), fake
