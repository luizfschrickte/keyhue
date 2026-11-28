"""Check the exact control/data bytes sent to an ITE 8291 rev 0.03."""

import pytest

from keyhue import state as st

SET_EFFECT, SET_PALETTE, SET_ROW = 0x08, 0x14, 0x16
HID_SET_REPORT = (0x21, 0x09, 0x300, 0x001)


def payloads(fake):
    for bm, req, wval, widx, payload in fake.ctrl:
        assert (bm, req, wval, widx) == HID_SET_REPORT
        assert len(payload) == 8
    return [c[4] for c in fake.ctrl]


def test_static_colour_user_mode_and_rows(ite_driver):
    drv, fake = ite_driver
    drv.set_static((0x12, 0x34, 0x56), brightness=100)
    p = payloads(fake)
    # user mode (effect 51 = 0x33) at full hardware brightness 50, not saved
    assert p[0] == (SET_EFFECT, 0x02, 0x33, 0, 50, 0, 0, 0)
    # 6 rows, each: select row index, then one 65-byte data packet
    rows = p[1:]
    assert rows == [(SET_ROW, 0, r, 0, 0, 0, 0, 0) for r in range(6)]
    assert len(fake.data) == 6
    pkt = fake.data[0]
    assert len(pkt) == 3 * 21 + 2
    blue, green, red = pkt[1:22], pkt[22:43], pkt[43:64]
    assert set(red) == {0x12} and set(green) == {0x34} and set(blue) == {0x56}


@pytest.mark.parametrize("pct,hw", [(0, 0), (50, 25), (60, 30), (100, 50)])
def test_brightness_mapping(ite_driver, pct, hw):
    drv, fake = ite_driver
    drv.set_static((1, 2, 3), brightness=pct)
    assert payloads(fake)[0][4] == hw


def test_effect_with_custom_colour_uses_palette_slot(ite_driver):
    drv, fake = ite_driver
    drv.set_effect("breathing", brightness=100, speed=10, rgb=(1, 2, 3), direction="right", reactive=False)
    p = payloads(fake)
    assert p[0] == (SET_PALETTE, 0, 1, 1, 2, 3, 0, 0)
    # breathing = 0x02, fastest user speed 10 -> hw 1, brightness 50, colour slot 1
    assert p[1] == (SET_EFFECT, 0x02, 0x02, 1, 50, 1, 0, 0)


def test_effect_random_colour_and_reactive(ite_driver):
    drv, fake = ite_driver
    drv.set_effect("ripple", brightness=50, speed=1, rgb=None, direction="right", reactive=True)
    p = payloads(fake)
    assert len(p) == 1  # no palette write
    # ripple = 0x06, slowest user speed 1 -> hw 10, colour 8 = random, reactive 1
    assert p[0] == (SET_EFFECT, 0x02, 0x06, 10, 25, 8, 1, 0)


def test_wave_direction(ite_driver):
    drv, fake = ite_driver
    drv.set_effect("wave", brightness=100, speed=5, rgb=(9, 9, 9), direction="left", reactive=True)
    p = payloads(fake)
    assert len(p) == 1  # wave has no colour -> no palette write, reactive ignored
    assert p[0] == (SET_EFFECT, 0x02, 0x03, 6, 50, 0, 2, 0)


def test_off(ite_driver):
    drv, fake = ite_driver
    drv.off()
    assert payloads(fake) == [(SET_EFFECT, 0x01, 0, 0, 0, 0, 0, 0)]


def test_apply_state_end_to_end(ite_driver):
    drv, fake = ite_driver
    s = st.State(mode="effect", effect="aurora", color="#ff0000", brightness=20, speed=5, reactive=True)
    st.apply(drv, s)
    p = payloads(fake)
    assert p[0] == (SET_PALETTE, 0, 1, 255, 0, 0, 0, 0)
    assert p[1] == (SET_EFFECT, 0x02, 0x0E, 6, 10, 1, 1, 0)


def test_unknown_effect_rejected(ite_driver):
    drv, _ = ite_driver
    with pytest.raises(st.DriverError):
        drv.set_effect("disco", 50, 5, None, "right", False)
