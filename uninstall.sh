#!/usr/bin/env bash
# keyhue uninstaller: sudo ./uninstall.sh
# Removes everything install.sh added. Your saved state in
# ~/.config/keyhue/ is left in place.
set -euo pipefail

[[ $EUID -eq 0 ]] || { echo "run as root: sudo $0" >&2; exit 1; }

if command -v systemctl >/dev/null; then
    shopt -s nullglob
    for link in /etc/systemd/system/*.wants/keyhue-restore@*.service; do
        systemctl disable "$(basename "$link")" >/dev/null || true
    done
    shopt -u nullglob
    rm -f /etc/systemd/system/keyhue-restore@.service
    systemctl daemon-reload || true
fi

rm -f /etc/udev/rules.d/70-keyhue.rules
udevadm control --reload-rules || true

rm -f /usr/local/share/applications/keyhue.desktop
rm -f /usr/local/bin/keyhue
rm -rf /opt/keyhue

echo "keyhue removed. Saved state (~/.config/keyhue/) was kept; delete it if you like."
