"""Offline installed-SDK reference semantics and removal of station policy gates."""
from pathlib import Path
from threading import RLock
from types import MethodType, SimpleNamespace
import unittest
from unittest.mock import Mock, patch

import numpy as np

from robol2l_deploy.platforms.arx.adapters.arx_native import query
from robol2l_deploy.cap.experiment import ExperimentController
import test_arx_adapter
import test_arx_owner
import test_experiment_pipeline


class NativeQueryTests(unittest.TestCase):
    def setUp(self):
        from bimanual.core.otg import OnlineTrajectory
        from bimanual.hardware.controller import ArmController
        self.q = np.zeros(6)
        otg = OnlineTrajectory(6, .002, np.ones(6), np.ones(6)*3, np.ones(6)*10)
        otg.reset(self.q)
        self.ctrl = SimpleNamespace(_cmd_lock=RLock(), otg=otg, _q_target=self.q.copy(),
            _q=np.ones(6), _grip_traj=None,
            TRAJ_DECIMALS=ArmController.TRAJ_DECIMALS, TRAJ_QUANTUM=ArmController.TRAJ_QUANTUM)
        for name in ('plan_duration', 'quantize_duration'):
            setattr(self.ctrl, name, MethodType(getattr(ArmController, name), self.ctrl))
        self.arm = SimpleNamespace(_ctrl=self.ctrl)

    def test_direct_gripper_target_has_no_trajectory_before_measured_arrival(self):
        from bimanual.core.model import get_arm_model
        from bimanual.hardware.controller import ArmController
        self.ctrl.model = get_arm_model({'type': 0})
        self.ctrl._state_lock = RLock()
        self.ctrl._reject_if_faulted = lambda *args: False
        self.ctrl._gripper_target = self.ctrl._gripper_pos = 4.87
        self.ctrl._gripper_free = False
        for duration in (None, 1.):
            with self.subTest(duration=duration):
                result = ArmController.set_gripper_target(self.ctrl, .02, duration)
                self.assertEqual(result, 0. if duration is None else duration)
                self.assertEqual(self.ctrl._gripper_target, .02)
                self.assertEqual(self.ctrl._gripper_pos, 4.87)
                reference = query(self.arm, 'reference_status')
                self.assertEqual(reference['gripper_finished'], duration is None)
                self.assertFalse(reference['physical_arrival_verified'])

    def test_native_duration_and_path_use_native_limits_without_commanding(self):
        target = np.ones(6)*.1
        before = self.ctrl._q_target.copy()
        duration = query(self.arm, 'plan_duration', start=self.q, target=target, minimum=0.)
        self.assertEqual(duration, self.ctrl.plan_duration(self.q, target, 0.))
        path = query(self.arm, 'joint_path', start=self.q, target=target, minimum=duration)
        np.testing.assert_allclose(path[0], self.q)
        np.testing.assert_allclose(path[-1], target, atol=1e-12)
        np.testing.assert_array_equal(self.ctrl._q_target, before)
        np.testing.assert_array_equal(self.ctrl._q, np.ones(6))
        self.assertLess(duration, 1.)  # Historical 0.1 rad/s cap required >= 1 second.

    def test_reference_completion_does_not_claim_measured_arrival(self):
        result = query(self.arm, 'reference_status')
        self.assertTrue(result['joints_finished'])
        self.assertFalse(result['physical_arrival_verified'])
        self.ctrl._q_target[:] = .1
        self.ctrl._grip_traj = object()
        result = query(self.arm, 'reference_status')
        self.assertFalse(result['joints_finished'])
        self.assertFalse(result['gripper_finished'])
        with self.assertRaisesRegex(ValueError, 'unknown_arx_native_query'):
            query(self.arm, 'set_joint_target')


