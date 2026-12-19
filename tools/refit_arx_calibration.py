"""Recompute ARX extrinsics from the poses and board detections in a saved batch."""

import argparse
import json
from pathlib import Path

from robol2l_deploy.platforms.arx.arx_calibration import SIDES, solve


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('batch', type=Path, help='Calibration batch directory containing session.json')
    args = parser.parse_args()
    batch = json.loads((args.batch / 'session.json').read_text(encoding='utf-8'))
    ids = [sample['id'] for sample in batch['samples']]
    if len(ids) != len(set(ids)) or any(not sample_id.isalnum() for sample_id in ids):
        parser.error('The batch contains invalid or repeated sample IDs.')
    samples = [
        json.loads((args.batch / f'{sample_id}.json').read_text(encoding='utf-8'))
        for sample_id in ids
    ]
    if any(sum(sample['side'] == side for sample in samples) < 12 for side in SIDES):
        parser.error('Record at least 12 poses on each arm.')
    result = solve(samples)
    print(json.dumps({
        'session': batch['id'],
        'binding': batch['binding'],
        'sample_ids': ids,
        **result,
    }, indent=2, allow_nan=False))


if __name__ == '__main__':
    main()
