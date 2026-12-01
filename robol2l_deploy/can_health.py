"""Read link flags; invoke only the installed fixed CAN recovery units."""
from pathlib import Path
import subprocess


def snapshot(ports):
    result={}
    for side, interface in ports.items():
        try:
            flags=int((Path('/sys/class/net')/interface/'flags').read_text(),16)
            result[side]=dict(interface=interface,present=True,up=bool(flags&1))
        except (OSError,ValueError): result[side]=dict(interface=interface,present=False,up=False)
    return result


def require_installed(interfaces):
    for interface in sorted(set(interfaces)):
        if interface not in ('can1','can3'): raise ValueError('unrecognized_can_interface')
        unit='robol2l-'+interface+'-recover.service'
        if not (Path('/etc/systemd/system')/unit).is_file():
            raise RuntimeError('fixed_can_recovery_service_not_installed')


def recover(interfaces):
    require_installed(interfaces)
    rows={}
    for interface in sorted(set(interfaces)):
        unit='robol2l-'+interface+'-recover.service'
        result=subprocess.run(['/usr/bin/sudo','-n','/usr/bin/systemctl','start',unit],
                              capture_output=True,text=True,timeout=30)
        if result.returncode: raise RuntimeError('can_recovery_failed_'+interface+'; inspect '+unit)
        rows[interface]=dict(service=unit,accepted=True)
    return rows
