"""Offline ARX workcell commissioning. No CAN, SDK, motor or camera calls."""
import argparse
import hashlib
import json
import math
import os
from pathlib import Path
import re
import tempfile
import uuid

ROOT = Path(__file__).resolve().parents[3]
SIDES = ('left', 'right')
PORTS = {'left': 'can1', 'right': 'can3'}
ROLES = ('global', 'left_wrist', 'right_wrist')
BASE = 'arx-x5-2023-dual'
RECOVERY = Path('/etc/robol2l-arx-can.json')


def read(path):
    return json.loads(Path(path).read_text(encoding='utf-8'))


def digest(obj):
    return hashlib.sha256(json.dumps(obj, sort_keys=True, allow_nan=False).encode()).hexdigest()


def save(path, obj):
    data = json.dumps(obj, indent=2, allow_nan=False) + '\n'
    with tempfile.NamedTemporaryFile('w', dir=path.parent, delete=False, encoding='utf-8') as stream:
        tmp = Path(stream.name)
        stream.write(data)
        stream.flush()
        os.fsync(stream.fileno())
    try:
        os.replace(tmp, path)
    finally:
        tmp.unlink(missing_ok=True)


def validate_ids(values, roles):
    if (not isinstance(values, dict) or set(values) != set(roles)
            or any(not isinstance(v, str) or not re.fullmatch('[A-Za-z0-9]{4,64}', v)
                   for v in values.values()) or len(set(values.values())) != len(roles)):
        raise ValueError('Expected unique alphanumeric serials for ' + ', '.join(roles))


def bindings(cfg):
    if (cfg.get('station') != BASE or cfg.get('schema') != 1 or cfg.get('motion_enabled') is not False
            or cfg.get('arms') != PORTS or not re.fullmatch('[a-f0-9]{32}', str(cfg.get('workcell_id')))):
        raise ValueError('Use a local ARX workcell created with workcell init')
    validate_ids(cfg.get('cameras'), ROLES)
    validate_ids(cfg.get('usb_can'), SIDES)
    return {PORTS[s]: '/dev/serial/by-id/usb-ARX_USB2CAN_' + cfg['usb_can'][s] + '-if00'
            for s in SIDES}


def identity(cfg):
    bindings(cfg)
    return digest({k: cfg[k] for k in ('workcell_id', 'arms', 'cameras', 'usb_can')})


def require_links(cfg):
    """Refuse aliases owned by the wrong slcand before creating an SDK handle."""
    import subprocess
    for port, device in bindings(cfg).items():
        if not Path(device).is_char_device():
            raise ValueError('Missing adapter: ' + device)
        match = subprocess.run(['pgrep', '-fx', '--', '/usr/bin/slcand -o -f -s8 ' + device + ' ' + port],
                               capture_output=True, text=True, timeout=3)
        if match.returncode or len(match.stdout.splitlines()) != 1:
            raise ValueError('Unverified USB-CAN binding: ' + port)


def initialize(path, cameras, adapters, reviewed):
    if not reviewed:
        raise ValueError('Confirm the SDK default load is suitable for attended commissioning first')
    cfg = read(ROOT / 'config/reference' / (BASE + '.json'))
    for key in ('payload', 'extrinsics', 'preview_sources', 'grasp_geometry', 'commissioning'):
        cfg.pop(key, None)
    cfg.update(cameras=cameras, usb_can=adapters, workcell_id=uuid.uuid4().hex,
               commissioning='commissioning.json', phase='calibration', sdk_load_reviewed=True)
    key = identity(cfg)
    path.mkdir(parents=True, exist_ok=False)
    save(path / 'commissioning.json', dict(ports=PORTS, grippers={}, workcell=key))
    # Strip every reference camera binding, generated filename and apparatus-specific transform.
    payload = read(ROOT / 'config/reference' / (BASE + '-payload.json'))
    for spec in payload['sides'].values():
        for name in ('camera_serial', 'calibration_session', 'T_link6_from_camera_optical',
                     'urdf_path', 'sha256'):
            spec.pop(name, None)
    payload['base_urdf'].pop('path')
    save(path / 'load-model.json', payload)
    save(path / 'calibration.json', cfg)
    return cfg


