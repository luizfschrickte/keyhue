"""Command line interface: ``keyhue {gui,apply,static,effect,off,status,list}``."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path
from typing import List, Optional

from . import __version__
from . import color
from . import state as st
from .drivers import DriverError, open_device, probe_all
from .drivers.ite8291r3 import Ite8291r3Driver

EFFECT_NAMES = [e.name for e in Ite8291r3Driver.effects]
DIRECTIONS = list(Ite8291r3Driver.directions)


def _percent(value: str) -> int:
    v = int(value)
    if not 0 <= v <= 100:
        raise argparse.ArgumentTypeError("must be 0-100")
    return v


def _speed(value: str) -> int:
    v = int(value)
    if not 1 <= v <= 10:
        raise argparse.ArgumentTypeError("must be 1-10")
    return v


def _color(value: str) -> str:
    try:
        return st.parse_color(value)
    except ValueError as exc:
        raise argparse.ArgumentTypeError(str(exc)) from exc


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="keyhue",
        description="Set RGB keyboard colours and effects. Without a command, opens the GUI.",
    )
    p.add_argument("--version", action="version", version=f"keyhue {__version__}")
    p.add_argument("--state", type=Path, help="state file (default: ~/.config/keyhue/state.json)")
    sub = p.add_subparsers(dest="cmd", metavar="COMMAND")

    sub.add_parser("gui", help="open the graphical interface")
    sub.add_parser("list", help="list supported devices found")
    sub.add_parser("status", help="show saved state and detected device")

    a = sub.add_parser("apply", help="apply the saved state (used at login/resume)")
    who = a.add_mutually_exclusive_group()
    who.add_argument("--user", help="apply USER's saved state (run as root)")
    who.add_argument("--active-user", action="store_true",
                     help="apply the state of the user active on seat0 (resume service)")
    a.add_argument("--wait", type=float, default=0.0, metavar="SECONDS",
                   help="wait up to SECONDS for the device to appear")

    def common(sp, with_brightness=True):
        if with_brightness:
            sp.add_argument("-b", "--brightness", type=_percent, help="brightness 0-100 (%%)")
        sp.add_argument("--no-save", action="store_true",
                        help="apply without making it the saved default")

    s = sub.add_parser("static", help="whole keyboard one colour")
    s.add_argument("color", type=_color, help="#rrggbb or name (" + ", ".join(st.NAMED_COLORS) + ")")
    common(s)

    e = sub.add_parser("effect", help="built-in animated effect")
    e.add_argument("name", choices=EFFECT_NAMES)
    e.add_argument("--speed", type=_speed, help="1 (slow) - 10 (fast)")
    g = e.add_mutually_exclusive_group()
    g.add_argument("--color", type=_color, help="effect colour (#rrggbb or name)")
    g.add_argument("--random", action="store_true", help="let the effect pick colours")
    e.add_argument("--direction", choices=DIRECTIONS, help="for wave")
    e.add_argument("--reactive", action=argparse.BooleanOptionalAction, default=None,
                   help="react to key presses (aurora, ripple, random, fireworks)")
    common(e)

    o = sub.add_parser("off", help="turn the backlight off")
    common(o, with_brightness=False)
    return p


def _state_path(args) -> Path:
    if args.state:
        return args.state
    return st.default_path(getattr(args, "user", None))


def _load_or_default(path: Path) -> st.State:
    return st.load(path) or st.State()


def _set(args, new: st.State) -> int:
    path = _state_path(args)
    drv = open_device()
    st.apply(drv, new, color.load(color.calibration_path(path)))
    print(f"{drv.describe()}: {st.summary(new)}")
    if not args.no_save:
        st.save(new, path)
    return 0


def run(argv: Optional[List[str]] = None) -> int:
    args = build_parser().parse_args(argv)
    cmd = args.cmd or "gui"

    if cmd == "gui":
        from .gui import main as gui_main
        return gui_main(state_path=args.state)

    if cmd == "list":
        found = probe_all()
        if not found:
            print("no supported RGB keyboard found", file=sys.stderr)
            return 1
        for drv, desc in found:
            print(f"{drv}: {desc}")
        return 0

    if cmd == "status":
        path = _state_path(args)
        saved = st.load(path)
        cal = color.load(color.calibration_path(path))
        print(f"state file: {path}")
        print(f"saved:      {st.summary(saved) if saved else '(none)'}")
        print("colour cal: " + (", ".join(f"{k}={v:g}" for k, v in cal.to_dict().items())
                                if cal else "driver default"))
        found = probe_all()
        print("device:     " + (found[0][1] if found else "(none found)"))
        return 0

    if cmd == "apply":
        if args.active_user and not args.state:
            args.user = st.active_seat_user()
            if args.user is None:
                print("no active local session; nothing to do")
                return 0
        path = _state_path(args)
        saved = st.load(path)
        if saved is None:
            print(f"no saved state at {path}; nothing to do")
            return 0
        drv = open_device(wait=args.wait)
        st.apply(drv, saved, color.load(color.calibration_path(path)))
        print(f"{drv.describe()}: {st.summary(saved)}")
        return 0

    base = _load_or_default(_state_path(args))
    if cmd == "static":
        base.mode, base.color = "static", args.color
    elif cmd == "effect":
        base.mode, base.effect = "effect", args.name
        if args.speed is not None:
            base.speed = args.speed
        if args.color:
            base.color, base.random_color = args.color, False
        if args.random:
            base.random_color = True
        if args.direction:
            base.direction = args.direction
        if args.reactive is not None:
            base.reactive = args.reactive
    elif cmd == "off":
        base.mode = "off"
    if getattr(args, "brightness", None) is not None:
        base.brightness = args.brightness
    return _set(args, base)


def main(argv: Optional[List[str]] = None) -> int:
    try:
        return run(argv)
    except (DriverError, ValueError, OSError) as exc:
        print(f"keyhue: {exc}", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        return 130


if __name__ == "__main__":
    raise SystemExit(main())