class AdapterPolicyTests(unittest.TestCase):
    def setUp(self):
        self.fixture = test_arx_adapter.ARXAdapterTests()
        self.fixture.setUp()
        self.addCleanup(self.fixture.doCleanups)

    def test_arx_system_prompt_has_no_residual_default_slowdown(self):
        from robol2l_deploy.cap.model import messages
        api = test_arx_adapter.PublicAPI(self.fixture.runtime, test_arx_adapter.MockReachTask.context)
        observation = test_experiment_pipeline.MockAdapter().get_observation()
        system = messages(api, observation, [], {})[0]['content']
        self.assertNotIn('Use 0.05', system)
        self.assertNotIn('0<s<=1', system)
        self.assertIn('installed SDK planner timing', system)
        self.assertNotIn('Prefer plan_motion with\nstrategy=None', system)
        self.assertIn('s=0.1 gives approximately\n10 times the SDK duration', system)
        self.assertIn('does NOT inherit experiment.operator_speed_recommendation', system)
        self.assertIn('Smaller positive s means SLOWER', api.describe()['motion_speed_guidance'])

    def test_native_short_duration_and_long_explicit_duration(self):
        adapter = self.fixture.adapter
        trajectory, _ = adapter.plan_motion(np.ones(6)*.01)
        self.assertLess(trajectory.dt_s, .5)
        self.assertEqual(adapter.speed_factor, 1.)
        self.assertIsNone(adapter.max_speed_factor)
        adapter.prepare_segment(np.array([np.zeros(6), np.ones(6)*.1]), 121.)
        adapter.prepare_segment(np.array([np.zeros(6), np.ones(6)*.1]), .033)
        _, plan = adapter.plan_motion(np.ones(6)*.01, speed_factor=2.)
        self.assertEqual(plan['speed_factor'], 2.)


class OwnerQueryTests(unittest.TestCase):
    def test_fixed_read_queries_do_not_need_motion_authorization(self):
        fixture = test_arx_owner.OwnerTests()
        fixture.setUp()
        self.addCleanup(fixture.doCleanups)
        token = fixture.attach()
        result = fixture.request(token, 'sdk', side='left', method='native_query',
                                 kwargs=dict(name='reference_status'))
        self.assertTrue(result['joints_finished'])
        self.assertFalse(fixture.arms['left'].commands)
        with self.assertRaisesRegex(ValueError, 'unknown_arx_native_query'):
            fixture.request(token, 'sdk', side='left', method='native_query', kwargs=dict(name='close'))


