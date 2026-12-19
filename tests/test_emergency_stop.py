"""Software-stop tests: only fixture arms; never connect to physical hardware."""
import json
from pathlib import Path
import tempfile
import threading
import unittest
from unittest.mock import Mock, patch

import numpy as np

from robol2l_deploy.platforms.arx.arx_owner import OwnerState, OwnerClient, OwnerRejected
from robol2l_deploy.runtime import StationRuntime
from robol2l_deploy.common.errors import ErrorCode
from test_arx_dual import fixture_station


class StopFixture(unittest.TestCase):
    def setUp(self):
        self.station = fixture_station()
        self.addCleanup(self.station.close)
        for unit in self.station.arms.values():
            unit.driver._arm = unit.driver.arm
        self.events = []
        self.owner = OwnerState(self.station, journal=self.events.append)
        self.token = self.owner.handle(dict(op='attach', identity=self.owner.identity))['token']

    def call(self, op, **args):
        return self.owner.handle(dict(op=op, token=self.token, **args))

    def stop(self):
        return self.call('emergency_stop')


class OwnerStopTests(StopFixture):
    def test_disabled_motion_can_stop_both_arms_and_grippers_without_opening(self):
        for i, unit in enumerate(self.station.arms.values()):
            unit.driver.arm.q[:] = .2 + i * .1
            unit.driver.arm.gripper = 2.3 + i
        value = self.stop()
        self.assertTrue(value['emergency_stopped'])
        self.assertFalse(value['authorized'])
        self.assertTrue(value['stop_receipt']['targets_accepted'])
        self.assertFalse(value['stop_receipt']['hold_verified'])
        for i, unit in enumerate(self.station.arms.values()):
            commands = unit.driver.arm.commands
            np.testing.assert_allclose(commands[0][1], [.2 + i * .1] * 6)
            self.assertEqual(commands[0][2], 0.)
            self.assertEqual(commands[1], ('gripper', 2.3 + i, None))
            self.assertFalse(unit.driver.arm.protected)

    def test_latch_rejects_authorization_targets_and_gravity_even_after_reattach(self):
        self.stop()
        for op, args in [('authorize', dict(enabled=True)),
                         ('sdk', dict(side='left', method='set_gripper_pos', args=[0.])),
                         ('sdk', dict(side='left', method='gravity_compensation'))]:
            with self.assertRaisesRegex(ValueError, 'software_stop_latched'):
                self.call(op, **args)
        self.call('detach')
        attached = self.owner.handle(dict(op='attach', identity=self.owner.identity))
        self.token = attached['token']
        self.assertTrue(attached['emergency_stopped'])
        with self.assertRaisesRegex(ValueError, 'software_stop_latched'):
            self.call('authorize', enabled=True)

    def test_faulted_arm_is_not_overridden_and_other_arm_is_still_stopped(self):
        left = self.station.arms['left'].driver.arm
        left.fault = 'fixture_fault'
        value = self.stop()['stop_receipt']
        self.assertFalse(value['targets_accepted'])
        self.assertFalse(left.commands)
        self.assertTrue(value['per_arm']['right']['joint_request_accepted'])

    def test_joint_rejection_still_attempts_gripper_and_other_arm(self):
        left = self.station.arms['left'].driver.arm
        left.set_joint_positions = Mock(side_effect=RuntimeError('rejected'))
        value = self.stop()['stop_receipt']
        self.assertFalse(value['targets_accepted'])
        self.assertTrue(value['per_arm']['left']['gripper_request_accepted'])
        self.assertTrue(value['per_arm']['right']['joint_request_accepted'])

    def test_release_requires_current_confirmation_and_native_completion(self):
        first = self.stop()['stop_receipt']['request_id']
        second = self.stop()['stop_receipt']['request_id']
        with self.assertRaisesRegex(ValueError, 'confirmation'):
            self.call('release_emergency_stop', expected_stop_id=second)
        with self.assertRaisesRegex(ValueError, 'stop_changed'):
            self.call('release_emergency_stop', confirmed=True, expected_stop_id=first)
        with patch('robol2l_deploy.platforms.arx.adapters.arx_native.query', return_value=dict(
                joints_finished=False, gripper_finished=True)):
            with self.assertRaisesRegex(ValueError, 'reference_finished'):
                self.call('release_emergency_stop', confirmed=True, expected_stop_id=second)
        result = self.call('release_emergency_stop', confirmed=True, expected_stop_id=second)
        self.assertFalse(result['emergency_stopped'])
        self.assertFalse(result['authorized'])

    def test_gravity_mode_can_be_replaced_without_disabling_torque(self):
        arm = self.station.arms['left'].driver.arm
        status = arm.get_status()
        arm.get_status = lambda: dict(status, mode='GRAVITY')
        self.assertTrue(self.stop()['stop_receipt']['per_arm']['left']['joint_request_accepted'])
        self.assertFalse(arm.protected)

    def test_journal_error_cannot_prevent_stop(self):
        self.owner.journal = Mock(side_effect=OSError('disk full'))
        receipt = self.stop()['stop_receipt']
        self.assertTrue(receipt['targets_accepted'])
        self.assertEqual(receipt['journal_error'], 'disk full')
        self.assertTrue(self.owner.emergency_stopped)

    def test_no_device_is_constructed_to_stop_an_unconnected_station(self):
        self.station.arms['left'].driver._arm = None
        receipt = self.stop()['stop_receipt']
        self.assertEqual(receipt['per_arm']['left']['reason'], 'device_not_connected')
        self.assertTrue(receipt['per_arm']['right']['joint_request_accepted'])

    def test_stop_replaces_inflight_submission_and_blocks_followup(self):
        entered, resume = threading.Event(), threading.Event()
        arm = self.station.arms['left'].driver.arm
        original = arm.set_joint_positions
        def submit(**kwargs):
            if kwargs['duration'] == 1.:
                entered.set()
                self.assertTrue(resume.wait(2))
            return original(**kwargs)
        arm.set_joint_positions = submit
        self.call('authorize', enabled=True)
        moving = threading.Thread(target=lambda: self.call('sdk', side='left', method='set_joint_positions',
            kwargs=dict(positions=[.4]*6, joint_names=[f'joint{i}' for i in range(1,7)], duration=1.)))
        moving.start(); self.assertTrue(entered.wait(2))
        stopped = threading.Thread(target=self.stop); stopped.start()
        resume.set(); moving.join(2); stopped.join(2)
        self.assertFalse(stopped.is_alive())
        self.assertEqual(arm.commands[-2][2], 0.)
        with self.assertRaisesRegex(ValueError, 'software_stop_latched'):
            self.call('sdk', side='right', method='set_gripper_pos', args=[0.], kwargs=dict(duration=None))


