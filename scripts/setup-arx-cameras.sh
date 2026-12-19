#!/usr/bin/env bash
set -euo pipefail
# Limit access to the two Orbbec camera models installed at this station.
sudo tee /etc/udev/rules.d/69-robol2l-orbbec.rules >/dev/null <<'RULES'
SUBSYSTEM=="usb", ENV{DEVTYPE}=="usb_device", ATTR{idVendor}=="2bc5", ATTR{idProduct}=="0800|0840", GROUP="plugdev", MODE="0660", TAG+="uaccess"
SUBSYSTEM=="video4linux", ATTRS{idVendor}=="2bc5", ATTRS{idProduct}=="0800|0840", GROUP="plugdev", MODE="0660", TAG+="uaccess"
RULES
sudo udevadm control --reload-rules
sudo udevadm trigger --action=change --subsystem-match=usb --attr-match=idVendor=2bc5
for vendor in /sys/bus/usb/devices/*/idVendor; do
    [[ -r "$vendor" && "$(<"$vendor")" == 2bc5 ]] || continue
    device=${vendor%/idVendor}
    case "$(<"$device/idProduct")" in
        0800|0840) sudo udevadm trigger --action=change --subsystem-match=video4linux --parent-match="$(realpath "$device")" ;;
    esac
done
sudo udevadm settle