class ExperimentPolicyTests(unittest.TestCase):
    def setUp(self):
        self.fixture = test_experiment_pipeline.ExperimentTests()
        self.fixture.setUp()
        self.addCleanup(self.fixture.tearDown)
        with patch.object(self.fixture.runtime.adapter, 'describe', return_value={'embodiment':'arx_x5_2023_dual'}):
            controller = ExperimentController(self.fixture.runtime, lambda: self.fixture.model)
        self.assertEqual(controller.maximum_attempts, 8)
        self.fixture.controller = controller
        self.fixture.start()
        self.controller = controller

    def test_motion_limit_and_operator_speed_remain_separate(self):
        from unittest.mock import patch
        with patch.object(self.fixture.model, 'decide', return_value=dict(kind='program',
                reason='motion', source='result = move_to_joints([.1,0,0,0,0,0,0])')):
            for n in range(1, 9):
                state = self.fixture.confirm()
                self.assertEqual(state['attempts'], n)
                self.assertEqual(state['status'], 'exhausted' if n == 8 else 'waiting_reset')
        self.assertFalse(any(i['kind'] == 'automatic_small_motion_reset' for i in state['interventions']))
        self.assertEqual(len(state['versions']), 8)
        request, context = self.controller.build_request(self.fixture.runtime.get_observation(), 'review')
        self.assertEqual(context['experiment']['remaining'], 0)
        self.assertFalse(context['experiment']['operator_speed_recommendation']['enforced_by_host'])
        self.assertIn('MOTION-COUNTED EXPERIMENT PROTOCOL', request[0]['content'])
        self.assertIn('no ninth is dispatched', request[0]['content'])

    def test_arx_recommendation_is_serialized_without_clamping(self):
        import json
        for speed in (.02, .1, 1.25):
            self.controller.state['speed_factor'] = speed
            self.controller.state['speed_recommendation_factor'] = speed
            for phase in ('generate', 'review'):
                request, _ = self.controller.build_request(self.fixture.runtime.get_observation(), phase)
                sent = json.loads(request[1]['content'][0]['text'])
                advice = sent['experiment']['operator_speed_recommendation']
                self.assertEqual(advice['time_dilation_factor'], speed)
                self.assertFalse(advice['enforced_by_host'])
                self.assertIn('advisory, not a host-enforced cap', request[0]['content'])
                self.assertIn('0.1 means slower', request[0]['content'])
                self.assertIn('strategy=None does not inherit this recommendation', request[0]['content'])

    def test_recommendation_multiplies_frozen_default_exactly_once(self):
        import json
        self.controller.end(self.controller.state['session_id'])
        with patch.object(self.controller, '_cycle'), patch.object(self.fixture.runtime.adapter, 'describe',
                return_value={'embodiment':'arx_x5_2023_dual', 'motion_speed':{'default_speed_factor':.4}}):
            self.controller.start('Mock task', 'Mock criteria', True, speed_factor=.25)
            self.fixture.wait()
        self.assertEqual(self.controller.state['speed_factor'], .25)
        self.assertEqual(self.controller.state['speed_default_factor'], .4)
        for phase in ('generate', 'review'):
            request, _ = self.controller.build_request(self.fixture.runtime.get_observation(), phase)
            advice = json.loads(request[1]['content'][0]['text'])['experiment']['operator_speed_recommendation']
            self.assertEqual(advice['time_dilation_factor'], .1)
            self.assertEqual(advice['input_multiplier'], .25)
            self.assertEqual(advice['default_speed_factor'], .4)
            self.assertFalse(advice['enforced_by_host'])
        # Legacy recommendations stay absolute rather than being reinterpreted.
        self.controller.state.pop('speed_default_factor')
        self.controller.state.pop('speed_recommendation_factor')
        _, context = self.controller.build_request(self.fixture.runtime.get_observation(), 'review')
        self.assertEqual(context['experiment']['operator_speed_recommendation']['time_dilation_factor'], .25)

    def test_all_experiment_return_paths_use_frozen_product(self):
        from robol2l_deploy.common.contracts import ExecutionResult
        from robol2l_deploy.common.errors import ApiError, ErrorCode
        self.controller.state.update(speed_factor=.25, speed_default_factor=.4,
                                     speed_recommendation_factor=.1,
                                     reset_speed_multiplier=.5, reset_speed_factor=.2)
        runtime = self.fixture.runtime
        with patch.object(runtime.adapter, 'plan_recorded_return', create=True), \
             patch.object(runtime, 'return_recorded_joints', return_value=ExecutionResult(False, 0, error=ApiError(ErrorCode.PLANNING_FAILED, 'fixture'))) as move:
            for _ in range(2):
                self.controller._restore_initial()
                self.assertEqual(move.call_args.kwargs['speed_factor'], .2)
            self.controller.return_to_initial(self.controller.state['session_id'], True)
            self.fixture.wait()
            self.assertEqual(move.call_count, 3)
            self.assertEqual(move.call_args.kwargs['speed_factor'], .2)
        self.assertEqual(runtime.adapter.executions, 0)

    def test_legacy_return_multiplies_current_default_without_rewriting_model_advice(self):
        self.controller.state.pop('reset_speed_factor', None)
        self.controller.state.pop('reset_speed_multiplier', None)
        self.controller.state.pop('speed_default_factor')
        self.controller.state.pop('speed_recommendation_factor')
        self.controller.state['speed_factor'] = .25
        with patch.object(self.fixture.runtime.adapter, 'describe',
                          return_value={'motion_speed': {'default_speed_factor': .4}}):
            self.assertEqual(self.controller._return_speed_options(), {'speed_factor': .1})
        self.assertEqual(self.controller.state['speed_factor'], .25)
        self.assertNotIn('speed_recommendation_factor', self.controller.state)

    def test_reset_default_is_independent_and_frozen_without_changing_advice(self):
        self.controller.end(self.controller.state['session_id'])
        with patch.object(self.controller, '_cycle'), patch.object(self.fixture.runtime.adapter, 'describe',
                return_value={'embodiment': 'arx_x5_2023_dual', 'motion_speed': {'default_speed_factor': .4}}):
            self.controller.start('Mock task', 'Mock criteria', True, speed_factor=.25)
            self.fixture.wait()
        self.assertEqual(self.controller.state['reset_speed_multiplier'], .3)
        self.assertEqual(self.controller.state['reset_speed_factor'], .12)
        self.assertEqual(self.controller.state['speed_recommendation_factor'], .1)
        # Later configuration changes cannot rescale this run's frozen return.
        with patch.object(self.fixture.runtime.adapter, 'describe', return_value={'motion_speed': {'default_speed_factor': 1.}}):
            self.assertEqual(self.controller._return_speed_options(), {'speed_factor': .12})
        # Pre-update records still use their own frozen recommendation.
        self.controller.state.pop('reset_speed_factor')
        self.controller.state.pop('reset_speed_multiplier')
        self.assertEqual(self.controller._return_speed_options(), {'speed_factor': .1})

    def test_invalid_reset_multiplier_rejects_before_start(self):
        self.controller.end(self.controller.state['session_id'])
        before = self.controller.snapshot()
        for speed in (0, -1, True, float('nan'), float('inf'), '0.3'):
            with self.assertRaisesRegex(ValueError, 'positive_finite_return_speed_required'):
                self.controller.start('Mock task', 'Mock criteria', True, reset_speed_multiplier=speed)
            self.assertEqual(self.controller.snapshot(), before)

    def test_end_while_busy_requests_abort_and_finishes_without_dispatch(self):
        from threading import Event
        entered = Event()
        self.fixture.runtime.adapter.supports_execution_abort = True
        self.fixture.runtime.faulted = True
        def wait_for_end():
            entered.set()
            self.assertTrue(self.fixture.runtime._execution_abort.wait(2))
        self.controller._launch(wait_for_end)
        self.assertTrue(entered.wait(2))
        self.controller.end(self.controller.state['session_id'])
        state = self.fixture.wait()
        self.assertEqual(state['status'], 'stopped')
        self.assertTrue(self.controller.stop.is_set())
        self.assertTrue(self.fixture.runtime.faulted)

    def test_previously_over_budget_record_only_reviews_without_dispatch(self):
        self.controller.state['attempts'] = 11
        self.controller.save()
        with patch.object(self.fixture.runtime.adapter, 'describe', return_value={'embodiment':'arx_x5_2023_dual'}):
            restored = ExperimentController(self.fixture.runtime, lambda: self.fixture.model)
        self.assertEqual(restored.snapshot()['maximum_attempts'], 8)
        with patch.object(restored, '_authorize') as authorize, patch.object(restored, '_restore_initial') as reset:
            restored._cycle()
        authorize.assert_not_called()
        reset.assert_not_called()
        self.assertEqual(restored.state['attempts'], 11)
        self.assertEqual(restored.state['status'], 'exhausted')
        _, context = restored.build_request(self.fixture.runtime.get_observation(), 'review')
        self.assertEqual(context['experiment']['remaining'], 0)

    def test_arx_start_checks_recommended_speed_before_dispatch(self):
        self.controller.end(self.controller.state['session_id'])
        before = self.controller.snapshot()
        for speed in (0, -.1, 1.0001, True, float('inf'), float('nan')):
            with self.assertRaisesRegex(ValueError, 'above_0_and_at_most_1'):
                self.controller.start('Mock task', 'Mock criteria', True, speed_factor=speed)
            self.assertEqual(self.controller.snapshot(), before)
        with patch.object(self.controller, '_cycle'):
            self.controller.start('Mock task', 'Mock criteria', True, speed_factor=1)
            self.assertEqual(self.fixture.wait()['speed_factor'], 1)

    def test_arx_preset_checks_recommended_speed_independently_of_reset(self):
        from pathlib import Path
        from tempfile import TemporaryDirectory
        from robol2l_deploy.cap.task_presets import TaskPresets
        with TemporaryDirectory() as directory:
            presets = TaskPresets(Path(directory) / 'presets.json', multiplier=True)
            base = dict(name='fixture', goal='task', criteria='criteria', reset_speed_multiplier=1.2)
            for speed in (0, -1, 1.0001):
                with self.assertRaisesRegex(ValueError, 'above_0_and_at_most_1'):
                    presets.save(dict(base, speed=speed))
            for speed in (.001, 1):
                row = presets.save(dict(base, speed=speed))['presets'][0]
                self.assertEqual((row['speed'], row['reset_speed_multiplier']), (speed, 1.2))

    def test_invalid_program_retry_has_no_three_response_gate_and_assist_is_optional(self):
        model = Mock()
        model.decide.side_effect = [dict(kind='program', reason='fixture', source='if')]*4 + [
            dict(kind='assist', reason='Please clarify the target')]
        value = self.controller._decide(model, self.fixture.runtime.get_observation(), 'generate')
        self.assertEqual(value['kind'], 'assist')
        self.assertEqual(model.decide.call_count, 5)
        self.assertEqual(self.controller.state['gate']['rejected'], 4)
