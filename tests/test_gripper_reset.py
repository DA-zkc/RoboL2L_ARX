"""No hardware: saved grippers follow successful arm return, never failed return."""
import tempfile
import copy
import unittest
from pathlib import Path
from unittest.mock import patch

from robol2l_deploy.adapters.mock import MockAdapter
from robol2l_deploy.runtime import StationRuntime
from robol2l_deploy.cap.experiment import ExperimentController
from robol2l_deploy.contracts import ExecutionResult
from robol2l_deploy.errors import ApiError, ErrorCode


class GripperResetTests(unittest.TestCase):
    label = 'test'

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.runtime = StationRuntime(MockAdapter(), Path(self.tmp.name))
        self.controller = ExperimentController(self.runtime, lambda: self)
        self.controller.is_arx = True
        self.runtime.adapter.gripper = .4
        self.saved = self.controller.fixed_initial_pose.capture()
        self.runtime.adapter.gripper = .9

    def tearDown(self):
        self.controller.stop.set()
        if self.controller.thread: self.controller.thread.join(5)
        self.runtime.close()
        self.tmp.cleanup()

    def decide(self, messages):
        return dict(kind='finish', reason='software fixture')

    def start(self):
        self.controller.start('test', 'test', True)
        self.controller.thread.join(5)
        self.assertFalse(self.controller.busy())
        return self.controller.state

    def failed(self):
        return ExecutionResult(False, 0, error=ApiError(ErrorCode.PLANNING_FAILED, 'test failure'))

    def test_start_restores_grippers_before_initial_capture(self):
        calls = []
        arms, hands, observation = self.runtime.execute_trajectory, self.runtime.set_grippers, self.runtime.get_observation
        def arm_return(*a, **kw): calls.append('arms'); return arms(*a, **kw)
        def gripper_return(*a, **kw): calls.append('grippers'); return hands(*a, **kw)
        def observe(*a, **kw): calls.append('observe'); return observation(*a, **kw)
        with patch.object(self.runtime, 'execute_trajectory', side_effect=arm_return), \
                patch.object(self.runtime, 'set_grippers', side_effect=gripper_return), \
                patch.object(self.runtime, 'get_observation', side_effect=observe):
            state = self.start()
        self.assertEqual(calls[:3], ['arms', 'grippers', 'observe'])
        self.assertEqual(state['initial']['observation']['robot_state']['gripper_positions'], {'primary': .4})
        receipt = next(i for i in state['interventions'] if i['kind'] == 'arm_return_result')
        self.assertTrue(receipt['gripper_result']['ok'])
        self.assertFalse(self.runtime.allow_motion)

    def test_arm_failure_never_commands_grippers(self):
        with patch.object(self.runtime, 'execute_trajectory', return_value=self.failed()), \
                patch.object(self.runtime, 'set_grippers') as hands:
            state = self.start()
        hands.assert_not_called()
        self.assertNotIn('initial', state)
        self.assertEqual(state['attempts'], 0)

    def test_gripper_failure_prevents_initial_capture_and_generation(self):
        with patch.object(self.runtime, 'set_grippers', return_value=self.failed()), \
                patch.object(self, 'decide') as model:
            state = self.start()
        model.assert_not_called()
        self.assertNotIn('initial', state)
        self.assertEqual(state['status'], 'waiting_operator')
        receipt = next(i for i in state['interventions'] if i['kind'] == 'arm_return_result')
        self.assertTrue(receipt['arm_result']['ok'])
        self.assertFalse(receipt['gripper_result']['ok'])
        self.assertFalse(receipt['command_completed'])

    def test_pause_after_arm_return_prevents_gripper_command(self):
        def arms(*a, **kw):
            self.controller.stop.set()
            return ExecutionResult(True, 0)
        with patch.object(self.runtime, 'execute_trajectory', side_effect=arms), \
                patch.object(self.runtime, 'set_grippers') as hands:
            state = self.start()
        hands.assert_not_called()
        self.assertEqual(state['status'], 'paused')

    def test_manual_and_automatic_retry_restore_the_frozen_grippers(self):
        self.start()
        for automatic in (False, True):
            self.runtime.adapter.gripper = .8
            self.assertTrue(self.controller._restore_initial(automatic=automatic))
            self.assertEqual(self.runtime.adapter.gripper, .4)
        self.controller.state['status'] = 'waiting_reset'
        self.runtime.adapter.gripper = .7
        self.controller.return_to_initial(self.controller.state['session_id'], True)
        self.controller.thread.join(5)
        self.assertEqual(self.runtime.adapter.gripper, .4)

    def test_reset_only_never_generates_or_replaces_initial_or_spends_attempt(self):
        self.start()
        initial = copy.deepcopy(self.controller.state['initial'])
        attempts = self.controller.state['attempts']
        versions = copy.deepcopy(self.controller.state['versions'])
        for fail_gripper in (False, True):
            self.controller.state['status'] = 'waiting_reset'
            self.runtime.adapter.gripper = .8
            with patch.object(self, 'decide') as model, patch.object(
                    self.runtime, 'set_grippers',
                    side_effect=(lambda *a, **kw: self.failed()) if fail_gripper else self.runtime.set_grippers):
                self.controller.return_to_initial(self.controller.state['session_id'], True)
                self.controller.thread.join(5)
            self.assertFalse(self.controller.busy())
            model.assert_not_called()
            self.assertEqual(self.controller.state['initial'], initial)
            self.assertEqual(self.controller.state['attempts'], attempts)
            self.assertEqual(self.controller.state['versions'], versions)
            self.assertEqual(self.controller.state['status'], 'waiting_operator' if fail_gripper else 'waiting_reset')
            if not fail_gripper: self.assertEqual(self.runtime.adapter.gripper, .4)
            self.assertFalse(self.runtime.allow_motion)


if __name__ == '__main__': unittest.main()
