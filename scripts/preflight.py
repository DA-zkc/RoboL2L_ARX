"""Read-only release, Ubuntu host and offline fixture checks. Never opens devices."""
import argparse
import ctypes
import hashlib
import json
import os
from pathlib import Path
import platform
import re
import runpy
import shutil
import subprocess
import sys
import tomllib

ROOT = Path(__file__).resolve().parents[1]
ARX = True
BRANCH = 'Deployment_ARX'
failed = []


def check(name, fn):
    try:
        info = fn()
        if info is False:
            raise ValueError('not satisfied')
        print('PASS', name, info if type(info) is str else '', flush=True)
    except Exception as exc:
        failed.append(name)
        print('FAIL', name, str(exc), flush=True)


def manifest(path):
    seen = set()
    for line in path.read_text(encoding='utf-8-sig').splitlines():
        digest, name = line.split('  ',1)
        p = ROOT/name
        if not p.resolve().is_relative_to(ROOT) or name in seen or p.is_symlink():
            raise ValueError('invalid manifest entry: '+name)
        seen.add(name)
        if hashlib.sha256(p.read_bytes()).hexdigest() != digest:
            raise ValueError('changed file: '+name)
    if 'scripts/preflight.py' not in seen or 'pyproject.toml' not in seen:
        raise ValueError('incomplete manifest')
    return str(len(seen))+' files'


def source():
    project = tomllib.loads((ROOT/'pyproject.toml').read_text())['project']
    if project['requires-python'] != '>=3.12,<3.13':
        raise ValueError('Python ABI declaration')
    for p in (ROOT/'config').rglob('*.json'):
        json.loads(p.read_bytes())
    for p in [ROOT/'config/dependencies/perception-lock.json'] + ([ROOT/'config/dependencies/arx-sdk-lock.json'] if ARX else []):
        lock = json.loads(p.read_bytes())
        for spec in [lock, *lock.values()]:
            if not isinstance(spec,dict):
                continue
            for key, size in [('commit',40), ('weights_sha256',64)]:
                if key in spec and not re.fullmatch('[0-9a-f]{'+str(size)+'}',spec[key]):
                    raise ValueError(str(p)+' '+key)
    for name in ('scripts','robol2l_deploy','cap_harness','experiment_player','examples','tests','studio','tools'):
        for p in (ROOT/name).rglob('*.py'):
            if 'build' not in p.parts:
                compile(p.read_bytes(),str(p),'exec')
    if ARX:
        compile((ROOT/'scripts/arx-codex').read_bytes(),'scripts/arx-codex','exec')
    upstream = json.loads((ROOT/'cap_harness/UPSTREAM.json').read_bytes())
    for name, expected in {**upstream['original_sha256'], **upstream['patched_sha256']}.items():
        if hashlib.sha256((ROOT/'cap_harness'/name).read_bytes()).hexdigest() != expected:
            raise ValueError('Shared API digest mismatch: '+name)
    bundle = runpy.run_path(str(ROOT/'scripts/build-green-bundle.py'))['build']
    if bundle() != bundle():
        raise ValueError('non-deterministic example')
    return BRANCH


def run(*cmd):
    subprocess.run(cmd, cwd=ROOT, env=dict(os.environ,PYTHONDONTWRITEBYTECODE='1',
                   PYTHONPATH=os.pathsep.join(filter(None, [str(ROOT), str(ROOT/'tests'), (os.environ.get('ARX5_SDK_DIR') or str(ROOT.parent/'ARX5_beta')) if ARX else None, os.environ.get('PYTHONPATH')]))), check=True, timeout=300)


def shell():
    paths = sorted((ROOT/'scripts').glob('*.sh'))
    if ARX:
        entry = ROOT/'scripts/arx-codex'
        if not os.access(entry, os.X_OK):
            raise ValueError('Restore execute permission with chmod u+x scripts/arx-codex')
    for p in paths:
        if b'\r' in p.read_bytes():
            raise ValueError('CRLF: '+str(p))
        run('bash','-n',str(p))
    return str(len(paths))+' scripts'


def host():
    release = platform.freedesktop_os_release()
    return (release['ID']=='ubuntu' and release['VERSION_ID']=='24.04'
            and platform.machine()=='x86_64' and os.geteuid()!=0)


def orbbec():
    path = Path(os.getenv('ORBBEC_ROOT') or ROOT/'vendor/orbbec')
    return path.is_absolute() and (path/'include').is_dir() and (path/'lib/libOrbbecSDK.so').is_file()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--manifest',type=Path)
    parser.add_argument('--host',action='store_true',help='Check Ubuntu prerequisites before control installation')
    parser.add_argument('--software',action='store_true',help='Run fixture tests using this interpreter')
    args = parser.parse_args()
    print('Branch',BRANCH,'Python',sys.version.split()[0])
    check('CPython 3.12',lambda: sys.implementation.name=='cpython' and sys.version_info[:2]==(3,12))
    if args.manifest:
        check('SHA256',lambda: manifest(args.manifest))
    else:
        print('SKIP hashes (no --manifest)')
    check('source, locks and example import',source)
    if sys.platform=='linux':
        check('bash syntax',shell)
    else:
        print('SKIP Bash syntax (requires Linux Bash)')
    if args.host:
        check('Ubuntu 24.04 x86_64 non-root user',host)
        for tool in ['git','g++','make','bash'] + (['curl'] if ARX else ['cmake']):
            check(tool,lambda: bool(shutil.which(tool)))
        check('venv bootstrap',lambda:run(sys.executable,'-m','ensurepip','--version'))
        check('worker isolation library',lambda:ctypes.CDLL('libseccomp.so.2'))
        if not ARX:
            check('Orbbec include and runtime library',orbbec)
            print('SKIP native link check until CMake configuration')
        elif 'ARX5_SDK_DIR' in os.environ:
            check('absolute SDK location',lambda: Path(os.environ['ARX5_SDK_DIR']).is_absolute())
    else:
        print('SKIP Ubuntu prerequisites (use --host)')
    if args.software:
        if ARX:
            check('locked reference models',lambda:run(sys.executable,'-B','tools/prepare_arx_models.py','--offline'))
        check('pip dependencies',lambda: run(sys.executable,'-m','pip','check'))
        modules = ['test_architecture','test_release_contract','test_workcell','test_physical_session',
                   'test_deployment.DeploymentTests.test_plan_start_binding_mutation_and_single_use',
                   'test_numeric_policy_removal.NumericPolicyRemovalTests.test_old_plan_changed_start_and_explicit_repeat_rejected',
                   'test_numeric_policy_removal.NumericPolicyRemovalTests.test_program_source_has_no_project_size_cap']
        modules += (['test_arx_model_preparation','test_release_collision','test_arx_station_setup','test_arx_calibration','test_emergency_stop',
                     'test_arx_dual.DualARXTests.test_bad_peer_and_stale_idle_arm_block_before_dispatch']
                    if ARX else ['test_launcher_credentials','test_gripper_release','test_perception_deployment.PerceptionTests'])
        check('fixture tests',lambda:run(sys.executable,'-m','unittest','-v',*modules))
        check('studio tests',lambda:run('node','--test',*map(str,sorted((ROOT/'studio/tests').glob('*.test.mjs')))))
    else:
        print('SKIP offline fixture tests (use --software after installing dependencies)')
    print('SKIP GPU, SDK hardware, cameras, network, motion and stop validation (separate commissioning)')
    if failed:
        print('Resolve failures before continuing:',', '.join(failed))
        return 1
    print('Requested checks passed. This does not authorize motion.')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())

