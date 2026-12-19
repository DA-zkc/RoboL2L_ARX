"""Initialization recovery using mock hardware only."""
import copy
import tempfile
import threading
import unittest
from pathlib import Path
from unittest.mock import Mock, patch
from robol2l_deploy.adapters.mock import MockAdapter
from robol2l_deploy.cap.experiment import ExperimentController
from robol2l_deploy.runtime import StationRuntime
from robol2l_deploy.common.contracts import ExecutionResult
from robol2l_deploy.common.errors import ApiError, ErrorCode


class InitializationRetryTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.runtime = StationRuntime(MockAdapter(), Path(self.tmp.name))
        self.model = Mock(label='initialization_test', settings={'model': 'fixture'})
        self.controller = ExperimentController(self.runtime, lambda: self.model)
        self.controller.is_arx = True
        self.saved = self.controller.fixed_initial_pose.capture()
        self.runtime.get_observation()  # Camera recovery/readiness, not an experiment initial.
        self.cycle = patch.object(self.controller, '_cycle').start()
        self.addCleanup(patch.stopall)
        with patch.object(self.controller, 'observe', side_effect=RuntimeError('camera_worker_not_reaped')):
            self.controller.start('Basket handoff', 'held by left', True, speed_factor=.4, reset_speed_multiplier=.3)
            self.wait()
        self.session = self.controller.state['session_id']

    def tearDown(self):
        self.controller.stop.set()
        if self.controller.thread: self.controller.thread.join(10)
        self.runtime.close()
        self.tmp.cleanup()

    def wait(self):
        self.controller.thread.join(10)
        self.assertFalse(self.controller.busy())
        return self.controller.state

    def retry(self, count=0):
        return self.controller.retry_initialization(self.session, True, count)

    def test_explicit_retry_keeps_frozen_target_history_and_budget(self):
        before = copy.deepcopy(self.controller.state)
        executions = self.runtime.adapter.executions
        for _ in range(3): self.assertTrue(self.controller.snapshot()['initialization_retry_available'])
        self.assertEqual(self.runtime.adapter.executions, executions)
        self.cycle.assert_not_called()
        self.runtime.adapter.q[:] = .4
        self.controller.fixed_initial_pose.capture()
        self.retry(); after = self.wait()
        self.assertTrue(after['initial'])
        self.assertEqual(after['session_id'], self.session)
        for key in ['reset_target', 'model', 'speed_factor', 'reset_speed_factor', 'goal', 'criteria']:
            self.assertEqual(after[key], before[key])
        self.assertEqual(after['attempts'], 0)
        self.assertEqual(after['versions'], [])
        self.assertEqual(after['initialization_retry_count'], 1)
        self.assertEqual(after['interventions'][:len(before['interventions'])], before['interventions'])
        event = next(x for x in after['interventions'] if x['kind'] == 'human_retried_initialization')
        self.assertEqual(event['previous']['reason'], before['reason'])
        self.cycle.assert_called_once_with()
        self.assertFalse(self.runtime.allow_motion)
        self.assertFalse(self.controller.snapshot()['initialization_retry_available'])

    def test_repeated_failure_needs_new_count(self):
        with patch.object(self.controller, 'observe', side_effect=RuntimeError('camera_frame_timeout')):
            self.retry(); self.wait()
            executions = self.runtime.adapter.executions
            with self.assertRaisesRegex(ValueError, 'stale_initialization_retry'): self.retry()
            self.assertEqual(self.runtime.adapter.executions, executions)
            self.retry(1); self.wait()
        self.assertEqual(self.controller.state['initialization_retry_count'], 2)
        self.assertEqual(len([x for x in self.controller.state['interventions'] if x['kind'] == 'human_retried_initialization']), 2)
        self.assertTrue(self.controller.snapshot()['initialization_retry_available'])
        self.assertEqual(self.controller.state['attempts'], 0)
        self.cycle.assert_not_called()

    def test_device_locks_and_camera_failure_do_not_clear_or_dispatch(self):
        for field, value in [('faulted', True), ('paused', True), ('closed', True),
                             ('recovery_requires_inspection', True), ('data_fault', {'error': 'camera'}),
                             ('_emergency_stopped', True)]:
            with self.subTest(field=field), patch.object(self.runtime, '_execution_faulted' if field == 'faulted' else field, value):
                self.assertFalse(self.controller.snapshot()['initialization_retry_available'])
                with self.assertRaisesRegex(ValueError, 'recover_devices_first'): self.retry()
                self.assertEqual(getattr(self.runtime, field), value)
        camera = Mock(); camera.status.return_value = {'available': False}
        with patch.object(self.runtime.adapter, 'cameras', {'global': camera}):
            with self.assertRaisesRegex(ValueError, 'recover_devices_first'): self.retry()
        self.assertNotIn('initialization_retry_count', self.controller.state)
        self.cycle.assert_not_called()

    def test_wrong_session_device_confirmation_and_count(self):
        for session, confirmed, count in [('old', True, 0), (self.session, False, 0),
                                          (self.session, True, True), (self.session, True, 1)]:
            with self.subTest(count=count), self.assertRaises(ValueError):
                self.controller.retry_initialization(session, confirmed, count)
        with patch.object(self.runtime.adapter, 'device_binding', return_value='changed'):
            with self.assertRaisesRegex(ValueError, 'experiment_device_changed'): self.retry()
        self.assertNotIn('initialization_retry_count', self.controller.state)

    def test_later_stages_and_existing_initial_are_not_reinitialized(self):
        original = copy.deepcopy(self.controller.state)
        for changes in [{'initial': {'device_binding': self.runtime.adapter.device_binding()}}, {'attempts': 1}, {'versions': [{'version': 'v00'}]},
                        {'status': 'generating'}, {'status': 'executing'}, {'status': 'stopped'},
                        {'status': 'completed'}, {'end_requested': True}]:
            with self.subTest(changes=changes):
                self.controller.state = dict(copy.deepcopy(original), **changes)
                self.assertFalse(self.controller.snapshot()['initialization_retry_available'])
                with self.assertRaises(ValueError): self.retry()
        self.controller.state = original
        with patch.object(self.controller, 'replay', {'status': 'returning'}):
            with self.assertRaisesRegex(ValueError, 'unavailable'): self.retry()

    def test_busy_runtime_blocks_retry(self):
        with self.runtime._gate:
            with self.assertRaisesRegex(ValueError, 'station_busy'): self.retry()
        self.assertNotIn('initialization_retry_count', self.controller.state)

    def test_in_flight_duplicate_cannot_launch_second_return(self):
        entered, finish = threading.Event(), threading.Event()
        def blocked():
            entered.set()
            if not finish.wait(5): raise RuntimeError('test timeout')
        with patch.object(self.controller, '_capture_initial', side_effect=blocked) as capture:
            try:
                self.retry(); self.assertTrue(entered.wait(5))
                with self.assertRaises(ValueError): self.retry()
                with self.assertRaises(ValueError): self.retry(1)
            finally:
                finish.set(); self.wait()
            capture.assert_called_once_with()

    def test_bad_configuration_does_not_accept_or_move(self):
        before = copy.deepcopy(self.controller.state)
        with patch.object(self.controller, 'model_factory', side_effect=ValueError('invalid model')):
            with self.assertRaisesRegex(ValueError, 'invalid model'): self.retry()
        self.assertEqual(self.controller.state, before)

    def test_stop_during_return_prevents_capture(self):
        def stopped(*args, **kwargs):
            self.controller.stop.set(); return True
        with patch.object(self.controller, '_restore_initial', side_effect=stopped), patch.object(self.controller, 'observe') as observe:
            self.retry(); state = self.wait(); observe.assert_not_called()
        self.assertEqual(state['status'], 'paused')
        self.cycle.assert_not_called()

    def test_failed_gripper_return_stops_before_capture_and_can_retry_again(self):
        failed = ExecutionResult(False, 0, error=ApiError(ErrorCode.PLANNING_FAILED, 'mock failure'))
        with patch.object(self.runtime, 'set_grippers', return_value=failed), \
                patch.object(self.controller, 'observe') as observe:
            self.retry(); state = self.wait(); observe.assert_not_called()
        self.assertEqual(state['status'], 'waiting_operator')
        self.assertEqual(state['attempts'], 0)
        receipt = [x for x in state['interventions'] if x['kind'] == 'arm_return_result'][-1]
        self.assertTrue(receipt['arm_result']['ok'])
        self.assertFalse(receipt['gripper_result']['ok'])
        self.cycle.assert_not_called()
        self.retry(1); self.wait()
        self.cycle.assert_called_once_with()

    def test_restart_does_not_reaccept_already_consumed_retry(self):
        with patch.object(self.controller, 'observe', side_effect=RuntimeError('camera timeout')):
            self.retry(); self.wait()
        self.controller = ExperimentController(self.runtime, lambda: self.model)
        before = self.runtime.adapter.executions
        with self.assertRaisesRegex(ValueError, 'stale_initialization_retry'): self.retry()
        self.assertEqual(self.runtime.adapter.executions, before)

    def test_restart_preserves_target_and_requires_explicit_retry(self):
        self.controller = ExperimentController(self.runtime, lambda: self.model)
        self.assertEqual(self.controller.state['status'], 'interrupted')
        self.assertTrue(self.controller.snapshot()['initialization_retry_available'])
        with patch.object(self.controller, '_cycle') as cycle:
            self.retry(); self.wait(); cycle.assert_called_once_with()
        self.assertEqual(self.controller.state['reset_target'], self.saved)


if __name__ == '__main__': unittest.main()
