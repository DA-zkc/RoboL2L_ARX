"""Build a reproducible, read-only example without local hardware, runs or secrets."""
import argparse
import hashlib
import io
import json
from pathlib import Path
import sys
import zipfile

ROOT = Path(__file__).resolve().parents[1]


def build():
    sys.path.insert(0, str(ROOT))
    from experiment_player.bundle import parse_bundle
    task = json.loads((ROOT/'examples/green-cube-to-plate.json').read_text(encoding='utf8'))
    if task['execution_policy'] != 'read_perceive_plan':
        raise ValueError('Expected a read-only preparation example')
    arm = 'ARX X5 dual'
    files = {'experiment.json': json.dumps(task, sort_keys=True).encode(),
             'TASK.md': (arm + ' preparation only. Use fresh observations. No motion or hand commands. '
                         'Do not report physical success.').encode()}
    for p in sorted((ROOT/'examples/cap').glob('*.py')):
        files['examples/'+p.name] = p.read_bytes()
    manifest = dict(schema='robol2l-experiment-bundle/v1', experiment='experiment.json',
                    context_files=['TASK.md'], guidance_files=[],
                    files={k:hashlib.sha256(v).hexdigest() for k,v in files.items()})
    files['manifest.json'] = json.dumps(manifest,sort_keys=True).encode()
    buf = io.BytesIO()
    with zipfile.ZipFile(buf,'w') as archive:
        for key, data in sorted(files.items()):
            archive.writestr(zipfile.ZipInfo(key),data)
    parse_bundle(buf.getvalue())
    return buf.getvalue()


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output',type=Path,default=ROOT/'green-cube-to-plate.zip')
    args = parser.parse_args()
    content = build()
    with args.output.open('xb') as stream:
        stream.write(content)
    print(args.output,hashlib.sha256(content).hexdigest())
