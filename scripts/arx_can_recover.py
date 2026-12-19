#!/usr/bin/python3
"""Root-owned helper: recover only this workstation's two named USB-CAN links.

Installed as a fixed systemd oneshot. No SDK, motor command, shell, user-supplied
path or general command execution. The Runtime coordinator stops the controllers
with the operator's support confirmation before requesting this service.
"""
import argparse
import json
import os
from pathlib import Path
import signal
import stat
import subprocess
import time

import re

MAP = Path('/etc/robol2l-arx-can.json')


def load_bindings(path=MAP):
    mapping = json.loads(path.read_text())
    if (not isinstance(mapping, dict) or set(mapping) != {'can1', 'can3'} or
            any(not isinstance(device, str) or not re.fullmatch(
                '/dev/serial/by-id/usb-ARX_USB2CAN_[a-zA-Z0-9]{4,64}-if00', device)
                for device in mapping.values()) or mapping['can1'] == mapping['can3']):
        raise ValueError('invalid_fixed_can_bindings')
    return mapping


def matches(argv, device, interface):
    return (len(argv) >= 3 and Path(argv[0]).name == 'slcand' and
            argv[-2:] == [device, interface] and
            all(arg in ('-F','-o','-f','-s8') for arg in argv[1:-2]))


def owners(device, interface):
    result=[]
    for path in Path('/proc').glob('[0-9]*/cmdline'):
        try:
            args=path.read_bytes().rstrip(b'\0').decode().split('\0')
            if matches(args,device,interface) and (path.parent/'exe').resolve() == Path('/usr/bin/slcand'):
                result.append(int(path.parent.name))
        except (OSError,UnicodeError): pass
    return result


def run(*args):
    return subprocess.run(args,check=True,capture_output=True,text=True,timeout=5).stdout


def recover(interface):
    device=load_bindings()[interface]
    if not stat.S_ISCHR(Path(device).stat().st_mode): raise RuntimeError('bound_usb_can_device_missing')
    path=Path('/sys/class/net')/interface
    pids=owners(device,interface)
    if path.exists() and not pids: raise RuntimeError('can_interface_has_unrecognized_owner')
    if path.exists() and len(pids)==1 and int((path/'flags').read_text(),16)&1:
        return dict(interface=interface,status='already_up',changed=False)
    for pid in pids:
        try:
            fd=os.pidfd_open(pid)
        except ProcessLookupError:
            continue
        try:
            if pid in owners(device,interface): signal.pidfd_send_signal(fd,signal.SIGTERM)
        except ProcessLookupError:
            pass
        finally:
            os.close(fd)
    deadline=time.monotonic()+3
    while owners(device,interface) and time.monotonic()<deadline: time.sleep(.05)
    # Do not layer a new serial owner over a process that did not exit.
    if owners(device,interface): raise RuntimeError('previous_slcand_exit_unconfirmed')
    deadline=time.monotonic()+3
    while path.exists() and time.monotonic()<deadline: time.sleep(.05)
    if path.exists(): raise RuntimeError('previous_can_interface_still_present')
    run('/usr/bin/slcand','-o','-f','-s8',device,interface)
    deadline=time.monotonic()+3
    while not path.exists() and time.monotonic()<deadline: time.sleep(.05)
    if not path.exists(): raise RuntimeError('can_interface_not_created')
    run('/usr/sbin/ip','link','set','dev',interface,'up')
    if not int((path/'flags').read_text(),16)&1: raise RuntimeError('can_interface_not_up')
    return dict(interface=interface,status='up',changed=True)


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('interface',choices=('can1','can3'))
    args=parser.parse_args()
    if os.geteuid()!=0: raise RuntimeError('fixed_can_recovery_service_requires_root')
    print(json.dumps(recover(args.interface)))


if __name__=='__main__': main()
