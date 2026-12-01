"""Timed calibration trigger: synthetic clocks, arms and images only."""
import json
from pathlib import Path
import tempfile
import threading
import time
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

import cv2
import numpy as np

from robol2l_deploy.arx_calibration_auto import QuietWindow, settings
from robol2l_deploy.arx_calibration import CalibrationSession, make_board
from robol2l_deploy.arx_teach import TeachKey
from robol2l_deploy.runtime import StationRuntime
from robol2l_deploy.cameras import Frame
from test_arx_dual import fixture_station
from test_arx_calibration import BOARD


class WindowTests(unittest.TestCase):
    def test_defaults_and_finite_positive_inputs(self):
        self.assertEqual(settings(), dict(delay_s=5., grace_s=2., window_s=.5, joint_range_rad=.02))
        for bad in (0, -1, True, float('nan'), float('inf')):
            with self.assertRaises(ValueError): settings(joint_range_rad=bad)

    def test_continuous_window_and_out_and_back_cannot_cancel(self):
        w = QuietWindow(settings())
        self.assertFalse(w.add(0, [0]*6)['quiet'])
        self.assertFalse(w.add(.2, [.03]*6)['quiet'])
        self.assertFalse(w.add(.5, [0]*6)['quiet'])
        self.assertFalse(w.add(.8, [0]*6)['quiet'])
        self.assertTrue(w.add(1.1, [.001]*6)['quiet'])

    def test_selected_range_accepts_noise_but_reports_all_joint_ranges(self):
        w = QuietWindow(settings())
        w.add(0, [0]*6)
        self.assertTrue(w.add(.5, [.019]*6)['quiet'])
        row = w.add(.6, [0, 0, 0, 0, .025, 0])
        self.assertFalse(row['quiet'])
        self.assertAlmostEqual(row['joint_ranges_rad'][4], .025)


class AutoTeachTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(); self.addCleanup(self.tmp.cleanup)
        self.station = fixture_station(); self.addCleanup(self.station.close)
        self.rt = StationRuntime(self.station, self.tmp.name)
        self.teach = TeachKey(self.rt)
        self.now, self.ticks = 100., 0
        self.calls = []
        self.q = np.zeros(6)
        self.station._teach_feedback = lambda side: (dict(mode='GRAVITY'), self.q.copy(), np.zeros(6))
        self.station.teach_drag = lambda side: self.calls.append(('drag', side))
        self.station.teach_hold = lambda side: self.calls.append(('hold', side)) or dict(hold_verified=False)
        self.capture = Mock(side_effect=lambda *args: self.calls.append(('capture', 'left')) or dict(sample_id='saved', count=1))
        self.clock = patch('robol2l_deploy.arx_teach.time', SimpleNamespace(monotonic=self.clock_read))
        self.clock.start(); self.addCleanup(self.clock.stop)
        def authorize(rt, *args): rt.allow_motion = True; rt.adapter.allow_motion = True
        self.auth = patch('robol2l_deploy.arx_teach.authorize', authorize)
        self.auth.start(); self.addCleanup(self.auth.stop)
        self.addCleanup(self.finish)

    def clock_read(self):
        self.ticks += 1
        return self.now + self.ticks * 1e-7

    def wait(self, predicate):
        end = time.monotonic()+2
        while not predicate() and time.monotonic() < end: time.sleep(.005)
        self.assertTrue(predicate())

    def advance(self, value):
        self.now = value
        with self.teach.lock: self.teach.lock.notify_all()
        time.sleep(.06)

    def finish(self):
        self.teach.hold()
        self.wait(lambda: self.teach.token is None)

    def start(self):
        self.teach.prepare('left', auto_capture=self.capture)
        self.wait(lambda: self.teach.phase == 'countdown')

    def drag(self):
        self.start(); self.advance(105.1)
        self.wait(lambda: self.teach.phase == 'drag')

    def quiet(self):
        self.advance(106.)
        self.advance(107.2)
        self.wait(lambda: self.teach.token is None)

    def test_five_second_delay_then_two_second_grace_and_one_capture(self):
        self.start(); self.advance(104.9)
        self.assertFalse(self.calls)
        self.advance(105.1); self.wait(lambda: self.teach.phase == 'drag')
        self.advance(106.9)
        self.capture.assert_not_called()
        self.advance(107.2); self.wait(lambda: self.teach.token is None)
        self.assertEqual(self.calls, [('drag', 'left'), ('hold', 'left'), ('capture', 'left')])
        self.assertEqual(self.teach.auto_capture_result['status'], 'saved')
        self.assertFalse(self.rt.allow_motion or self.station.allow_motion)
        self.assertEqual(self.teach.auto_config['joint_range_rad'], .02)

    def test_motion_after_grace_waits_until_first_quiet_window(self):
        self.drag(); self.advance(106.9)
        self.q[:] = .05; self.advance(107.2)
        self.capture.assert_not_called()
        self.advance(107.4); self.capture.assert_not_called()
        self.advance(108.); self.wait(lambda: self.teach.token is None)
        self.capture.assert_called_once()

    def test_cancel_before_drag_sends_no_motion_or_capture(self):
        self.start(); self.finish()
        self.assertFalse(self.calls)
        self.capture.assert_not_called()

    def test_cancel_in_grace_holds_without_capture(self):
        self.drag(); self.finish()
        self.assertEqual(self.calls, [('drag', 'left'), ('hold', 'left')])
        self.capture.assert_not_called()

    def test_capture_failure_does_not_reenter_drag_or_fault_the_robot(self):
        self.capture.side_effect = ValueError('board_not_visible')
        self.drag(); self.quiet()
        self.assertEqual(self.teach.phase, 'held')
        self.assertEqual(self.teach.auto_capture_result['status'], 'failed')
        self.assertFalse(self.rt.faulted)
        self.assertEqual(self.calls.count(('drag', 'left')), 1)

    def test_hold_failure_prevents_capture_and_retains_fault(self):
        self.station.teach_hold = Mock(side_effect=RuntimeError('hold_rejected'))
        self.drag(); self.quiet()
        self.capture.assert_not_called()
        self.assertTrue(self.rt.faulted)

    def test_pause_during_drag_holds_without_capture(self):
        self.drag(); self.rt.paused = True
        self.wait(lambda: self.teach.token is None)
        self.capture.assert_not_called()
        self.assertIn(('hold', 'left'), self.calls)

    def test_other_mode_retains_ten_second_delay(self):
        self.teach.prepare('right', delayed=True)
        self.wait(lambda: self.teach.phase == 'countdown')
        self.advance(105.1)
        self.assertFalse(self.calls)
        self.assertIsNone(self.teach.auto_config)


class CaptureQualityTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(); self.addCleanup(self.tmp.cleanup)
        board = make_board(BOARD)
        gray = cv2.copyMakeBorder(board.generateImage((480,400)),40,40,80,80,cv2.BORDER_CONSTANT,value=255)
        rgb = cv2.cvtColor(gray,cv2.COLOR_GRAY2RGB)
        self.q = np.zeros(6)
        def read_state():
            return SimpleNamespace(timestamp_s=time.time(),joint_positions={'primary':self.q.copy()},
                joint_velocities={'primary':np.zeros(6)},end_effector_poses={'primary':SimpleNamespace(as_matrix=lambda:np.eye(4))})
        class Camera:
            def latest(self, **kwargs):
                return Frame(rgb,np.ones_like(gray),dict(fx=600,fy=600,ppx=320,ppy=240,serial='fixture',captured_s=time.time()),time.monotonic())
        adapter = SimpleNamespace(device_binding=lambda:'fixture',arms={'left':SimpleNamespace(get_robot_state=read_state)},
                                  cameras={'left_wrist':Camera(),'global':Camera()})
        self.c = CalibrationSession(SimpleNamespace(directory=Path(self.tmp.name),adapter=adapter))
        self.key = self.c.start(BOARD)['id']
        self.context = dict(config=settings(), trigger=dict(measured_joints=[0.]*6), hold_receipt=dict(hold_verified=False))

    def test_saved_sample_records_trigger_and_hold_without_claiming_physical_verification(self):
        result = self.c.capture_automatic('left',self.key,self.context,lambda:False)
        sample = json.loads((self.c.folder/(result['sample_id']+'.json')).read_text())
        self.assertEqual(sample['auto_capture']['config']['joint_range_rad'], .02)
        self.assertFalse(sample['stationary_verified'])
        self.assertEqual(result['count'], 1)

    def test_changed_pose_is_not_saved_but_manual_capture_is_unchanged(self):
        self.q[:] = .03
        with self.assertRaisesRegex(ValueError,'pose_changed'):
            self.c.capture_automatic('left',self.key,self.context,lambda:False)
        self.assertEqual(self.c.status()['samples'], [])
        self.assertEqual(len(self.c.capture('left',self.key)['samples']), 1)

    def test_cancelled_capture_does_not_save(self):
        with self.assertRaisesRegex(ValueError,'cancelled'):
            self.c.capture_automatic('left',self.key,self.context,lambda:True)
        self.assertEqual(self.c.status()['samples'], [])

    def test_cancellation_during_image_processing_does_not_commit_sample(self):
        from robol2l_deploy.arx_calibration import detect
        cancelled = [False]
        def detection(*args):
            value = detect(*args)
            cancelled[0] = True
            return value
        with patch('robol2l_deploy.arx_calibration.detect', side_effect=detection):
            with self.assertRaisesRegex(ValueError, 'cancelled'):
                self.c.capture_automatic('left', self.key, self.context, lambda:cancelled[0])
        self.assertEqual(self.c.status()['samples'], [])


class AutoHTTPTests(unittest.TestCase):
    def test_start_is_batch_bound_cancellable_and_keeps_manual_paths(self):
        import requests
        from franka_player.core import Console
        from franka_player.server import Server, handler
        from robol2l_deploy.web import hardware_handler
        with tempfile.TemporaryDirectory() as directory:
            station = fixture_station()
            rt = StationRuntime(station, Path(directory)/'hardware')
            console = Console(Path(directory)/'console')
            server = Server(('127.0.0.1', 0), hardware_handler(handler(console), rt))
            thread = threading.Thread(target=server.serve_forever, daemon=True); thread.start()
            client = requests.Session(); client.trust_env = False
            base = f'http://127.0.0.1:{server.server_port}/api/hardware/calibration/'
            def post(route, data):
                return client.post(base+route,json=data,headers={'X-Console-Request':'1'},timeout=3)
            try:
                batch = post('start', dict(board=BOARD)).json()['id']
                body = dict(id=batch, side='left', window_s=.5, joint_range_rad=.02)
                self.assertEqual(post('auto-start', dict(body,id='stale')).status_code, 409)
                self.assertEqual(post('auto-start', dict(body,joint_range_rad=0)).status_code, 409)
                self.assertEqual(post('auto-start', body).status_code, 200)
                state = client.get(base+'status',timeout=3).json()
                self.assertTrue(state['teach']['active'])
                self.assertEqual(state['teach']['mode'], 'auto_capture')
                self.assertEqual(state['teach']['auto_config'], settings())
                self.assertEqual(post('start', dict(board=BOARD)).status_code, 409)
                self.assertEqual(post('auto-start', dict(body,side='right')).status_code, 409)
                self.assertEqual(post('auto-cancel', dict(id=batch)).status_code, 200)
                end = time.monotonic()+2
                while time.monotonic() < end:
                    state = client.get(base+'status',timeout=3).json()
                    if not state['teach']['active']: break
                    time.sleep(.01)
                self.assertFalse(state['teach']['active'])
                self.assertEqual(state['session']['samples'], [])
                self.assertEqual(state['session']['id'], batch)
                self.assertFalse(station.arms['left'].driver.arm.commands)
            finally:
                server.shutdown(); server.server_close(); thread.join(2)
                rt.close(); console.shutdown(); client.close()


if __name__ == '__main__': unittest.main()
