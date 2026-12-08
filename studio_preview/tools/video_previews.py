"""Generate browser playback copies from finalized camera receipts. No hardware or HTTP access."""
import argparse
import json
import os
from pathlib import Path
import re
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parents[2] / '.franka-player/panel/experiments'
CAMERA = re.compile(r'camera-[A-Za-z0-9_-]+\.mp4\Z')
RUN = re.compile(r'[a-f0-9]{32}\Z')


def receipts(node):
    if isinstance(node, list):
        for item in node:
            yield from receipts(item)
    elif isinstance(node, dict):
        for item in (node.get('videos') or {}).values() if isinstance(node.get('videos'), dict) else ():
            if not isinstance(item, dict):
                continue
            name, frames = item.get('file'), item.get('frames')
            if (item.get('written') is True and isinstance(name, str) and CAMERA.fullmatch(name)
                    and type(frames) is int and frames > 0):
                yield name, frames
        for item in node.values():
            if isinstance(item, (dict, list)):
                yield from receipts(item)


def preview_path(src):
    return src.with_suffix('.browser.mp4')


def current(src, dst):
    return (dst.is_file() and not dst.is_symlink() and dst.stat().st_size > 0
            and dst.stat().st_mtime_ns >= src.stat().st_mtime_ns)


def convert(src, frames, work):
    dst = preview_path(src)
    if not src.is_file() or src.is_symlink() or current(src, dst):
        return False
    before = src.stat()
    # Publish only a complete preview. Temporary encodes are outside all run ZIPs.
    with tempfile.NamedTemporaryFile(dir=work, suffix='.mp4', delete=False) as f:
        tmp = Path(f.name)
    try:
        subprocess.run(['ffmpeg','-nostdin','-loglevel','error','-y','-threads','1',
            '-i',str(src),'-map','0:v:0','-an','-c:v','libx264','-threads','1','-preset','veryfast',
            '-crf','19','-pix_fmt','yuv420p','-g','20','-movflags','+faststart',str(tmp)],
            check=True, timeout=600)
        probe = subprocess.check_output(['ffprobe','-v','error','-select_streams','v:0',
            '-show_entries','stream=codec_name,nb_frames','-of','json',str(tmp)],timeout=10)
        stream, = json.loads(probe)['streams']
        if stream['codec_name'] != 'h264' or int(stream['nb_frames']) != frames:
            raise ValueError('preview frame count or codec mismatch')
        after = src.stat()
        if (before.st_ino, before.st_size, before.st_mtime_ns) != (after.st_ino, after.st_size, after.st_mtime_ns):
            return False
        os.replace(tmp, dst)
        return True
    finally:
        tmp.unlink(missing_ok=True)


def scan(root):
    work = root.parent / '.video-preview-tmp'
    work.mkdir(mode=0o700, exist_ok=True)
    failures=0
    for folder in sorted((p.parent for p in root.glob('*/experiment.json')),
                         key=lambda p:(p/'experiment.json').stat().st_mtime_ns, reverse=True):
        if not RUN.fullmatch(folder.name) or folder.is_symlink() or not folder.is_dir():
            continue
        try:
            pending = {p.name for p in folder.glob('camera-*.mp4')
                       if CAMERA.fullmatch(p.name) and not p.is_symlink() and not current(p, preview_path(p))}
            if not pending:
                continue
            record = json.loads((folder/'experiment.json').read_text())
            if record.get('session_id') != folder.name or record.get('synthetic') is not False:
                continue
            for name, frames in dict(receipts(record)).items():
                if name in pending:
                    try:
                        convert(folder/name, frames, work)
                    except (OSError, ValueError, KeyError, subprocess.SubprocessError) as exc:
                        print(f'{folder.name}/{name}: {exc}', flush=True)
                        failures+=1
        except (OSError,ValueError) as exc:
            print(f'{folder.name}: {exc}', flush=True)
            failures+=1
    return failures


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--root', type=Path, default=ROOT)
    raise SystemExit(bool(scan(parser.parse_args().root)))