def positive(value):
    return type(value) in (float, int) and math.isfinite(value) and value > 0


def quality(report, limits):
    from cap_harness.geometry import matrix_to_pose
    from robol2l_deploy.platforms.arx.arx_calibration import make_board
    make_board(report['board'])
    if set(limits) != {'max_mm', 'max_deg', 'max_px', 'min_span_deg'} or not all(map(positive, limits.values())):
        raise ValueError('All four acceptance limits must be positive and finite')
    if report['convention'] != 'T_parent_from_child, translations in metres; optical frames use RGB axes':
        raise ValueError('Unexpected transform convention')
    import numpy as np
    for key in ['T_left_base_from_right_base', 'T_left_base_from_global_optical',
                'T_left_flange_from_left_wrist_optical', 'T_right_flange_from_right_wrist_optical']:
        matrix_to_pose(np.asarray(report['transforms'][key], dtype=float), frame='left_base')
    if set(report['errors']) != set((*SIDES, 'global')) or set(report['cross_view']) != set(SIDES):
        raise ValueError('Incomplete holdout metrics')
    for side in SIDES:
        values = report['errors'][side]
        if values['training'] < 9 or values['validation'] < 3:
            raise ValueError(side + ': need 12 poses including at least 3 held out')
        span = values['second_axis_span_deg']
        if not positive(span) or span < limits['min_span_deg']:
            raise ValueError(side + ': insufficient second-axis rotation diversity')
    for group in ('errors', 'cross_view'):
        for name, values in report[group].items():
            fields = dict(rms_mm='max_mm', max_mm='max_mm', rms_deg='max_deg', max_deg='max_deg')
            if group == 'errors':
                fields['worst_detection_px'] = 'max_px'
            for field, limit in fields.items():
                v = values[field]
                if type(v) not in (int, float) or not math.isfinite(v) or not 0 <= v <= limits[limit]:
                    raise ValueError(f'{group}.{name}.{field} outside acceptance limits')


def checked_batch(cfg, folder, limits):
    from robol2l_deploy.platforms.arx.arx_calibration import solve
    import numpy as np
    state, report = read(folder/'session.json'), read(folder/'extrinsics.json')
    if (report != state['report'] or report['session'] != state['id'] or report['binding'] != state['binding']
            or report['workcell'] != identity(cfg) or report['cameras'] != cfg['cameras']
            or report['ports'] != cfg['arms'] or report['board'] != state['board']):
        raise ValueError('Stale report or wrong workcell')
    ids = [row['id'] for row in state['samples']]
    if (ids != report['sample_ids'] or len(set(ids)) != len(ids)
            or any(not re.fullmatch('[a-f0-9]{32}', i) for i in ids)):
        raise ValueError('Invalid or duplicate sample IDs')
    samples = []
    for entry in state['samples']:
        sample = read(folder / (entry['id'] + '.json'))
        side = entry['side']
        if (sample['id'] != entry['id'] or side not in SIDES or sample['side'] != side
                or sample['wrist']['serial'] != cfg['cameras'][side + '_wrist']
                or sample['global']['serial'] != cfg['cameras']['global']):
            raise ValueError('Sample binding mismatch')
        samples.append(sample)
    quality(report, limits)
    refit = solve(samples)
    quality(dict(report, **refit), limits)
    for key, matrix in refit['transforms'].items():
        if not np.allclose(matrix, report['transforms'][key], atol=1e-9, rtol=0):
            raise ValueError('Saved transform disagrees with offline refit')
    return report


