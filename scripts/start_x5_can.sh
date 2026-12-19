#!/usr/bin/env bash
# Bring up the two ARX USB2CAN adapters on this PC. No motor commands are sent.
set -euo pipefail

project="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)"
station=${1:-${ROBOL2L_ARX_STATION:-$project/.robol2l/workcell/active.json}}
station=$(realpath -e -- "$station")
cd "$project"
map=$("$project/.venv/bin/python" -m robol2l_deploy.platforms.arx.workcell can-map "$station")
adapter_a=$(python3 -c 'import json,sys;print(json.loads(sys.argv[1])["can1"])' "$map")
adapter_b=$(python3 -c 'import json,sys;print(json.loads(sys.argv[1])["can3"])' "$map")
readonly adapter_a adapter_b
for interface in can1 can3; do
    device=$adapter_a
    if [[ $interface == can3 ]]; then device=$adapter_b; fi
    if [[ -e /sys/class/net/$interface ]] && ! pgrep -fx -- "/usr/bin/slcand -o -f -s8 $device $interface" >/dev/null; then
        echo "Unexpected owner for $interface" >&2
        exit 1
    fi
done

for adapter in "$adapter_a" "$adapter_b"; do
    if [[ ! -c $adapter ]]; then
        printf 'USB-CAN adapter not found: %s\n' "$adapter" >&2
        exit 1
    fi
done

sudo -v
if ! command -v slcand >/dev/null || ! command -v candump >/dev/null; then
    sudo apt-get install -y can-utils
fi
sudo modprobe slcan
sudo modprobe can_raw

start_can() {
    local adapter=$1 interface=$2 slcand_bin
    slcand_bin=/usr/bin/slcand

    if [[ -e /sys/class/net/$interface ]] &&
        ! pgrep -fx -- "$slcand_bin -o -f -s8 $adapter $interface" >/dev/null; then
        printf '%s already exists; verify its USB-CAN binding before continuing.\n' "$interface" >&2
        return 1
    fi

    if [[ ! -e /sys/class/net/$interface ]]; then
        sudo "$slcand_bin" -o -f -s8 "$adapter" "$interface"
        for _ in {1..30}; do
            [[ -e /sys/class/net/$interface ]] && break
            sleep 0.1
        done
    fi

    sudo ip link set dev "$interface" up
    ip -brief link show dev "$interface"
}

start_can "$adapter_a" can1
start_can "$adapter_b" can3
