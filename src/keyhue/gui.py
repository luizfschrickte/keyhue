"""Tkinter GUI. Tk ships with Python on every mainstream distro (python3-tk /
tk / python3-tkinter), runs on X11 and XWayland, and needs no other toolkit."""

from __future__ import annotations

import sys
from pathlib import Path
from typing import Dict, List, Optional

from . import state as st
from .drivers import Driver, DriverError, open_device
from .drivers.ite8291r3 import Ite8291r3Driver

TK_HINT = (
    "keyhue's GUI needs Tkinter. Install it with your package manager:\n"
    "  Debian/Ubuntu: sudo apt install python3-tk\n"
    "  Fedora:        sudo dnf install python3-tkinter\n"
    "  Arch:          sudo pacman -S tk\n"
    "  openSUSE:      sudo zypper install python3-tk\n"
    "If you installed keyhue into a venv, recreate the venv after installing it."
)

PRESETS = ["#ff0000", "#ff1c00", "#ff7700", "#00ff00", "#00ffff", "#0000ff", "#ff00ff", "#ff0077", "#ffffff"]
LIVE_DELAY_MS = 120


def main(state_path: Optional[Path] = None) -> int:
    try:
        import tkinter as tk
    except ImportError:
        print(TK_HINT, file=sys.stderr)
        return 1
    try:
        root = tk.Tk()
    except tk.TclError as exc:
        print(f"keyhue: cannot open a window ({exc}). Is a graphical session running?", file=sys.stderr)
        return 1
    App(root, state_path or st.default_path())
    root.mainloop()
    return 0


