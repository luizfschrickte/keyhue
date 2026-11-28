#!/usr/bin/env bash
# keyhue source installer: sudo ./install.sh [--disable-aucc-unit]
#
# For a packaged install, use the .deb from GitHub Releases instead.
# Installs into a dedicated venv (/opt/keyhue/venv) and adds: a udev rule so
# the GUI runs without root, a desktop launcher, a login autostart entry and a
# systemd unit that re-applies your saved lighting after suspend/hibernate.
set -euo pipefail

PREFIX=/opt/keyhue
VENV="$PREFIX/venv"
BIN=/usr/local/bin/keyhue
UDEV_RULE=/etc/udev/rules.d/70-keyhue.rules
UNIT=/etc/systemd/system/keyhue-resume.service
DESKTOP=/usr/local/share/applications/keyhue.desktop
AUTOSTART=/etc/xdg/autostart/keyhue-apply.desktop
REPO_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
DISABLE_AUCC=0

usage() { sed -n '2,7p' "$0" | sed 's/^# \{0,1\}//'; }

while [[ $# -gt 0 ]]; do
    case "$1" in
        --disable-aucc-unit) DISABLE_AUCC=1; shift ;;
        -h|--help) usage; exit 0 ;;
        *) echo "unknown option: $1" >&2; usage >&2; exit 2 ;;
    esac
done

say()  { printf '\033[1m==>\033[0m %s\n' "$*"; }
warn() { printf '\033[33mwarning:\033[0m %s\n' "$*" >&2; }
die()  { printf '\033[31merror:\033[0m %s\n' "$*" >&2; exit 1; }

[[ $EUID -eq 0 ]] || die "run as root: sudo $0"
if dpkg-query -W -f='${Status}' keyhue 2>/dev/null | grep -q 'install ok installed'; then
    die "keyhue is already installed as a .deb package; remove it first (sudo apt remove keyhue)"
fi

hint() {
    # package name per distro family: hint <debian> <fedora> <arch> <suse>
    if command -v apt-get >/dev/null; then echo "sudo apt install $1"
    elif command -v dnf >/dev/null; then echo "sudo dnf install $2"
    elif command -v pacman >/dev/null; then echo "sudo pacman -S $3"
    elif command -v zypper >/dev/null; then echo "sudo zypper install $4"
    else echo "install: $1 (Debian name)"; fi
}

say "Checking prerequisites"
command -v python3 >/dev/null || die "python3 not found: $(hint python3 python3 python python3)"
python3 -c 'import sys; sys.exit(sys.version_info < (3, 9))' \
    || die "Python 3.9+ required (found $(python3 -V 2>&1))"
python3 -c 'import venv, ensurepip' 2>/dev/null \
    || die "Python venv support missing: $(hint python3-venv python3 python python3)"
python3 -c 'import tkinter' 2>/dev/null \
    || warn "Tkinter missing, so the GUI won't start (CLI still works): $(hint python3-tk python3-tkinter tk python3-tk)"
# ask the dynamic linker cache via ctypes; avoids `ldconfig -p | grep -q`,
# which fails under pipefail when grep exits early (SIGPIPE -> status 141)
python3 -c 'import ctypes.util, sys; sys.exit(ctypes.util.find_library("usb-1.0") is None)' \
    || warn "libusb-1.0 not found: $(hint libusb-1.0-0 libusb1 libusb libusb-1_0-0)"

say "Removing keyhue 0.1 per-user restore units (replaced by keyhue-resume.service)"
shopt -s nullglob
for link in /etc/systemd/system/*.wants/keyhue-restore@*.service; do
    systemctl disable "$(basename "$link")" >/dev/null 2>&1 || true
done
shopt -u nullglob
rm -f /etc/systemd/system/keyhue-restore@.service

say "Installing into $VENV"
mkdir -p "$PREFIX"
[[ -x "$VENV/bin/python" ]] || python3 -m venv "$VENV"
# build from a temporary copy so no root-owned build files land in the repo
SRC_TMP="$(mktemp -d)"
trap 'rm -rf "$SRC_TMP"' EXIT
cp -a "$REPO_DIR/pyproject.toml" "$REPO_DIR/README.md" "$REPO_DIR/LICENSE" "$REPO_DIR/src" "$SRC_TMP/"
"$VENV/bin/pip" install --quiet --upgrade pip
"$VENV/bin/pip" install --quiet --upgrade "$SRC_TMP"
ln -sf "$VENV/bin/keyhue" "$BIN"

say "Installing udev rule ($UDEV_RULE)"
install -m 0644 "$REPO_DIR/data/70-keyhue.rules" "$UDEV_RULE"
udevadm control --reload-rules
udevadm trigger --action=change --subsystem-match=usb --attr-match=idVendor=048d || true

say "Installing launcher and login autostart"
install -D -m 0644 "$REPO_DIR/data/keyhue.desktop" "$DESKTOP"
install -D -m 0644 "$REPO_DIR/data/keyhue-apply.desktop" "$AUTOSTART"
command -v update-desktop-database >/dev/null && update-desktop-database -q "$(dirname "$DESKTOP")" || true

if command -v systemctl >/dev/null && [[ -d /run/systemd/system ]]; then
    say "Installing resume service ($UNIT)"
    sed "s|/usr/bin/keyhue|$BIN|" "$REPO_DIR/data/keyhue-resume.service" > "$UNIT"
    chmod 0644 "$UNIT"
    systemctl daemon-reload
    systemctl enable keyhue-resume.service >/dev/null
else
    warn "systemd not detected: lighting won't be re-applied automatically after resume."
fi

if systemctl is-enabled kbd-backlight.service >/dev/null 2>&1; then
    if [[ $DISABLE_AUCC -eq 1 ]]; then
        say "Disabling old aucc unit kbd-backlight.service"
        systemctl disable kbd-backlight.service >/dev/null
    else
        warn "the old aucc unit kbd-backlight.service is still enabled; once keyhue works for you:"
        warn "  sudo systemctl disable kbd-backlight.service   (or re-run with --disable-aucc-unit)"
    fi
fi

cat <<EOF

keyhue installed.

  Device check:  keyhue list
  Open the GUI:  keyhue          (or "keyhue" in your app launcher)
  CLI examples:  keyhue static teal -b 60
                 keyhue effect wave --speed 6 --direction left

Log out and back in once so the udev permission applies to your session.
Your saved choice (~/.config/keyhue/state.json) is re-applied at login and after resume.
EOF