def verify(cfg, directory):
    key = identity(cfg)
    hand = read(directory / cfg['commissioning'])
    if hand.get('workcell') != key or hand['ports'] != PORTS or 'home' in hand:
        raise ValueError('Commissioning belongs to a different workcell or contains a legacy home')
    if cfg.get('phase') == 'calibration':
        if cfg.get('sdk_load_reviewed') is not True or any(k in cfg for k in ('payload', 'extrinsics')):
            raise ValueError('Invalid calibration-only profile')
        return
    if cfg.get('phase') != 'active':
        raise ValueError('Expected calibration or active profile')
    acceptance = cfg['acceptance']
    report = read(directory / cfg['extrinsics'])
    payload = read(directory / cfg['payload'])
    review = read(directory / cfg['review'])
    if (report['workcell'] != key or report['ports'] != PORTS or report['cameras'] != cfg['cameras']
            or digest(report) != acceptance['report'] or digest(payload) != acceptance['payload']
            or digest(hand) != acceptance['commissioning'] or digest(review) != acceptance['review']
            or review['report_sha256'] != digest(report) or review['workcell'] != key
            or digest(read(directory / cfg['grasp_geometry'])) != acceptance['geometry']):
        raise ValueError('Accepted workcell files changed; repeat commissioning')
    quality(report, review['limits'])
    for side in SIDES:
        if payload['sides'][side]['calibration_session'] != report['session']:
            raise ValueError('Payload calibration session mismatch')
    from robol2l_deploy.platforms.arx.adapters.arx_payload import PayloadModels
    PayloadModels(directory / cfg['payload'], PORTS, cfg['cameras'], report['transforms'])


def review_inputs(folder, batch):
    cfg = read(folder/'calibration.json')
    if cfg['phase'] != 'calibration':
        raise ValueError('Use the local calibration profile')
    verify(cfg, folder)
    hand = read(folder/'commissioning.json')
    for side in SIDES:
        tips = hand.get('grippers', {}).get(side, {})
        check = hand.get('gripper_validation', {}).get('sides', {}).get(side, {})
        measured = check.get('measured_rad', [])
        if (len(measured) < 2 or any(type(x) not in (int, float) or not 0 <= x <= .1 for x in measured)
                or check.get('status') != 'empty_closed_verified' or 'closed_rad' not in tips
                or check.get('command_rad') != tips['closed_rad']
                or not 0 <= tips['closed_rad'] <= 0.1 or not tips['closed_rad'] < tips['open_rad'] <= 5):
            raise ValueError(side + ': record and validate local gripper endpoints')
    report = read(batch/'extrinsics.json')
    if report.get('workcell') != identity(cfg):
        raise ValueError('Calibration batch belongs to a different workcell')
    model = read(folder/'load-model.json')
    geometry = read(ROOT/'config/reference'/(BASE + '-grasp-geometry.json'))
    record = dict(workcell=identity(cfg), report_sha256=digest(report), model_sha256=digest(model),
                  commissioning_sha256=digest(hand), geometry_sha256=digest(geometry))
    return cfg, hand, model, geometry, record


