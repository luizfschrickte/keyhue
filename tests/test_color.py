import json

import pytest

from keyhue import color, state as st
from keyhue.drivers.dummy import DummyDriver
from keyhue.drivers.ite8291r3 import Ite8291r3Driver

ITE = Ite8291r3Driver.default_calibration


def test_identity_calibration_is_passthrough():
    assert color.Calibration().correct((12, 200, 255)) == (12, 200, 255)


def test_ite_default_reproduces_aucc_hand_tuned_colours():
    # aucc's keyboard "yellow" was #ff7700 and "orange" #ff1c00
    r, g, b = ITE.correct(st.hex_to_rgb("#ffff00"))
    assert (r, b) == (255, 0) and abs(g - 0x77) <= 2
    r, g, b = ITE.correct(st.hex_to_rgb("#ff8000"))
    assert (r, b) == (255, 0) and abs(g - 0x1C) <= 3


def test_primaries_and_black_survive():
    assert ITE.correct((255, 0, 0)) == (255, 0, 0)
    assert ITE.correct((0, 0, 255)) == (0, 0, 255)
    assert ITE.correct((0, 0, 0)) == (0, 0, 0)


@pytest.mark.parametrize("bad", [
    {"gamma": 0.5}, {"gamma": 4}, {"green": 0}, {"blue": 1.5}, {"red": "1"}, {"gamma": True},
])
def test_calibration_validation(bad):
    with pytest.raises(ValueError):
        color.Calibration.from_dict(bad)


def test_save_load_roundtrip(tmp_path):
    p = color.calibration_path(tmp_path / "state.json")
    assert p.name == "calibration.json"
    assert color.load(p) is None
    cal = color.Calibration(gamma=2.0, red=0.9, green=0.5, blue=0.8)
    color.save(cal, p)
    assert color.load(p) == cal
    assert json.loads(p.read_text())["green"] == 0.5
    color.remove(p)
    assert color.load(p) is None


def test_apply_uses_driver_default_then_user_calibration():
    drv = DummyDriver()
    s = st.State(mode="static", color="#ffff00", brightness=50)
    st.apply(drv, s)
    assert drv.log[-1][1] == ITE.correct((255, 255, 0))
    mine = color.Calibration(gamma=1.0, red=1.0, green=0.25, blue=1.0)
    st.apply(drv, s, mine)
    assert drv.log[-1][1] == (255, 64, 0)


def test_effect_colour_is_corrected_random_is_not():
    drv = DummyDriver()
    st.apply(drv, st.State(mode="effect", effect="breathing", color="#ffff00"))
    assert drv.log[-1][4] == ITE.correct((255, 255, 0))
    st.apply(drv, st.State(mode="effect", effect="breathing", random_color=True))
    assert drv.log[-1][4] is None
