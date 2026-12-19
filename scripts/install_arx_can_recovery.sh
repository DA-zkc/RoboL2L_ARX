#!/usr/bin/env bash
# Install fixed units; do not start, stop, enable, or reconfigure CAN links.
set -euo pipefail
[[ $EUID -eq 0 ]] || { printf 'Run this installer as root.\n' >&2; exit 1; }
[[ ${1:-} =~ ^[a-z_][a-z0-9_-]*$ ]] || { printf 'Expected one local user name.\n' >&2; exit 1; }
id "$1" >/dev/null
# Read the unprivileged, prevalidated JSON via stdin. Never run station code as root.
fixed_map=$(mktemp /etc/.robol2l-arx-can.XXXXXXXX)
trap 'rm -f "$fixed_map"' EXIT
cat >"$fixed_map"
readonly script_dir="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
/usr/bin/python3 -I -c 'import runpy,sys,pathlib; runpy.run_path(sys.argv[1])["load_bindings"](pathlib.Path(sys.argv[2]))' "$script_dir/arx_can_recover.py" "$fixed_map"
chmod 0644 "$fixed_map"
readonly source_dir="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
for binary in /usr/bin/slcand /usr/sbin/ip /usr/sbin/modprobe /usr/bin/systemctl /usr/sbin/visudo; do
  [[ -x $binary ]] || { printf 'Required tool missing: %s\n' "$binary" >&2; exit 1; }
done
mv -fT "$fixed_map" /etc/robol2l-arx-can.json
install -d -m 0755 /usr/local/libexec
install -o root -g root -m 0755 "$source_dir/arx_can_recover.py" /usr/local/libexec/robol2l-can-recover
for interface in can1 can3; do
  cat >"/etc/systemd/system/robol2l-$interface-recover.service" <<EOF
[Unit]
Description=Recover fixed ARX USB-CAN $interface
[Service]
Type=oneshot
ExecStartPre=/usr/sbin/modprobe slcan
ExecStartPre=/usr/sbin/modprobe can_raw
ExecStart=/usr/local/libexec/robol2l-can-recover $interface
TimeoutStartSec=25
# slcand remains the serial owner after the oneshot helper exits.
KillMode=process
EOF
  chmod 0644 "/etc/systemd/system/robol2l-$interface-recover.service"
done
policy_file=$(mktemp)
trap 'rm -f "$policy_file"' EXIT
printf '%s ALL=(root) NOPASSWD: /usr/bin/systemctl start robol2l-can1-recover.service, /usr/bin/systemctl start robol2l-can3-recover.service\n' "$1" >"$policy_file"
/usr/sbin/visudo -cf "$policy_file"
install -o root -g root -m 0440 "$policy_file" /etc/sudoers.d/robol2l-can-recovery
/usr/bin/systemctl daemon-reload
printf 'Installed fixed CAN recovery units; no link or robot action was performed.\n'