class App:
    def __init__(self, root, path: Path) -> None:
        import tkinter as tk
        from tkinter import ttk

        self.tk, self.ttk = tk, ttk
        self.root = root
        self.path = path
        self.driver: Optional[Driver] = None
        self._loading = False
        self._pending = None

        try:
            self.saved = st.load(path) or st.State()
            load_error = None
        except ValueError as exc:
            self.saved, load_error = st.State(), str(exc)

        root.title("keyhue")
        root.minsize(420, 0)
        root.protocol("WM_DELETE_WINDOW", self.on_close)

        self.v_mode = tk.StringVar()
        self.v_brightness = tk.IntVar()
        self.v_effect = tk.StringVar()
        self.v_speed = tk.IntVar()
        self.v_direction = tk.StringVar()
        self.v_reactive = tk.BooleanVar()
        self.v_random = tk.BooleanVar()
        self.v_live = tk.BooleanVar(value=True)
        self.v_status = tk.StringVar()
        self.color = self.saved.color

        self._build()
        self.connect(initial=True)
        self.load_into_widgets(self.saved)
        if load_error:
            self.status(f"Ignored invalid state file: {load_error}", error=True)

        for v in (self.v_mode, self.v_brightness, self.v_effect, self.v_speed,
                  self.v_direction, self.v_reactive, self.v_random):
            v.trace_add("write", lambda *_: self.on_change())

    # ------------------------------------------------------------------ UI
    @property
    def effects(self):
        return self.driver.effects if self.driver else Ite8291r3Driver.effects

    @property
    def directions(self):
        return self.driver.directions if self.driver else Ite8291r3Driver.directions

    def _build(self) -> None:
        tk, ttk = self.tk, self.ttk
        pad = {"padx": 8, "pady": 4}
        frm = ttk.Frame(self.root, padding=10)
        frm.grid(sticky="nsew")
        self.root.columnconfigure(0, weight=1)
        frm.columnconfigure(1, weight=1)
        row = 0

        self.lbl_device = ttk.Label(frm, text="Device: …")
        self.lbl_device.grid(row=row, column=0, columnspan=2, sticky="w", **pad)
        self.btn_connect = ttk.Button(frm, text="Reconnect", command=self.connect)
        self.btn_connect.grid(row=row, column=2, sticky="e", **pad)
        row += 1

        ttk.Label(frm, text="Mode").grid(row=row, column=0, sticky="w", **pad)
        modes = ttk.Frame(frm)
        modes.grid(row=row, column=1, columnspan=2, sticky="w", **pad)
        for value, text in (("static", "Static colour"), ("effect", "Effect"), ("off", "Off")):
            ttk.Radiobutton(modes, text=text, value=value, variable=self.v_mode).pack(side="left", padx=(0, 10))
        row += 1

        ttk.Label(frm, text="Colour").grid(row=row, column=0, sticky="w", **pad)
        colours = ttk.Frame(frm)
        colours.grid(row=row, column=1, columnspan=2, sticky="w", **pad)
        self.swatch = tk.Label(colours, width=4, relief="sunken", bd=2, cursor="hand2")
        self.swatch.pack(side="left")
        self.swatch.bind("<Button-1>", lambda _e: self.pick_color())
        self.btn_pick = ttk.Button(colours, text="Choose…", command=self.pick_color)
        self.btn_pick.pack(side="left", padx=6)
        self.preset_widgets: List = []
        for hexcol in PRESETS:
            w = tk.Label(colours, bg=hexcol, width=2, relief="raised", bd=1, cursor="hand2")
            w.pack(side="left", padx=1)
            w.bind("<Button-1>", lambda _e, c=hexcol: self.set_color(c))
            self.preset_widgets.append(w)
        row += 1

        self.chk_random = ttk.Checkbutton(frm, text="Let the effect pick colours", variable=self.v_random)
        self.chk_random.grid(row=row, column=1, columnspan=2, sticky="w", **pad)
        row += 1

        ttk.Label(frm, text="Brightness").grid(row=row, column=0, sticky="w", **pad)
        self.sc_brightness = tk.Scale(frm, from_=0, to=100, orient="horizontal",
                                      variable=self.v_brightness, showvalue=True)
        self.sc_brightness.grid(row=row, column=1, columnspan=2, sticky="ew", **pad)
        row += 1

        ttk.Separator(frm).grid(row=row, column=0, columnspan=3, sticky="ew", pady=6)
        row += 1

        ttk.Label(frm, text="Effect").grid(row=row, column=0, sticky="w", **pad)
        self.cb_effect = ttk.Combobox(frm, state="readonly", textvariable=self.v_effect,
                                      values=[e.label for e in self.effects])
        self.cb_effect.grid(row=row, column=1, columnspan=2, sticky="ew", **pad)
        row += 1

        ttk.Label(frm, text="Speed").grid(row=row, column=0, sticky="w", **pad)
        self.sc_speed = tk.Scale(frm, from_=1, to=10, orient="horizontal",
                                 variable=self.v_speed, showvalue=True)
        self.sc_speed.grid(row=row, column=1, columnspan=2, sticky="ew", **pad)
        self._scale_fg = self.sc_speed.cget("fg")
        row += 1

        ttk.Label(frm, text="Direction").grid(row=row, column=0, sticky="w", **pad)
        self.cb_direction = ttk.Combobox(frm, state="readonly", textvariable=self.v_direction,
                                         values=list(self.directions))
        self.cb_direction.grid(row=row, column=1, columnspan=2, sticky="ew", **pad)
        row += 1

        self.chk_reactive = ttk.Checkbutton(frm, text="React to key presses", variable=self.v_reactive)
        self.chk_reactive.grid(row=row, column=1, columnspan=2, sticky="w", **pad)
        row += 1

        ttk.Separator(frm).grid(row=row, column=0, columnspan=3, sticky="ew", pady=6)
        row += 1

        bar = ttk.Frame(frm)
        bar.grid(row=row, column=0, columnspan=3, sticky="ew", **pad)
        ttk.Checkbutton(bar, text="Live preview", variable=self.v_live).pack(side="left")
        ttk.Button(bar, text="Save as default", command=self.save).pack(side="right")
        ttk.Button(bar, text="Revert", command=self.revert).pack(side="right", padx=6)
        self.btn_apply = ttk.Button(bar, text="Apply", command=self.apply_now)
        self.btn_apply.pack(side="right")
        row += 1

        self.lbl_status = ttk.Label(frm, textvariable=self.v_status, foreground="gray30", wraplength=420)
        self.lbl_status.grid(row=row, column=0, columnspan=3, sticky="w", **pad)

    # -------------------------------------------------------------- state
    def _effect_name(self, label: str) -> str:
        for e in self.effects:
            if e.label == label:
                return e.name
        return self.effects[0].name

    def _effect_label(self, name: str) -> str:
        for e in self.effects:
            if e.name == name:
                return e.label
        return self.effects[0].label

    def current_state(self) -> st.State:
        return st.State(
            mode=self.v_mode.get(),
            color=self.color,
            brightness=int(self.v_brightness.get()),
            effect=self._effect_name(self.v_effect.get()),
            speed=int(self.v_speed.get()),
            direction=self.v_direction.get() or self.directions[0],
            reactive=bool(self.v_reactive.get()),
            random_color=bool(self.v_random.get()),
        ).validated()

    def load_into_widgets(self, s: st.State) -> None:
        self._loading = True
        try:
            self.v_mode.set(s.mode)
            self.v_brightness.set(s.brightness)
            self.v_effect.set(self._effect_label(s.effect))
            self.v_speed.set(s.speed)
            self.v_direction.set(s.direction if s.direction in self.directions else self.directions[0])
            self.v_reactive.set(s.reactive)
            self.v_random.set(s.random_color)
            self.set_color(s.color, notify=False)
        finally:
            self._loading = False
        self.update_enabled()

    # ------------------------------------------------------------ actions
    def set_color(self, value: str, notify: bool = True) -> None:
        self.color = st.parse_color(value)
        self.swatch.configure(bg=self.color)
        if notify:
            # picking a colour means "show this colour": make sure it is used
            mode = self.v_mode.get()
            if mode == "off" or (mode == "effect" and not self._spec().color):
                self.v_mode.set("static")
            elif mode == "effect" and self.v_random.get():
                self.v_random.set(False)
            self.on_change()

    def pick_color(self) -> None:
        from tkinter import colorchooser

        _rgb, hexcol = colorchooser.askcolor(color=self.color, parent=self.root, title="Keyboard colour")
        if hexcol:
            self.set_color(hexcol)

    def on_change(self) -> None:
        if self._loading:
            return
        self.update_enabled()
        if self.v_live.get():
            if self._pending is not None:
                self.root.after_cancel(self._pending)
            self._pending = self.root.after(LIVE_DELAY_MS, self.apply_now)

    def apply_now(self) -> None:
        self._pending = None
        if self.driver is None:
            self.status("No device connected; changes can still be saved.", error=True)
            return
        try:
            s = self.current_state()
        except ValueError as exc:
            self.status(str(exc), error=True)
            return
        try:
            self._apply_with_retry(s)
        except DriverError as exc:
            self.status(str(exc), error=True)
            return
        self.status(f"Applied: {st.summary(s)}" + ("" if s == self.saved else "  (not saved)"))

    def _apply_with_retry(self, s: st.State) -> None:
        """Apply, reconnecting once if the handle went stale (e.g. after resume).
        The device is released afterwards so the GUI never holds it."""
        try:
            st.apply(self.driver, s)
        except DriverError:
            self.driver.close()
            self.driver = open_device(wait=2.0)
            self.lbl_device.configure(text=f"Device: {self.driver.describe()}")
            st.apply(self.driver, s)
        finally:
            if self.driver is not None:
                self.driver.close()

    def save(self) -> None:
        try:
            s = self.current_state()
            st.save(s, self.path)
        except (ValueError, OSError) as exc:
            self.status(f"Could not save: {exc}", error=True)
            return
        self.saved = s
        self.status(f"Saved as default: {st.summary(s)}")

    def revert(self) -> None:
        self.load_into_widgets(self.saved)
        self.apply_now()

    def connect(self, initial: bool = False) -> None:
        try:
            self.driver = open_device()
        except DriverError as exc:
            self.driver = None
            self.lbl_device.configure(text="Device: not available")
            self.status(str(exc), error=True)
        else:
            self.driver.close()
            self.lbl_device.configure(text=f"Device: {self.driver.describe()}")
            self.cb_effect.configure(values=[e.label for e in self.effects])
            self.cb_direction.configure(values=list(self.directions))
            if not initial:
                self.status("Connected.")
                self.apply_now()
        self.btn_apply.state(["!disabled"] if self.driver else ["disabled"])

    def on_close(self) -> None:
        from tkinter import messagebox

        try:
            dirty = self.current_state() != self.saved
        except ValueError:
            dirty = False
        if dirty:
            answer = messagebox.askyesnocancel(
                "keyhue", "Save the current lighting as your default?\n\n"
                "No restores the saved default.", parent=self.root)
            if answer is None:
                return
            if answer:
                self.save()
            elif self.driver is not None:
                try:
                    self._apply_with_retry(self.saved)
                except DriverError:
                    pass
        self.root.destroy()

    # ------------------------------------------------------------ helpers
    def status(self, text: str, error: bool = False) -> None:
        self.v_status.set(text)
        self.lbl_status.configure(foreground="firebrick" if error else "gray30")

    def _spec(self):
        name = self._effect_name(self.v_effect.get())
        return next(e for e in self.effects if e.name == name)

    def _color_enabled(self) -> bool:
        mode = self.v_mode.get()
        if mode == "static":
            return True
        if mode == "effect":
            return self._spec().color and not self.v_random.get()
        return False

    def update_enabled(self) -> None:
        mode = self.v_mode.get()
        is_effect = mode == "effect"
        spec = self._spec()
        flags: Dict[object, bool] = {
            self.btn_pick: self._color_enabled(),
            self.chk_random: is_effect and spec.color,
            self.sc_brightness: mode != "off",
            self.cb_effect: is_effect,
            self.sc_speed: is_effect and spec.speed,
            self.cb_direction: is_effect and spec.direction,
            self.chk_reactive: is_effect and spec.reactive,
        }
        for widget, on in flags.items():
            self._enable(widget, on)
        colour_on = self._color_enabled()
        self.swatch.configure(relief="sunken" if colour_on else "flat")
        for w in self.preset_widgets:
            w.configure(relief="raised" if colour_on else "flat")

    def _enable(self, widget, on: bool) -> None:
        if isinstance(widget, self.tk.Scale):
            widget.configure(state="normal" if on else "disabled",
                             fg=self._scale_fg if on else "gray60")
        elif isinstance(widget, self.ttk.Combobox):
            widget.configure(state="readonly" if on else "disabled")
        else:
            widget.state(["!disabled"] if on else ["disabled"])