class RuntimeStopTests(StopFixture):
    def setUp(self):
        super().setUp()
        self.tmp = tempfile.TemporaryDirectory(); self.addCleanup(self.tmp.cleanup)
        self.client = OwnerClient('/fixture', self.owner.identity)
        self.client.token = self.token
        self.client._stop_status(self.owner.status())
        self.station.owner_client = self.client
        def rpc_fixture(path, body, timeout=None):
            try:
                return self.owner.handle(body)
            except Exception as error:
                raise OwnerRejected(str(error)) from error
        self.rpc = patch('robol2l_deploy.platforms.arx.arx_owner.rpc', side_effect=rpc_fixture)
        self.rpc.start(); self.addCleanup(self.rpc.stop)
        # Ensure cleanup does not use a socket after its patch is removed.
        self.addCleanup(setattr, self.station, 'owner_client', None)
        self.runtime = StationRuntime(self.station, self.tmp.name, allow_motion=True)

    def test_stop_bypasses_runtime_lease_and_blocks_all_future_dispatch(self):
        self.runtime._gate.acquire()
        try:
            result = self.runtime.emergency_stop()
        finally:
            self.runtime._gate.release()
        self.assertTrue(result['receipt']['targets_accepted'])
        self.assertTrue(self.runtime._execution_abort.is_set())
        self.assertTrue(self.runtime.paused)
        self.assertFalse(self.runtime.allow_motion)
        with self.assertRaisesRegex(ValueError, 'software_stop_latched'):
            self.runtime.pause(False)
        fn = Mock()
        self.runtime.allow_motion = True  # Even stale caller state cannot bypass latch.
        self.runtime.paused = False
        self.assertEqual(self.runtime._dispatch('test', fn).error.code, ErrorCode.SAFETY_INTERLOCK)
        fn.assert_not_called()
        with self.runtime.program_lease():
            self.assertFalse(self.runtime._segment_permitted())

    def test_release_neither_resumes_nor_enables(self):
        result = self.runtime.emergency_stop()
        self.runtime.release_emergency_stop(True, result['receipt']['request_id'])
        self.assertFalse(self.runtime.emergency_stopped)
        self.assertTrue(self.runtime.paused)
        self.assertFalse(self.runtime.allow_motion)
        self.assertFalse(self.owner.authorized)
        self.assertFalse(self.runtime._execution_abort.is_set())

    def test_owner_latch_is_visible_in_new_runtime(self):
        self.runtime.emergency_stop()
        another = StationRuntime(self.station, Path(self.tmp.name)/'new')
        self.assertTrue(another.emergency_stopped)
        with self.assertRaisesRegex(ValueError, 'software_stop_latched'):
            another.pause(False)

    def test_lost_reply_is_explicitly_unconfirmed_and_latched(self):
        with patch.object(self.station, 'emergency_stop', side_effect=RuntimeError('reply_unknown')):
            status = self.runtime.emergency_stop()
        self.assertTrue(status['latched'])
        self.assertFalse(status['receipt']['targets_accepted'])
        self.assertEqual(status['receipt']['outcome'], 'unconfirmed')

    def test_old_owner_does_not_advertise_stop(self):
        self.client.software_stop_version = 0
        self.assertFalse(self.runtime.emergency_status()['supported'])

    def test_late_heartbeat_cannot_hide_new_stop(self):
        old = self.owner.status()
        self.runtime.emergency_stop()
        self.client._stop_status(old)
        self.assertTrue(self.client.emergency_stopped)

    def test_active_motion_is_replaced_and_cannot_continue_to_next_target(self):
        from robol2l_deploy.platforms.arx.arx_owner import RemoteArm
        # Separate console-side adapters from the owner-side native fixture arms.
        remote = fixture_station()
        remote.owner_client = self.client
        for side, unit in remote.arms.items():
            unit.driver.arm = RemoteArm(self.client, side)
        runtime = StationRuntime(remote, Path(self.tmp.name)/'motion', allow_motion=True)
        native = self.station.arms['left'].driver.arm
        entered = threading.Event()
        moving = [False]
        original_query = native.native_query
        original_set = native.set_joint_positions
        def query(name, **kwargs):
            if name == 'reference_status':
                return dict(joints_finished=not moving[0], gripper_finished=True)
            return original_query(name, **kwargs)
        def command(**kwargs):
            if kwargs['duration']:
                native.q[:] = .1
                native.commands.append(('moving', kwargs['positions'], kwargs['duration']))
                moving[0] = True; entered.set()
                return True
            moving[0] = False
            return original_set(**kwargs)
        native.native_query = query
        native.set_joint_positions = command
        self.call('authorize', enabled=True)
        plan = runtime.plan_motion([.4]*6, arm='left')
        results = []
        worker = threading.Thread(target=lambda: results.append(runtime.execute_trajectory(plan.trajectory)))
        worker.start(); self.assertTrue(entered.wait(2))
        stopped = runtime.emergency_stop()
        worker.join(2)
        self.assertFalse(worker.is_alive())
        self.assertTrue(stopped['receipt']['targets_accepted'])
        np.testing.assert_allclose(native.q, [.1]*6)
        self.assertFalse(results[0].ok)
        self.assertFalse(runtime.execute_trajectory(plan.trajectory).ok)

    def test_http_stop_ignores_busy_control_lock_but_checks_origin_and_session(self):
        import requests
        from experiment_player.core import Console
        from experiment_player.server import Server, handler
        from robol2l_deploy.web import hardware_handler
        from robol2l_deploy.platforms.arx.arx_teach import TeachKey
        console = Console(Path(self.tmp.name)/'console')
        server = Server(('127.0.0.1', 0), hardware_handler(handler(console), self.runtime))
        thread = threading.Thread(target=server.serve_forever, daemon=True); thread.start()
        client = requests.Session(); client.trust_env = False
        url = f'http://127.0.0.1:{server.server_port}/api/hardware/'
        headers = {'X-Console-Request': '1', 'X-Session-Id': 'fixture-session'}
        entered, unblock = threading.Event(), threading.Event()
        def blocking_hold(_):
            entered.set(); unblock.wait(3)
            return {}
        try:
            with patch.dict('os.environ', {'ROBOL2L_MANAGED_SESSION': 'fixture-session'}):
                wrong = client.post(url+'emergency-stop', json={}, timeout=2)
                self.assertEqual(wrong.status_code, 403)
                wrong = client.post(url+'emergency-stop', json={}, headers={'X-Console-Request':'1'}, timeout=2)
                self.assertEqual(wrong.status_code, 409)
                self.assertFalse(self.owner.emergency_stopped)
                with patch.object(TeachKey, 'hold', blocking_hold):
                    ordinary = threading.Thread(target=lambda: client.post(url+'manual-positioning/hold',
                        json={}, headers=headers, timeout=4))
                    ordinary.start(); self.assertTrue(entered.wait(2))
                    self.runtime._gate.acquire()
                    try:
                        response = client.post(url+'emergency-stop', json={}, headers=headers, timeout=2)
                    finally:
                        self.runtime._gate.release(); unblock.set(); ordinary.join(2)
                    self.assertEqual(response.status_code, 200, response.text)
                    self.assertTrue(response.json()['receipt']['targets_accepted'])
                stopped = client.get(url+'emergency-stop', timeout=2).json()
                self.assertTrue(stopped['latched'])
                self.assertEqual(stopped['session_id'], 'fixture-session')
                response = client.post(url+'pause', json={'paused':False}, headers=headers, timeout=2)
                self.assertEqual(response.status_code, 409)
                self.assertTrue(self.runtime.paused)
                response = client.post(url+'emergency-stop/release', json={
                    'confirmed':True, 'expected_stop_id':stopped['receipt']['request_id']}, headers=headers, timeout=2)
                self.assertEqual(response.status_code, 200, response.text)
                self.assertTrue(self.runtime.paused)
                self.assertFalse(self.runtime.allow_motion)
                self.assertEqual(client.get(url+'manual-positioning/status', timeout=2).json()['blocked_reason'],
                                 'station_paused')
                response = client.post(url+'pause', json={'paused':False}, headers=headers, timeout=2)
                self.assertEqual(response.status_code, 200, response.text)
                self.assertFalse(response.json()['capabilities']['paused'])
                self.assertFalse(self.runtime.allow_motion)
                self.assertFalse(self.owner.authorized)
                self.assertFalse(client.get(url+'manual-positioning/status', timeout=2).json()['teach']['active'])
                self.assertFalse(client.get(url+'experiment/state', timeout=2).json()['busy'])
        finally:
            unblock.set(); server.shutdown(); server.server_close(); thread.join(2)
            client.close(); console.shutdown()


if __name__ == '__main__':
    unittest.main()
