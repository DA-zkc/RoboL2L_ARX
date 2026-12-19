"""Regression coverage for removing automatic capture; synthetic devices only."""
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

from robol2l_deploy.platforms.arx.arx_calibration import CalibrationSession, make_board
from robol2l_deploy.platforms.arx.arx_teach import TeachKey
from robol2l_deploy.runtime import StationRuntime
from robol2l_deploy.cameras import Frame
from test_arx_dual import fixture_station
from test_arx_calibration import BOARD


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

    def test_explicit_capture_returns_per_view_errors_and_preserves_old_indexes(self):
        sample_id = self.c.capture('left', self.key)['samples'][0]['id']
        sample = json.loads((self.c.folder / (sample_id + '.json')).read_text())
        self.assertFalse(sample['stationary_verified'])
        metrics = {k:sample[k]['rms_px'] for k in ('wrist','global')}
        self.assertEqual(self.c.panel_status()['samples'][-1]['rms_px'], metrics)
        old = self.c.status()
        del old['samples'][-1]['rms_px']
        (self.c.folder/'session.json').write_text(json.dumps(old))
        self.assertEqual(self.c.panel_status()['samples'][-1]['rms_px'], metrics)
        self.assertNotIn('rms_px', self.c.status()['samples'][-1])

class AutoHTTPTests(unittest.TestCase):
    def test_removed_auto_start_and_stale_release_do_not_capture(self):
        import requests
        from experiment_player.core import Console
        from experiment_player.server import Server, handler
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
                self.assertEqual(post('auto-start', body).status_code, 409)
                state = client.get(base+'status',timeout=3).json()
                self.assertTrue(state['explicit_capture_only'])
                self.assertFalse(state['teach']['active'])
                token = post('prepare', dict(id=batch,side='left',confirmed=True)).json()['token']
                self.assertEqual(post('release-and-capture', dict(token=token)).status_code, 200)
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
