#!/usr/bin/env bash
# keyhue installer: sudo ./install.sh [--user NAME] [--disable-aucc-unit]
#
# Installs into a dedicated venv (/opt/keyhue/venv), adds a udev rule so the
# GUI runs without root, a desktop launcher, and a systemd unit that restores
# your saved lighting at boot and after suspend/hibernate.
set -euo pipefail

PREFIX=/opt/keyhue
VENV="$PREFIX/venv"
BIN_LINK=/usr/local/bin/keyhue
UDEV_RULE=/etc/udev/rules.d/70-keyhue.rules
UNIT=/etc/systemd/system/keyhue-restore@.service
DESKTOP=/usr/local/share/applications/keyhue.desktop
REPO_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

TARGET_USER="${SUDO_USER:-}"
DISABLE_AUCC=0

usage() { sed -n '2,6p' "$0" | sed 's/^# \{0,1\}//'; }

while [[ $# -gt 0 ]]; do
    case "$1" in
        --user) TARGET_USER="${2:?--user needs a name}"; shift 2 ;;
        --disable-aucc-unit) DISABLE_AUCC=1; shift ;;
        -h|--help) usage; exit 0 ;;
        *) echo "unknown option: $1" >&2; usage >&2; exit 2 ;;
    esac
done

say()  { printf '\033[1m==>\033[0m %s\n' "$*"; }
warn() { printf '\033[33mwarning:\033[0m %s\n' "$*" >&2; }
die()  { printf '\033[31merror:\033[0m %s\n' "$*" >&2; exit 1; }

[[ $EUID -eq 0 ]] || die "run as root: sudo $0 $*"
[[ -n "$TARGET_USER" && "$TARGET_USER" != root ]] \
    || die "cannot tell which user to restore lighting for; pass --user NAME"
id -u "$TARGET_USER" >/dev/null 2>&1 || die "unknown user: $TARGET_USER"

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
if ! ldconfig -p 2>/dev/null | grep -q 'libusb-1\.0\.so'; then
    warn "libusb-1.0 not found: $(hint libusb-1.0-0 libusb1 libusb libusb-1_0-0)"
fi

say "Installing into $VENV"
mkdir -p "$PREFIX"
[[ -x "$VENV/bin/python" ]] || python3 -m venv "$VENV"
# build from a temporary copy so no root-owned build files land in the repo
SRC_TMP="$(mktemp -d)"
trap 'rm -rf "$SRC_TMP"' EXIT
cp -a "$REPO_DIR/pyproject.toml" "$REPO_DIR/README.md" "$REPO_DIR/LICENSE" "$REPO_DIR/src" "$SRC_TMP/"
"$VENV/bin/pip" install --quiet --upgrade pip
"$VENV/bin/pip" install --quiet --upgrade "$SRC_TMP"
ln -sf "$VENV/bin/keyhue" "$BIN_LINK"

say "Installing udev rule ($UDEV_RULE)"
install -m 0644 "$REPO_DIR/data/70-keyhue.rules" "$UDEV_RULE"
udevadm control --reload-rules
udevadm trigger --action=change --subsystem-match=usb --attr-match=idVendor=048d || true

say "Installing desktop launcher ($DESKTOP)"
install -D -m 0644 "$REPO_DIR/data/keyhue.desktop" "$DESKTOP"
command -v update-desktop-database >/dev/null && update-desktop-database -q "$(dirname "$DESKTOP")" || true

if command -v systemctl >/dev/null && [[ -d /run/systemd/system ]]; then
    say "Installing restore service for $TARGET_USER ($UNIT)"
    install -m 0644 "$REPO_DIR/data/keyhue-restore@.service" "$UNIT"
    systemctl daemon-reload
    systemctl enable "keyhue-restore@${TARGET_USER}.service" >/dev/null
else
    warn "systemd not detected: lighting won't be restored automatically at boot/resume."
    warn "Run 'keyhue apply' from your session's autostart instead."
fi

if systemctl is-enabled kbd-backlight.service >/dev/null 2>&1; then
    if [[ $DISABLE_AUCC -eq 1 ]]; then
        say "Disabling old aucc unit kbd-backlight.service"
        systemctl disable kbd-backlight.service >/dev/null
    else
        warn "the old aucc unit kbd-backlight.service is enabled and will fight keyhue."
        warn "Disable it: sudo systemctl disable kbd-backlight.service (or re-run with --disable-aucc-unit)"
    fi
fi

cat <<EOF

keyhue installed.

  Device check:  keyhue list
  Open the GUI:  keyhue          (or "keyhue" in your app launcher)
  CLI examples:  keyhue static teal -b 60
                 keyhue effect wave --speed 6 --direction left

Log out and back in once so the udev permission applies to your session.
Your choice is saved to ~${TARGET_USER}/.config/keyhue/state.json and restored at boot and resume.
EOF
