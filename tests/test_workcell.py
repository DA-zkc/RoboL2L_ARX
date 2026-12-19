"""Hardware-free commissioning, activation and rollback regression tests."""
import json
from pathlib import Path
import runpy
import tempfile
import unittest
from unittest.mock import patch
from uuid import uuid4

import numpy as np
from scipy.spatial.transform import Rotation

from robol2l_deploy.platforms.arx import workcell as wc
from robol2l_deploy.platforms.arx.arx_calibration import solve, transform


def fixture(folder, name='A', count=12):
    cell, batch = folder / ('local station ' + name), folder / ('capture ' + name)
    cameras = {k: name + k.replace('_', '') for k in wc.ROLES}
    cfg = wc.initialize(cell, cameras, {k: name + k for k in wc.SIDES}, True)
    hands = wc.read(cell/'commissioning.json')
    hands.update(grippers={s: dict(open_rad=1., closed_rad=.04) for s in wc.SIDES},
                 gripper_validation=dict(sides={s: dict(command_rad=.04, status='empty_closed_verified',
                                                       measured_rad=[.04, .04]) for s in wc.SIDES}))
    wc.save(cell/'commissioning.json', hands)
    batch.mkdir()
    rng = np.random.default_rng(ord(name))
    rows = []
    for side in wc.SIDES:
        for _ in range(count):
            q = transform(Rotation.from_rotvec(rng.normal(size=3)*.25).as_matrix(), rng.normal(size=3)*.1)
            row = dict(id=uuid4().hex, side=side, T_base_from_flange=q.tolist(),
                       wrist=dict(serial=cameras[side+'_wrist'], rms_px=.1,
                                  T_camera_from_board=np.linalg.inv(q).tolist()))
            row['global'] = dict(serial=cameras['global'], rms_px=.1, T_camera_from_board=np.eye(4).tolist())
            rows.append(row)
            wc.save(batch/(row['id']+'.json'), row)
    report = dict(solve(rows), workcell=wc.identity(cfg), binding='fixture', cameras=cameras,
                  session=uuid4().hex, ports=wc.PORTS, sample_ids=[r['id'] for r in rows],
                  board=dict(cols=14, rows=9, square_mm=20, marker_mm=15, dictionary='DICT_5X5_100'))
    wc.save(batch/'extrinsics.json', report)
    wc.save(batch/'session.json', dict(id=report['session'], binding='fixture', board=report['board'],
            report=report, samples=[dict(id=r['id'], side=r['side']) for r in rows]))
    review = wc.review_inputs(cell, batch)[-1]
    review.update(load_and_tool_approved=True, independent_check_passed=True, operator='fixture', independent_check='synthetic test only',
                  limits=dict(max_mm=1., max_deg=1., max_px=1., min_span_deg=2.))
    return cell, batch, review


class WorkcellTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.cell, self.batch, self.review = fixture(self.root)

    def test_two_cells_and_cross_binding(self):
        other, batch, review = fixture(self.root, 'B')
        for cell, captures, approval in [(self.cell, self.batch, self.review), (other, batch, review)]:
            wc.activate(cell, captures, approval)
            cfg = wc.read(cell/'active.json')
            wc.verify(cfg, cell)
            self.assertNotIn('home', wc.read(cell/cfg['commissioning']))
            self.assertEqual(wc.read(cell/cfg['payload'])['sides']['left']['camera_serial'],
                             cfg['cameras']['left_wrist'])
        with self.assertRaises(ValueError):
            wc.activate(self.cell, batch, review)
        with self.assertRaises(ValueError):
            wc.verify(wc.read(other/'active.json') | {'usb_can': {'left':'new1','right':'new2'}}, other)

    def test_no_holdout(self):
        with self.assertRaisesRegex(ValueError, '12 poses'):
            wc.activate(*fixture(self.root, 'C', 3))

    def test_limits_and_independent_review(self):
        for change in [dict(independent_check_passed=False), dict(operator=''), dict(load_and_tool_approved=False), dict(independent_check=''),
                       dict(limits=self.review['limits'] | {'max_mm':float('nan')}),
                       dict(limits=self.review['limits'] | {'max_px':.05}),
                       dict(limits=self.review['limits'] | {'min_span_deg':1000.})]:
            with self.subTest(change=change), self.assertRaises(ValueError):
                wc.activate(self.cell, self.batch, self.review | change)
        self.assertFalse((self.cell/'active.json').exists())

    def test_changed_sample_is_refitted(self):
        sample = self.batch / (wc.read(self.batch/'extrinsics.json')['sample_ids'][3] + '.json')
        row = wc.read(sample)
        row['wrist']['T_camera_from_board'][0][3] += .025
        wc.save(sample, row)
        with self.assertRaisesRegex(ValueError, 'acceptance limits'):
            wc.activate(self.cell, self.batch, self.review)

    def test_invalid_urdf_and_interrupted_publish(self):
        first = wc.activate(self.cell, self.batch, self.review)
        original = wc.read(first)
        replace = wc.os.replace
        def fail(src, dst):
            if dst.name == 'active.json':
                raise OSError('simulated publication failure')
            return replace(src, dst)
        with patch.object(wc.os, 'replace', side_effect=fail), self.assertRaises(OSError):
            wc.activate(self.cell, self.batch, self.review)
        self.assertEqual(wc.read(self.cell/'active.json'), original)
        wc.verify(original, self.cell)
        second = wc.activate(self.cell, self.batch, self.review)
        (self.cell/wc.read(second)['payload']).with_name('left.urdf').write_bytes(b'bad')
        with self.assertRaisesRegex(ValueError, 'payload_generated_urdf_changed'):
            wc.verify(wc.read(second), self.cell)
        wc.verify(original, self.cell)

    def test_mapping(self):
        cfg = wc.read(self.cell/'calibration.json')
        helper = runpy.run_path(str(wc.ROOT/'scripts/arx_can_recover.py'))
        path = self.root/'map.json'
        mapping = wc.bindings(cfg)
        wc.save(path, mapping)
        self.assertEqual(helper['load_bindings'](path), mapping)
        for invalid in ['../fake', mapping['can3']]:
            wc.save(path, mapping | {'can1':invalid})
            with self.assertRaises(ValueError):
                helper['load_bindings'](path)
        for bad in [{'left':'SAME','right':'SAME'}, {'left':'FAKE'}, {'left':'a/b/c','right':'CAN2'}]:
            with self.assertRaises(ValueError):
                wc.bindings(cfg | {'usb_can':bad})

    def test_adapter_and_calibration_interlock(self):
        from robol2l_deploy.platforms.arx.adapters.arx_dual import DualARXStation
        from robol2l_deploy.runtime import StationRuntime
        from robol2l_deploy.physical import authorize
        adapter = DualARXStation.from_file(self.cell/'calibration.json')
        self.assertTrue(adapter.calibration_only)
        rt = StationRuntime(adapter, self.root/'runtime')
        with self.assertRaisesRegex(ValueError, 'calibration_only'):
            authorize(rt, 'experiment', 'fixture')
        rt.allow_motion = True
        self.assertFalse(rt._dispatch('execute_trajectory', lambda: self.fail('unexpected dispatch')).ok)
        wc.activate(self.cell, self.batch, self.review)
        active = DualARXStation.from_file(self.cell/'active.json')
        self.assertFalse(active.calibration_only)
        np.testing.assert_allclose(active.collision.base['left'], np.eye(4))
        np.testing.assert_allclose(active.collision.base['right'], active.extrinsics['T_left_base_from_right_base'])
        self.assertNotEqual(adapter.device_binding(), active.device_binding())
        self.assertIsNone(active.station_home)


    def test_hardware_rejects_reference_and_mismatched_live_links(self):
        from robol2l_deploy.platforms.arx.adapters.arx_dual import DualARXStation
        reference = wc.ROOT/'config/reference/arx-x5-2023-dual.json'
        with patch.object(wc, 'require_links') as check, self.assertRaises(ValueError):
            DualARXStation.from_file(reference, allow_connection=True)
        check.assert_not_called()
        with patch.object(Path,'is_char_device',return_value=True), patch('subprocess.run') as run:
            run.return_value.returncode = 1
            with self.assertRaisesRegex(ValueError,'Unverified USB-CAN'):
                DualARXStation.from_file(self.cell/'calibration.json', allow_connection=True)

    def test_camera_roles_and_dispatch_limit(self):
        from robol2l_deploy.platforms.arx.adapters.arx_dual import DualARXStation
        from robol2l_deploy.physical import PhysicalSession
        pair = DualARXStation.from_file(self.cell/'calibration.json')
        with self.assertRaises(ValueError):
            pair.previews.bind('global', None)
        self.assertEqual(pair.cameras['global'].source.serial, 'Aglobal')
        session = PhysicalSession('test', 'simulated', maximum_dispatches=1)
        self.assertTrue(session.permits('test'))
        session.dispatches += 1
        self.assertFalse(session.permits('test'))

    def test_profile_is_not_a_motion_permit(self):
        from robol2l_deploy.platforms.arx.adapters.arx_dual import DualARXStation
        with patch.object(wc, 'require_links'), self.assertRaisesRegex(ValueError, 'calibration_only'):
            DualARXStation.from_file(self.cell/'calibration.json', allow_motion=True)
        cfg = wc.read(self.cell/'calibration.json')
        cfg['motion_enabled'] = True
        with self.assertRaises(ValueError):
            wc.verify(cfg,self.cell)

