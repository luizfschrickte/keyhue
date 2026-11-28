# keyhue

Lightweight GUI + CLI to set RGB keyboard colours and effects on Linux laptops.
It starts with the **ITE 8291** controller used in Tongfang barebones (Avell, XMG,
Eluktronics, PCSpecialist…) and is built around pluggable drivers.

- **Pure Python + Tkinter.** Works on any desktop (GNOME, KDE, XFCE…), X11 or XWayland.
- **No root for the GUI.** A udev `uaccess` rule gives the logged-in user the device.
- **Restores your choice** at login and after suspend/hibernate.
- Any RGB colour for static mode *and* for colour-capable effects.

> Status: alpha. Tested on an Avell with ITE 8291 rev 0.03 (`048d:ce00`).

## Supported hardware

| Driver | USB IDs | Seen in |
|---|---|---|
| `ite8291r3` | `048d:6004`, `048d:6006`, `048d:600b`, `048d:ce00` (bcdDevice 0.03) | Avell, XMG Fusion, Eluktronics MAG-15, PCSpecialist Recoil, other Tongfang |

Check yours:

```bash
lsusb -d 048d:
```

The ITE 829x (`048d:8910`) and ITE 8291 rev 0.02 are **not** supported yet (see
[Adding a driver](#adding-a-driver)).

## Install

### Debian / Ubuntu: .deb (recommended)

Download `keyhue_<version>_all.deb` from
[Releases](https://github.com/luizfschrickte/keyhue/releases), then:

```bash
sudo apt install ./keyhue_*_all.deb
```

Log out and back in once so the udev permission applies to your session.
Remove with `sudo apt remove keyhue`.

| File | Purpose |
|---|---|
| `/usr/lib/udev/rules.d/70-keyhue.rules` | `TAG+="uaccess"`: the active seat user can open the controller |
| `/usr/lib/systemd/system/keyhue-resume.service` | After resume, runs `keyhue apply --active-user` |
| `/etc/xdg/autostart/keyhue-apply.desktop` | Runs `keyhue apply` when you log in |
| `/usr/share/applications/keyhue.desktop` | App launcher entry |

### From source (any distro)

Prerequisites (Debian/Ubuntu names):

```bash
sudo apt install python3-venv python3-tk libusb-1.0-0
```

<details><summary>Other distros</summary>

| Distro | Command |
|---|---|
| Fedora | `sudo dnf install python3 python3-tkinter libusb1` |
| Arch | `sudo pacman -S python tk libusb` |
| openSUSE | `sudo zypper install python3 python3-tk libusb-1_0-0` |
</details>

Then:

```bash
git clone https://github.com/luizfschrickte/keyhue.git
cd keyhue
sudo ./install.sh
```

**Log out and back in once** so the udev permission applies to your session.

The installer puts everything in a dedicated venv (`/opt/keyhue/venv`), links
`/usr/local/bin/keyhue`, and installs the same udev rule, resume service,
autostart entry and launcher as the .deb, under `/etc` and `/usr/local`.
It refuses to run if the .deb is installed; use one or the other.

Uninstall with `sudo ./uninstall.sh`. Your saved state is kept.

## Use

```bash
keyhue                       # GUI
keyhue list                  # detected devices
keyhue status                # saved state + device
keyhue static teal -b 60     # one colour, 60 % brightness
keyhue static '#ff6600'
keyhue effect wave --speed 7 --direction left
keyhue effect breathing --color '#00ffcc'
keyhue effect ripple --random --reactive
keyhue off
keyhue apply                 # re-apply the saved state
```

Every `static`/`effect`/`off` command saves its result as your default (`--no-save`
to only preview). In the GUI every change shows on the keyboard immediately;
**Save** (or **Save & Close**) makes it your default, **Revert** goes back to it.

State lives in `~/.config/keyhue/state.json`:

```json
{
  "mode": "effect",
  "color": "#00ffcc",
  "brightness": 60,
  "effect": "breathing",
  "speed": 5,
  "direction": "right",
  "reactive": false,
  "random_color": false
}
```

Try the GUI without hardware: `KEYHUE_DRIVER=dummy keyhue`.

## How it works

```
GUI / CLI ──> state.json ──> keyhue apply ──> driver ──> USB control transfers
                   ▲                ▲
                   │                ├── login: XDG autostart (keyhue apply)
                   │                └── resume: keyhue-resume.service (apply --active-user)
                   └── "Save as default"
```

- **No root for the GUI**: the udev rule tags the controller `uaccess`;
  systemd-logind then grants the user of the active local session an ACL on
  `/dev/bus/usb/BBB/DDD`. Over SSH you need `sudo`.
- **Resume** runs as root and reads the state of whoever is active on `seat0`
  (via `loginctl`); at the login screen it does nothing.

- **Brightness** is 0–100 % in keyhue, mapped to the controller's 0–50.
- **Speed** is 1 (slow) to 10 (fast), mapped to the controller's inverted scale.
- **Effect colours**: the controller only takes palette indices for effects, so
  keyhue writes your RGB into palette slot 1 and selects it.
- **Colour correction**: colours you pick are screen colours. LEDs are linear
  (PWM) and their dies differ in brightness, so keyhue converts each channel with
  `led = 255 · scale · (screen/255)^gamma`. The ITE driver defaults to gamma 2.2
  and green ×0.47, which reproduces aucc's hand-tuned yellow/orange. Fine-tune by
  eye with **Calibrate colours…**; it's saved to `~/.config/keyhue/calibration.json`
  and used by the GUI, CLI and the login/resume restore.

## Troubleshooting

| Symptom | Fix |
|---|---|
| `permission denied opening the keyboard controller` | Log out/in after install; check `getfacl /dev/bus/usb/*/*` shows your user for the ITE device |
| `controller is busy` | A kernel driver claimed it: `lsmod \| grep -Ei 'ite\|tuxedo'`; unload/blacklist `hid_ite8291r3` / `tuxedo_keyboard` |
| Colour resets after resume | `journalctl -b -u keyhue-resume.service` |
| GUI doesn't start | Install Tkinter (see prerequisites), then re-run `sudo ./install.sh` |
| Another tool's colour wins after boot/resume | Something else (e.g. aucc run from a systemd unit, autostart entry or `~/.profile`) also sets the keyboard; disable it |

## Adding a driver

Drivers live in `src/keyhue/drivers/`. Subclass `Driver` (`drivers/base.py`),
implement `probe`, `open`, `describe`, `set_static`, `set_effect` and `off`,
declare the effects you support as `EffectSpec`s, and append the class to
`DRIVERS` in `drivers/__init__.py`. Add the USB IDs to `data/70-keyhue.rules`.
The GUI enables only the controls your effect specs declare.

Candidates: ITE 829x (`048d:8910`, 6-byte reports on ID `0xCC`), ITE 8291 rev
0.02, and the kernel's multicolour LED class (`/sys/class/leds/*::kbd_backlight`).

## Development

```bash
# build the .deb locally (Debian/Ubuntu)
sudo apt install devscripts debhelper dh-python pybuild-plugin-pyproject python3-all python3-pytest
dpkg-buildpackage -us -uc -b        # -> ../keyhue_<version>_all.deb

# releases: bump debian/changelog + pyproject version, then
git tag v0.2.0 && git push origin v0.2.0   # CI builds and attaches the .deb
```

```bash
python3 -m venv .venv && . .venv/bin/activate
pip install -e '.[test]'
pytest
KEYHUE_DRIVER=dummy python -m keyhue
```

## Credits and licence

The ITE 8291 protocol is implemented by
[ite8291r3-ctl](https://github.com/pobrn/ite8291r3-ctl) (Barnabás Pőcze,
GPL-2.0-only), bundled unmodified as `src/keyhue/_vendor/ite8291r3.py`. Inspired by
[avell-unofficial-control-center](https://github.com/rodgomesc/avell-unofficial-control-center)
(Rodrigo Gomes, MIT).

keyhue's own code is licensed under the GNU GPL v2.0 or later; see [LICENSE](LICENSE).
Because it bundles GPL-2.0-only code, distributed builds are GPL-2.0.