def activate(folder, batch, review):
    from robol2l_deploy.platforms.arx.adapters.arx_payload import compose_urdf, file_sha256
    cfg, hand, model, geometry, record = review_inputs(folder, batch)
    if any(review.get(k) != v for k, v in record.items()):
        raise ValueError('Review inputs changed; regenerate the review')
    if (review.get('load_and_tool_approved') is not True or not isinstance(review.get('operator'), str)
            or not review['operator'].strip() or not isinstance(review.get('independent_check'), str)
            or not review['independent_check'].strip()
            or review.get('independent_check_passed') is not True):
        raise ValueError('Document the independent check, operator and load/tool approval')
    report = checked_batch(cfg, batch, review['limits'])
    if digest(report) != record['report_sha256']:
        raise ValueError('Calibration changed during review')
    # Never write through a template path. Only publish the pointer after a full offline reload.
    base = (ROOT/'.robol2l/models/arx-x5-2023-payload/X5-2023-sdk.urdf').read_bytes()
    if hashlib.sha256(base).hexdigest() != model['base_urdf']['sha256']:
        raise ValueError('Unexpected base URDF')
    revision = Path('versions') / uuid.uuid4().hex
    dest = folder / revision
    dest.mkdir(parents=True)
    (dest/'sdk.urdf').write_bytes(base)
    model['base_urdf']['path'] = 'sdk.urdf'
    for side in SIDES:
        spec = model['sides'][side]
        spec.update(camera_serial=cfg['cameras'][side+'_wrist'], calibration_session=report['session'],
                    T_link6_from_camera_optical=report['transforms'][f'T_{side}_flange_from_{side}_wrist_optical'],
                    urdf_path=side+'.urdf')
        body, _ = compose_urdf(base, spec, model['camera'])
        output = dest / spec['urdf_path']
        output.write_bytes(body)
        spec['sha256'] = file_sha256(output)
    for name, value in dict(extrinsics=report, payload=model, commissioning=hand,
                            grasp_geometry=geometry, review=review).items():
        save(dest/(name+'.json'), value)
        cfg[name] = (revision / (name+'.json')).as_posix()
    cfg.update(phase='active', acceptance=dict(report=digest(report), payload=digest(model),
               commissioning=digest(hand), review=digest(review), geometry=digest(geometry)))
    verify(cfg, folder)
    history = folder / (revision.name + '.json')
    save(history, cfg)
    save(folder/'active.json', cfg)
    return history


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest='action', required=True)
    init = sub.add_parser('init')
    init.add_argument('directory', type=Path)
    init.add_argument('--cameras', nargs=3, required=True, metavar=('GLOBAL', 'LEFT_WRIST', 'RIGHT_WRIST'))
    init.add_argument('--can', nargs=2, required=True, metavar=('LEFT', 'RIGHT'))
    init.add_argument('--sdk-load-reviewed', action='store_true')
    for name in ('review', 'activate'):
        cmd = sub.add_parser(name)
        cmd.add_argument('directory', type=Path)
        cmd.add_argument('batch', type=Path)
        cmd.add_argument('review', type=Path)
    for name in ('check', 'can-map'):
        sub.add_parser(name).add_argument('station', type=Path)
    args = parser.parse_args()
    try:
        if args.action == 'init':
            cfg = initialize(args.directory, dict(zip(ROLES, args.cameras)), dict(zip(SIDES, args.can)),
                             args.sdk_load_reviewed)
            print(args.directory/'calibration.json', identity(cfg))
        elif args.action == 'review':
            *_, template = review_inputs(args.directory, args.batch)
            template.update(limits=dict(max_mm=None, max_deg=None, max_px=None, min_span_deg=None),
                            operator='', independent_check='', independent_check_passed=False, load_and_tool_approved=False)
            with args.review.open('x', encoding='utf-8') as out:
                json.dump(template, out, indent=2)
            print('Review the report, tool, payload model and independent check:', args.review)
        elif args.action == 'activate':
            print('Validated offline. Revision:', activate(args.directory, args.batch, read(args.review)))
            print('Explicitly select', args.directory/'active.json', 'after supported maintenance.')
        elif args.action == 'can-map':
            print(json.dumps(bindings(read(args.station))))
        else:
            cfg = read(args.station)
            verify(cfg, args.station.resolve().parent)
            print(json.dumps(dict(station=str(args.station.resolve()), workcell=identity(cfg),
                                  phase=cfg['phase'], cameras=cfg['cameras'], links=bindings(cfg),
                                  acceptance=cfg.get('acceptance')), indent=2))
    except (OSError, KeyError, TypeError, ValueError, RuntimeError) as exc:
        parser.exit(2, f'Workcell validation failed: {exc}\n')


if __name__ == '__main__':
    main()
