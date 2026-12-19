"""Fixed targets persist across runs without replacing real scene evidence."""
import json
from dataclasses import replace
from pathlib import Path
import tempfile
import threading
import time
import unittest
from unittest.mock import patch

import numpy as np

from robol2l_deploy.adapters.mock import MockAdapter
from robol2l_deploy.runtime import StationRuntime
from robol2l_deploy.cap.experiment import ExperimentController
from robol2l_deploy.cap.initial_pose import FixedInitialPose
from robol2l_deploy.common.contracts import ExecutionResult
from robol2l_deploy.common.errors import ApiError, ErrorCode


class FixedPoseTests(unittest.TestCase):
    label = 'fixed_pose_test_model'

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.runtime = StationRuntime(MockAdapter(), Path(self.tmp.name) / 'runtime')
        self.controller = ExperimentController(self.runtime, lambda: self)
        self.profile = self.controller.fixed_initial_pose
        self.finish = False
        self.contexts = []

    def decide(self, messages):
        self.contexts.append(json.loads(messages[-1]['content'][0]['text'])['experiment'])
        return (dict(kind='finish', reason='test completed') if self.finish else
                dict(kind='program', reason='read only', source='result = get_robot_state()'))

    def tearDown(self):
        self.controller.stop.set()
        if self.controller.thread:
            self.controller.thread.join(10)
        self.runtime.close()
        self.tmp.cleanup()

    def wait(self):
        self.controller.thread.join(10)
        self.assertFalse(self.controller.busy())
        return self.controller.state

    def start(self):
        self.controller.start('Fixed scene', 'Done', True)
        return self.wait()

    def capture(self, q=.1):
        self.runtime.adapter.q[:] = q
        self.runtime.adapter.pose = replace(self.runtime.adapter.pose,
                                            position=np.array([q, q, q + .3]))
        return self.profile.capture()

    def test_capture_persists_without_motion_and_failed_read_keeps_existing(self):
        saved = self.capture()
        self.assertEqual(self.runtime.adapter.executions, 0)
        self.assertEqual(FixedInitialPose(self.runtime, self.profile.path).load(), saved)
        with patch.object(self.runtime, 'get_robot_state', side_effect=ValueError('device fault')):
            with self.assertRaises(ValueError): self.profile.capture()
        self.assertEqual(self.profile.load(), saved)
        self.assertFalse(self.runtime.allow_motion)

    def test_two_experiments_use_same_target_and_keep_different_real_snapshots(self):
        saved = self.capture()
        snapshots = []
        for q in (.2, .3):
            self.runtime.adapter.q[:] = q
            state = self.start()
            self.assertEqual(state['reset_target'], saved)
            initial = json.loads(json.dumps(state['initial']))
            snapshots.append(initial)
            np.testing.assert_allclose(initial['observation']['robot_state']['joint_positions']['primary'], .1)
            self.assertEqual(self.runtime.adapter.executions, 2 * len(snapshots) - 1)
            self.assertTrue(state['versions'][-1]['reset_motion']['eligible'])
            self.finish = True
            self.controller.authorize_reset(state['session_id'], True, expected_attempt=1)
            state = self.wait()
            self.assertEqual(state['status'], 'completed')
            self.assertEqual(state['initial'], initial)
            np.testing.assert_allclose(self.runtime.adapter.q, .1)
            self.assertEqual(self.contexts[-1]['reset_target'], saved)
            self.finish = False
        self.assertNotEqual(snapshots[0], snapshots[1])

    def test_changed_profile_never_retargets_an_existing_experiment(self):
        saved = self.capture()
        self.start()
        replacement = self.capture(.4)  # Simulate an external profile edit.
        self.assertNotEqual(saved['id'], replacement['id'])
        np.testing.assert_allclose(self.controller._reset_robot_state()['joint_positions']['primary'], .1)
        restored = ExperimentController(self.runtime, lambda: self)
        self.assertEqual(restored.state['reset_target'], saved)

    def test_legacy_run_uses_first_snapshot_even_if_a_profile_is_added_later(self):
        self.runtime.adapter.q[:] = .2
        self.start()
        self.controller.state.pop('reset_target', None)
        self.capture(.4)
        np.testing.assert_allclose(self.controller._reset_robot_state()['joint_positions']['primary'], .2)

    def test_different_device_rejected_before_start_or_dispatch(self):
        saved = self.capture()
        with patch.object(self.runtime.adapter, 'device_binding', return_value='different device'):
            with self.assertRaisesRegex(ValueError, 'device_changed'): self.start()
            with self.assertRaisesRegex(ValueError, 'device_changed'):
                self.profile.submit_return('test', saved['id'], .1)
        self.assertIsNone(self.controller.state)
        self.assertEqual(self.runtime.adapter.executions, 0)

    def test_explicit_return_uses_speed_product_only_arm_targets_and_revokes(self):
        state = self.runtime.get_robot_state()
        dual = replace(state, embodiment='arx_x5_2023_dual',
                       joint_positions={a: np.full(6, q) for a, q in [('left', .1), ('right', .2)]},
                       joint_velocities={a: np.zeros(6) for a in ('left', 'right')},
                       joint_names={a: [f'joint{i}' for i in range(1, 7)] for a in ('left', 'right')},
                       end_effector_poses={a: state.end_effector_poses['primary'] for a in ('left', 'right')},
                       gripper_positions={a: 0. for a in ('left', 'right')})
        with patch.object(self.runtime, 'get_robot_state', return_value=dual):
            saved = self.profile.capture()
        for ok in (True, False):
            request_id = 'return-' + str(ok)
            with patch.object(self.runtime.adapter, 'plan_recorded_return', create=True), \
                    patch.object(self.runtime.adapter, 'describe', return_value={'motion_speed': {'default_speed_factor': .5}}), \
                    patch.object(self.runtime, 'set_grippers', return_value=ExecutionResult(True, 0)) as hands, \
                    patch.object(self.runtime, 'return_recorded_joints', return_value=ExecutionResult(
                        ok, 0, error=None if ok else ApiError(ErrorCode.PLANNING_FAILED, 'test failure'))) as move:
                self.profile.submit_return(request_id, saved['id'], .2)
                deadline = time.monotonic()+5
                while self.runtime.jobs[request_id]['status'] in ('accepted', 'running') and time.monotonic()<deadline:
                    time.sleep(.01)
                self.assertEqual(self.runtime.jobs[request_id]['status'], 'completed')
                move.assert_called_once_with(saved['robot_state']['joint_positions'], speed_factor=.1)
                if ok:
                    hands.assert_called_once_with(saved['robot_state']['gripper_positions'])
                else:
                    hands.assert_not_called()
                self.assertFalse(self.runtime.allow_motion)
        with self.assertRaisesRegex(ValueError, 'changed_refresh'):
            self.profile.submit_return('stale', 'old profile', .2)

    def test_faulted_return_does_not_move_or_clear_fault(self):
        saved = self.capture()
        self.runtime.faulted = True
        with patch.object(self.runtime.adapter, 'plan_recorded_return', create=True), \
                patch.object(self.runtime, 'return_recorded_joints') as move:
            self.profile.submit_return('blocked', saved['id'], .1)
            deadline = time.monotonic()+5
            while self.runtime.jobs['blocked']['status'] in ('accepted', 'running') and time.monotonic()<deadline:
                time.sleep(.01)
            self.assertEqual(self.runtime.jobs['blocked']['status'], 'failed')
            move.assert_not_called()
            self.assertTrue(self.runtime.faulted)
            self.assertFalse(self.runtime.allow_motion)

    def test_new_fixed_return_consumes_only_the_preceding_experiment_end(self):
        saved = self.capture()
        runtime = self.runtime
        run = self.start()
        runtime.adapter.supports_execution_abort = True
        entered = threading.Event()
        def wait_for_end():
            entered.set()
            runtime._execution_abort.wait(2)
        self.controller._launch(wait_for_end)
        self.assertTrue(entered.wait(2))
        self.controller.end(run['session_id'])
        self.assertEqual(self.wait()['status'], 'stopped')
        self.assertTrue(runtime.cancelled())
        def returned(*args, **kwargs):
            return runtime._dispatch('fixture_return', lambda: ExecutionResult(True, 1))
        def submit(key):
            self.profile.submit_return(key, saved['id'], .3)
            deadline = time.monotonic() + 3
            while runtime.jobs[key]['status'] in ('accepted', 'running') and time.monotonic() < deadline:
                time.sleep(.005)
            return runtime.jobs[key]
        with patch.object(runtime.adapter, 'plan_recorded_return', create=True), \
                patch.object(runtime, 'return_recorded_joints', side_effect=returned) as move:
            job = submit('new-reset')
            self.assertTrue(job['result']['arm_result']['ok'])
            self.assertEqual(job['dispatch'], 'sent')
            submit('new-reset')
            self.assertEqual(move.call_count, 1)
            runtime.request_execution_abort()
            runtime.request_execution_abort(experiment_end=True)
            self.assertEqual(submit('independent-stop')['dispatch'], 'not_sent')
            self.assertEqual(move.call_count, 1)

    def test_cancel_during_reset_request_validation_survives_worker_start(self):
        saved = self.capture()
        runtime = self.runtime
        runtime.request_execution_abort(experiment_end=True)
        def load_with_cancel():
            runtime.request_execution_abort()
            return saved
        with patch.object(self.profile, 'load', side_effect=load_with_cancel), \
                patch.object(runtime.adapter, 'plan_recorded_return', create=True), \
                patch.object(runtime, 'return_recorded_joints') as move:
            self.profile.submit_return('new-cancel', saved['id'], .3)
            deadline = time.monotonic() + 3
            while runtime.jobs['new-cancel']['status'] in ('accepted', 'running') and time.monotonic() < deadline:
                time.sleep(.005)
            self.assertEqual(runtime.jobs['new-cancel']['status'], 'failed')
            self.assertEqual(runtime.jobs['new-cancel']['dispatch'], 'not_sent')
            self.assertTrue(runtime.cancelled())
            move.assert_not_called()


if __name__ == '__main__':
    unittest.main()
