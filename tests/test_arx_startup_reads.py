import unittest
from unittest.mock import Mock, patch
from tempfile import TemporaryDirectory
from robol2l_deploy.launcher import HarnessLauncher


class StartupReadTests(unittest.TestCase):
    def run_start(self, states, *, busy=False, session='key'):
        with TemporaryDirectory() as temp:
            launcher = HarnessLauncher(temp, '/unused')
            launcher.client = Mock()
            launcher.record = {'url': 'http://unused'}
            operations = []
            job_ids = []
            def post(url, *, json, headers, timeout):
                self.assertTrue(url.endswith('/api/hardware/operator/call'))
                self.assertEqual(headers['X-Session-Id'], 'key')
                self.assertEqual(json['arguments'], {})
                operations.append(json['operation'])
                job_ids.append(json['request_id'])
                return Mock()
            def get(url, **kwargs):
                if url.endswith('/health'):
                    data = {'busy': busy, 'cameras': {k: {'available': True} for k in ('global','left_wrist','right_wrist')}}
                else:
                    data = {'session_id': session, 'jobs': {job_ids[-1]: states[len(operations)-1]}}
                return Mock(**{'json.return_value': data})
            launcher.client.post.side_effect = post
            launcher.client.get.side_effect = get
            launcher._arx_startup_reads('key')
            self.assertEqual(len(job_ids), len(set(job_ids)))
            return operations

    ok = {'status': 'completed'}
    camera = {'status': 'failed', 'error_details': {'details': {'component': 'camera'}}}
    def test_arms_first(self):
        self.assertEqual(self.run_start([self.ok,self.ok]), ['get_robot_state','get_observation'])
    def test_reconnected_cameras_allow_only_one_new_read(self):
        self.assertEqual(self.run_start([self.ok,self.camera,self.camera]), ['get_robot_state','get_observation','get_observation'])
    def test_busy_or_non_camera_fault_never_retried(self):
        for error,busy in [(self.camera,True),({'status':'failed'},False)]:
            self.assertEqual(self.run_start([self.ok,error],busy=busy), ['get_robot_state','get_observation'])
    def test_failed_or_replaced_arm_session_stays_idle(self):
        self.assertEqual(self.run_start([{'status':'failed'}]), ['get_robot_state'])
        self.assertEqual(self.run_start([self.ok], session='replacement'), ['get_robot_state'])
    def test_pending_read_is_never_replayed(self):
        with patch('robol2l_deploy.launcher.time.monotonic', side_effect=[0,1,10]), patch('robol2l_deploy.launcher.time.sleep'):
            self.assertEqual(self.run_start([{'status':'running'}]), ['get_robot_state'])
