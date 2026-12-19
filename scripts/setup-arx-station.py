"""在 Ubuntu 新机上配置原工作站的双臂、相机、Codex 和 SAM3。"""
import argparse
import fcntl
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / '.robol2l'
CONTROL = ROOT / '.venv/bin/python'
LOCK = ROOT / 'config/dependencies/perception-lock.json'
STATION = Path(os.environ.get('ROBOL2L_ARX_STATION') or DATA / 'workcell/calibration.json')


def run(*args, **kwargs):
    return subprocess.run(args, cwd=ROOT, check=True, **kwargs)


def system():
    run('sudo', 'apt-get', 'update')
    run('sudo', 'apt-get', 'install', '-y', 'git', 'curl', 'python3.12-venv',
        'python3.12-dev', 'build-essential', 'linux-libc-dev', 'libgl1', 'libseccomp2',
        'libglib2.0-0', 'can-utils', 'iproute2', 'udev', 'kmod', 'procps', 'npm')


def base():
    run('bash', 'scripts/setup-arx.sh')


def codex():
    from_env = os.environ.get('ROBOL2L_CODEX_BIN')
    if from_env:
        cli = from_env
    else:
        tool = DATA / 'tools/codex'
        cli = tool / 'node_modules/.bin/codex'
        if not cli.exists() or run(cli, '--version', capture_output=True, text=True).stdout.strip() != 'codex-cli 0.171.0':
            run('npm', 'install', '--prefix', tool, '--save-exact', '@openai/codex@0.171.0')
    entry = ROOT / 'scripts/arx-codex'
    if not from_env and not os.access(entry, os.X_OK):
        entry.chmod(entry.stat().st_mode | 0o100)
    check = [CONTROL, '-c', 'from robol2l_deploy.cap.codex_model import availability; '
             'raise SystemExit(0 if availability()["ready"] else 1)']
    if subprocess.run(check, cwd=ROOT).returncode:
        print('请用目标电脑运行控制台的用户完成官方 ChatGPT 登录。', flush=True)
        choice = input('回车使用浏览器；远程终端请输入 d 使用设备码：').strip().lower()
        if choice not in ('', 'd'):
            raise ValueError('请输入回车或 d。')
        run(cli, 'login', *(['--device-auth'] if choice == 'd' else []))
    run(*check)
    print('控制台已识别 ChatGPT 登录。')


def sha256(path):
    with path.open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def configure_weights(folder, spec):
    folder.mkdir(parents=True, exist_ok=True)
    manifest = folder / 'weights.json'
    entries = json.loads(manifest.read_text()) if manifest.exists() else {}
    override = os.environ.get('ROBOL2L_SAM3_CHECKPOINT')
    path = Path(override).expanduser().resolve(strict=True) if override else folder / 'sam3.pt'
    digest = spec['weights_sha256']
    previous = entries.get('sam3', {}).get('path')
    if not override and previous and Path(previous).is_file() and sha256(Path(previous)) == digest:
        path = Path(previous).resolve()
    elif not path.is_file() or sha256(path) != digest:
        if override:
            raise ValueError('指定的 SAM3 文件 SHA-256 与锁定版本不符。')
        part = folder / 'sam3.pt.part'
        if not part.is_file() or sha256(part) != digest:
            run('curl', '--fail', '--location', '--retry', '3', '--connect-timeout', '30',
                '--speed-time', '120', '--speed-limit', '1', '--continue-at', '-',
                '--output', part, spec['weights_url'])
            if sha256(part) != digest:
                part.unlink()
                raise ValueError('下载内容 SHA-256 不匹配；重新运行 sam3 步骤将重新下载。')
        part.replace(path)
    entries['sam3'] = dict(path=str(path), sha256=digest)
    with tempfile.NamedTemporaryFile(mode='w', dir=folder, delete=False) as stream:
        json.dump(entries, stream, indent=2)
        stream.write('\n')
    Path(stream.name).replace(manifest)


def wait_for_sam3(port):
    client = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    url = f'http://127.0.0.1:{port}'
    deadline = time.monotonic() + 180
    while time.monotonic() < deadline:
        try:
            with client.open(url + '/healthz', timeout=2) as response:
                ready = json.load(response).get('weights_loaded') is True
            if ready:
                with client.open(url + '/openapi.json', timeout=2) as response:
                    if json.load(response)['info']['title'] != 'cap-harness SAM3 provider':
                        raise ValueError('SAM3 端口被其他服务占用。')
                return
        except (urllib.error.URLError, TimeoutError, ConnectionError):
            pass
        time.sleep(1)
    raise ValueError('SAM3 未就绪，请查看 .robol2l/perception/sam3.log。')


def sam3():
    lock = json.loads(LOCK.read_text())
    spec = lock['sam3']
    vendor = ROOT / 'vendor' / spec['vendor']
    if not vendor.exists():
        vendor.parent.mkdir(exist_ok=True)
        run('git', 'clone', '--no-checkout', spec['repository'], vendor)
        run('git', '-C', vendor, 'checkout', '--detach', spec['commit'])
    head = run('git', '-C', vendor, 'rev-parse', 'HEAD', capture_output=True, text=True)
    if head.stdout.strip() != spec['commit']:
        raise ValueError(f'请检查 {vendor}，需要的提交为 {spec["commit"]}。')
    run('git', '-C', vendor, 'diff', '--quiet', 'HEAD', '--')
    env = DATA / 'venv-sam3'
    py = env / 'bin/python'
    if not py.exists():
        run(CONTROL, '-m', 'venv', '--without-pip', env)
    pip = [CONTROL, '-m', 'pip', '--python', py, 'install']
    cuda = lock['torch'].split('+')[1]
    run(*pip, '--index-url', f'https://download.pytorch.org/whl/{cuda}',
        'torch==' + lock['torch'], 'torchvision==' + lock['torchvision'])
    run(py, '-c', 'import torch; raise SystemExit(0 if torch.cuda.is_available() else '
        '"CUDA 不可用，请检查目标电脑的 NVIDIA 驱动与 PyTorch CUDA 版本。")')
    run(*pip, '-r', 'config/dependencies/arx-sam3-requirements.txt', '-e', vendor)
    run(CONTROL, '-m', 'pip', '--python', py, 'check')
    run(py, '-c', 'from cap_harness.providers.sam3 import service')
    configure_weights(DATA / 'perception', spec)
    run(CONTROL, '-c', 'from robol2l_deploy.providers.services import ensure_local_services; '
        'ensure_local_services()')
    wait_for_sam3(spec['port'])
    print('SAM3 权重哈希已验证，本地服务报告模型已加载。')


def probe_camera(serial):
    from robol2l_deploy.platforms.arx.adapters.orbbec_pair import OrbbecBus, OrbbecSource
    source = OrbbecSource(serial, OrbbecBus())
    try:
        source.open()
        frame = source.read()
        print(f'{serial} RGB-D {frame.rgb.shape[1]}×{frame.rgb.shape[0]}', flush=True)
    finally:
        source.close()


def devices():
    from robol2l_deploy.platforms.arx.workcell import bindings, read
    cfg = read(STATION)
    if not STATION.is_absolute():
        raise ValueError('Set an absolute ROBOL2L_ARX_STATION path')
    bindings(cfg)
    print('Verify supported arms, exclusive ownership, camera roles and left/right USB IDs.')
    print(STATION, cfg['arms'], bindings(cfg), cfg['cameras'])
    if input('Type YES to configure CAN and open cameras: ').strip() != 'YES':
        raise ValueError('Device setup cancelled')
    run(CONTROL, '-m', 'robol2l_deploy.platforms.arx.workcell', 'check', STATION)
    run('bash', 'scripts/start_x5_can.sh', str(STATION))
    for side, interface in cfg['arms'].items():
        if not int((Path('/sys/class/net') / interface / 'flags').read_text(), 16) & 1:
            raise ValueError(f'{side} {interface} 未启用。')
    run('bash', 'scripts/setup-arx-cameras.sh')
    user = run('id', '-un', capture_output=True, text=True).stdout.strip()
    groups = run('id', '-nG', user, capture_output=True, text=True).stdout.split()
    if 'plugdev' not in groups:
        run('sudo', 'usermod', '-aG', 'plugdev', user)
        print('已加入 plugdev。若当前会话仍无权限，请退出并重新登录，再从 devices 步骤继续。')
    for role, serial in cfg['cameras'].items():
        print(f'读取 {role} ({serial})', flush=True)
        run(CONTROL, '-m', 'scripts.setup-arx-station', '--probe-camera', serial, timeout=30)


STEPS = dict(system=system, base=base, codex=codex, sam3=sam3, devices=devices)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--from', dest='start', choices=STEPS, default='system', help='从指定步骤继续')
    parser.add_argument('--probe-camera', help=argparse.SUPPRESS)
    parser.add_argument('--api-only', action='store_true', help='Skip subscription login; install your provider CLI separately')
    parser.add_argument('--software-only', action='store_true',
                        help='Stop after the base installation, before login, GPU setup or device access')
    args = parser.parse_args()
    if args.software_only and args.start not in ('system','base'):
        parser.error('--software-only accepts only --from system or --from base')
    if args.probe_camera:
        probe_camera(args.probe_camera)
        return
    if os.geteuid() == 0:
        parser.exit(1, '请以普通用户启动向导。\n')
    DATA.mkdir(exist_ok=True)
    with (DATA / 'setup-station.lock').open('a') as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            parser.exit(1, '另一个新机安装向导正在运行。\n')
        order = list(STEPS)
        for step in order[order.index(args.start):]:
            if args.software_only and step == 'codex':
                print('Base installed. Login, perception and device setup skipped.')
                return
            if step == 'codex' and args.api_only:
                continue
            print(f'\n[{step}]', flush=True)
            try:
                STEPS[step]()
            except (ValueError, OSError, EOFError, subprocess.SubprocessError) as exc:
                parser.exit(1, f'{exc}\n处理后继续：bash scripts/setup-arx.sh --station --from {step}\n')
    print('Device setup finished. Follow docs/workcell.md for commissioning and explicit profile selection.')


if __name__ == '__main__':
    main()
