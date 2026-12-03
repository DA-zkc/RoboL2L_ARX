"""Software-only regression for motion budget, same-scene repair and archives."""
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import numpy as np

from robol2l_deploy.adapters.mock import MockAdapter
from robol2l_deploy.cap.experiment import ExperimentController
from robol2l_deploy.cap.reset import AttemptMotionAudit
from robol2l_deploy.contracts import ExecutionResult, Pose
from robol2l_deploy.runtime import StationRuntime, public, OutcomeUnknown


def program(source):
    return dict(kind='program', source=source, reason='software fixture')


MOVE = program('result = move_to_joints([0, 0, 0, 0.03, 0, 0])')
NOOP = program('result = get_robot_state()')
FINISH = dict(kind='finish', reason='fixture complete', post='fixture review')


class MotionAttemptsTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        adapter = MockAdapter(dof=6)
        adapter.embodiment = 'arx_x5_2023'
        self.runtime = StationRuntime(adapter, Path(self.tmp.name))
        self.controller = ExperimentController(self.runtime, lambda: self)
        self.label = 'motion_budget_fixture'
        self.answers = []
        self.requests = []

    def tearDown(self):
        self.controller.stop.set()
        if self.controller.thread:
            self.controller.thread.join(15)
        self.runtime.close()
        self.tmp.cleanup()

    def decide(self, messages):
        self.assertFalse(self.runtime.allow_motion)
        context = json.loads(messages[1]['content'][0]['text'])
        self.requests.append(context)
        answer = self.answers.pop(0)
        return answer(context) if callable(answer) else answer

    def wait(self):
        self.controller.thread.join(20)
        self.assertFalse(self.controller.busy())
        state = self.controller.snapshot()
        self.assertNotEqual(state['status'], 'error', state.get('reason'))
        return state

    def start(self, answers):
        self.answers = list(answers)
        self.controller.start('Mock task', 'Mock criterion', True)
        return self.wait()

    def test_no_motion_repairs_share_version_and_observation_and_keep_all_sources(self):
        with patch.object(self.controller, 'observe', wraps=self.controller.observe) as observe:
            state = self.start([program('result = 1 / 0'), NOOP, MOVE, FINISH])
        self.assertEqual(state['status'], 'completed')
        self.assertEqual(state['attempts'], 1)
        self.assertEqual(len(state['versions']), 1)
        entry = state['versions'][0]
        self.assertEqual([p['counted'] for p in entry['programs']], [False, False, True])
        self.assertEqual([r['experiment']['phase'] for r in self.requests], ['generate'] * 3 + ['review'])
        self.assertEqual([r['experiment']['attempts'] for r in self.requests], [0, 0, 0, 1])
        self.assertEqual(observe.call_count, 3)  # initial, before, after moved version
        self.assertEqual(self.requests[1]['experiment']['same_scene_retry']['observation_id'],
                         self.requests[2]['experiment']['same_scene_retry']['observation_id'])
        self.assertFalse(any(i['kind'] == 'arm_return_result' for i in state['interventions']))
        for p in entry['programs']:
            self.assertEqual((self.controller.folder / p['source_file']).read_text(), p['source'])
            self.assertTrue((self.controller.folder / p['result_file']).is_file())
        self.assertEqual(len(self.controller.snapshot(summary=True)['versions'][0]['programs']), 3)
        self.assertEqual(len(self.controller.record(state['session_id'])['versions'][0]['programs']), 3)
        self.assertEqual(self.controller.records()[0]['record_summary']['uncounted_programs'], 2)

    def test_only_no_motion_can_finish_without_consuming_any_budget(self):
        state = self.start([NOOP, FINISH])
        self.assertEqual(state['attempts'], 0)
        self.assertEqual(state['status'], 'completed')
        self.assertEqual(state['versions'][0]['outcome'], 'task_complete')

    @staticmethod
    def fail_model(_):
        raise RuntimeError('model_connection_failed')

    def start_model_failure(self, answers):
        self.answers = list(answers)
        self.controller.start('Mock task', 'Mock criterion', True)
        self.controller.thread.join(20)
        state = self.controller.snapshot()
        self.assertEqual(state['status'], 'error')
        self.assertEqual(state['error_category'], 'model_service')
        self.assertTrue(state['model_retry_supported'])
        self.assertTrue(state['model_failure_blocks_reset'])
        return state

    def retry_model(self, state):
        self.controller.retry_model(state['session_id'], state['attempts'],
                                    state['model_failure']['request_id'])

    def test_model_failure_retry_keeps_original_scene_version_and_motion_audit(self):
        small = program('result = move_to_joints([0,0,0,.012,0,0])')
        with patch.object(self.controller, 'observe', wraps=self.controller.observe) as observe:
            state = self.start_model_failure([small, self.fail_model])
            calls = observe.call_count
            request = self.requests[-1]
            source = (self.controller.folder / 'v00/c001/source.py').read_bytes()
            self.assertEqual(state['attempts'], 0)
            for method in (self.controller.confirm_reset, self.controller.authorize_reset):
                with self.assertRaisesRegex(ValueError, 'retry_failed_model_without_reset'):
                    method(state['session_id'], True, expected_attempt=0)
            self.answers = [program('result = move_to_joints([0,0,0,0,0,0])'), FINISH]
            self.retry_model(state)
            result = self.wait()
            self.assertEqual(self.requests[-2], request)
            self.assertEqual(observe.call_count, calls + 1)  # only POST after counted motion
        self.assertEqual(result['attempts'], 1)
        self.assertEqual(len(result['versions']), 1)
        version = result['versions'][0]
        self.assertEqual([p['program_id'] for p in version['programs']], ['c001','c002'])
        self.assertEqual(version['programs'][0]['before'], version['programs'][1]['before'])
        self.assertAlmostEqual(version['motion']['max_joint_travel_rad'], .024)
        self.assertEqual((self.controller.folder / 'v00/c001/source.py').read_bytes(), source)
        self.assertFalse(any(i['kind'] == 'arm_return_result' for i in result['interventions']))
        self.assertEqual(result['model_failure']['status'], 'resolved')
        self.assertEqual(len(result['model_failures']), 1)

    def test_model_repeated_failure_waits_and_stale_retry_cannot_resubmit(self):
        state = self.start_model_failure([NOOP, self.fail_model])
        self.assertEqual(len(self.requests), 2)
        self.answers = [self.fail_model]
        self.retry_model(state)
        self.controller.thread.join(20)
        newer = self.controller.snapshot()
        self.assertEqual(newer['status'], 'error')
        self.assertEqual(len(self.requests), 3)
        self.assertEqual(newer['attempts'], 0)
        self.assertEqual(len(newer['model_failures']), 2)
        with self.assertRaisesRegex(ValueError, 'stale_model_retry'):
            self.retry_model(state)

    def test_first_generation_failure_retries_without_new_images(self):
        with patch.object(self.controller, 'observe', wraps=self.controller.observe) as observe:
            state = self.start_model_failure([self.fail_model])
            count = observe.call_count
            self.answers = [NOOP, FINISH]
            self.retry_model(state)
            state = self.wait()
            self.assertEqual(observe.call_count, count)
        self.assertEqual(state['attempts'], 0)
        self.assertEqual(state['versions'][0]['programs'][0]['program_id'], 'c001')

    def test_review_failure_retry_does_not_execute_or_capture(self):
        with patch.object(self.controller, 'observe', wraps=self.controller.observe) as observe:
            state = self.start_model_failure([MOVE, self.fail_model])
            count, executions = observe.call_count, self.runtime.adapter.executions
            self.answers = [MOVE]  # review code is a proposal, never executed
            self.retry_model(state)
            state = self.wait()
            self.assertEqual(observe.call_count, count)
            self.assertEqual(self.runtime.adapter.executions, executions)
        self.assertEqual(state['status'], 'waiting_reset')
        self.assertEqual(state['attempts'], 1)

    def test_retry_rechecks_scene_and_does_not_call_model_after_boundary_change(self):
        state = self.start_model_failure([NOOP, self.fail_model])
        self.runtime.adapter.q[3] = .03
        self.retry_model(state)
        state = self.wait()
        self.assertEqual(state['status'], 'waiting_operator')
        self.assertEqual(state['reason'], 'scene_changed_during_code_repair')
        self.assertEqual(len(self.requests), 2)
        self.assertEqual(self.runtime.adapter.executions, 0)

    def test_paused_faulted_or_intervened_retry_is_blocked(self):
        state = self.start_model_failure([NOOP, self.fail_model])
        for field in ('paused', 'faulted'):
            setattr(self.runtime, field, True)
            self.assertFalse(self.controller.snapshot()['model_retry_supported'])
            with self.assertRaises(ValueError): self.retry_model(state)
            setattr(self.runtime, field, False)
        self.controller.record_manual_positioning('hold', {})
        self.assertFalse(self.controller.snapshot()['model_retry_supported'])
        with self.assertRaises(ValueError): self.retry_model(state)

    def test_invalid_api_response_is_not_silently_corrected(self):
        def invalid(_): raise ValueError('invalid_model_json')
        state = self.start_model_failure([NOOP, invalid, MOVE])
        self.assertEqual(state['reason'], 'model_request_invalid_response')
        self.assertEqual(len(self.requests), 2)
        self.assertEqual(state['attempts'], 0)
        self.assertEqual(self.runtime.adapter.executions, 0)

    def test_process_restart_never_restores_in_memory_retry(self):
        self.start_model_failure([NOOP, self.fail_model])
        restored = ExperimentController(self.runtime, lambda:self)
        self.assertEqual(restored.state['status'], 'interrupted')
        self.assertFalse(restored.snapshot()['model_retry_supported'])

    def test_new_run_preview_uses_motion_protocol_without_creating_experiment(self):
        preview = self.controller.preview(goal='Preview only', criteria='No dispatch')
        self.assertEqual(preview['context']['experiment']['attempt_policy'], 'measured_motion_v1')
        self.assertIn('MOTION-COUNTED EXPERIMENT PROTOCOL', preview['system'])
        self.assertNotIn('counts as an attempt even if planning fails', preview['system'])
        self.assertIsNone(self.controller.state)
        self.assertEqual(self.runtime.adapter.executions, 0)

    def test_cumulative_small_motion_crosses_boundary_in_same_version(self):
        answers = [program(f'result = move_to_joints([0, 0, 0, {q}, 0, 0])')
                   for q in (.006, 0, .006, 0)] + [FINISH]
        state = self.start(answers)
        self.assertEqual(state['attempts'], 1)
        entry = state['versions'][0]
        self.assertEqual(len(entry['programs']), 4)
        self.assertAlmostEqual(entry['motion']['max_joint_travel_rad'], .024)
        self.assertEqual(entry['programs'][-1]['counted'], True)

    def test_successful_receipt_without_motion_does_not_count_commanded_path(self):
        with patch.object(self.runtime.adapter, 'execute', return_value=ExecutionResult(True, 11)):
            state = self.start([MOVE, FINISH])
        self.assertEqual(state['attempts'], 0)
        self.assertEqual(state['versions'][0]['motion']['classification'], 'below_motion_threshold')

    def test_out_and_back_within_one_program_counts(self):
        state = self.start([program('move_to_joints([0, 0, 0, .015, 0, 0])\n'
                                    'result = move_to_joints([0, 0, 0, 0, 0, 0])'), FINISH])
        self.assertEqual(state['attempts'], 1)
        self.assertAlmostEqual(state['versions'][0]['motion']['max_joint_travel_rad'], .03)

    def test_unknown_outcome_blocks_without_false_free_retry(self):
        with patch.object(self.runtime.adapter, 'execute', side_effect=OutcomeUnknown('fixture')):
            state = self.start([MOVE, NOOP])
        self.assertEqual(state['status'], 'waiting_operator')
        self.assertEqual(len(self.requests), 1)
        self.assertEqual(state['attempts'], 0)
        self.assertEqual(state['versions'][0]['motion']['classification'], 'unknown')

    def test_gripper_keeps_original_exclusion_and_counts(self):
        state = self.start([program('result = set_gripper(.5)'), FINISH])
        self.assertEqual(state['attempts'], 1)
        self.assertEqual(state['versions'][0]['motion']['classification'], 'gripper_command')

    def test_eight_actual_attempts_require_eight_versions_and_fresh_reset(self):
        state = self.start([NOOP, MOVE, NOOP])
        initial = state['initial']
        for count in range(1, 9):
            self.assertEqual(state['attempts'], count)
            self.assertEqual(state['status'], 'exhausted' if count == 8 else 'waiting_reset')
            if count < 8:
                self.answers = [NOOP, MOVE, NOOP]
                self.controller.authorize_reset(state['session_id'], True, expected_attempt=count)
                state = self.wait()
        self.assertEqual(len(state['versions']), 8)
        self.assertTrue(all(len(v['programs']) == 2 for v in state['versions']))
        self.assertEqual(state['initial'], initial)
        self.assertEqual(sum(i['kind'] == 'human_authorized_reset' for i in state['interventions']), 7)
        self.assertFalse(any(i['kind'] == 'automatic_small_motion_reset' for i in state['interventions']))
        with self.assertRaises(ValueError):
            self.controller.authorize_reset(state['session_id'], True, expected_attempt=8)

    def test_replay_uses_exact_last_program_not_first_repair(self):
        state = self.start([NOOP, MOVE, FINISH])
        version = state['versions'][0]
        self.controller.replay_version(state['session_id'], 'v00', True, 1, 0)
        state = self.wait()
        replay = state['replays'][0]
        self.assertEqual(replay['status'], 'finished')
        self.assertEqual(replay['program_id'], 'c002')
        self.assertEqual(replay['source_file'], version['source_file'])
        self.assertEqual(replay['source_sha256'], version['feedback']['source_sha256'])
        self.assertEqual(state['attempts'], 1)

    def test_pause_during_repair_does_not_dispatch_or_spend(self):
        def pause(_):
            self.controller.stop.set()
            return MOVE
        state = self.start([NOOP, pause])
        self.assertEqual(state['status'], 'paused')
        self.assertEqual(state['attempts'], 0)
        self.assertEqual(len(state['versions'][0]['programs']), 1)
        restored = ExperimentController(self.runtime, lambda: self)
        self.assertEqual(restored.state['status'], 'interrupted')
        self.assertIsNone(restored.thread)
        self.assertEqual(restored.state['attempts'], 0)

    def test_boundary_is_inclusive_and_plan_alone_is_not_evidence(self):
        before = self.runtime.get_robot_state()
        audit = AttemptMotionAudit(public(before), before)
        audit.event('trajectory_reference', {'trajectory': self.runtime.plan_motion([0,0,0,.5,0,0]).trajectory})
        self.assertTrue(audit.result()['eligible'])
        self.runtime.adapter.q[3] = .02
        audit.sample(self.runtime.get_robot_state())
        self.assertTrue(audit.result()['counted'])

        self.runtime.adapter.q[3] = 0
        audit = AttemptMotionAudit(public(before), before)
        self.runtime.adapter.pose = Pose([.005, 0, .3], [1,0,0,0], 'base')
        audit.sample(self.runtime.get_robot_state())
        self.assertTrue(audit.result()['counted'])

    def test_arx_waypoint_receipts_preserve_measured_out_and_back_on_either_arm(self):
        from dataclasses import replace
        before = self.runtime.get_robot_state()
        dual = replace(before, joint_positions={'left': np.zeros(6), 'right': np.zeros(6)},
                       joint_velocities={'left': np.zeros(6), 'right': np.zeros(6)},
                       gripper_positions={'left': 1., 'right': 1.}, joint_names=None,
                       end_effector_poses={'left': before.end_effector_poses['primary'],
                                           'right': before.end_effector_poses['primary']})
        for side in ('left', 'right'):
            audit = AttemptMotionAudit(public(dual), dual)
            audit.event('dispatch', dict(operation='execute_trajectory'))
            audit.event('execution', dict(result=ExecutionResult(True, 3, diagnostics=dict(
                waypoint_receipts=[{'per_arm': {side: {'measured_joints': [0,0,0,.015,0,0]}}},
                                   {'per_arm': {side: {'measured_joints': [0]*6}}}]))))
            self.assertTrue(audit.result()['counted'])
            self.assertAlmostEqual(audit.result()['max_joint_travel_rad'], .03)

    def test_known_pre_dispatch_rejection_is_free_but_failed_dispatch_is_blocked(self):
        from robol2l_deploy.errors import ApiError, ErrorCode
        for outcome, expected in [('not_started', 'below_motion_threshold'), ('aborted', 'unknown')]:
            diagnostics = {'outcome': outcome}
            if outcome == 'not_started':
                diagnostics.update(driver='franky', cause_type='RuntimeError',
                    cause_message='franky_trajectory_start_state_changed', control_trace={'samples': 0})
            failure = ExecutionResult(False, 0, error=ApiError(ErrorCode.STALE_PLAN, 'fixture'),
                                      diagnostics=diagnostics)
            with patch.object(self.runtime.adapter, 'execute', return_value=failure):
                state = self.start([MOVE, FINISH])
            self.assertEqual(state['attempts'], 0)
            self.assertEqual(state['versions'][0]['motion']['classification'], expected)
            self.assertEqual(state['status'], 'completed' if outcome == 'not_started' else 'waiting_operator')
            self.controller.state['status'] = 'stopped'


if __name__ == '__main__':
    unittest.main()
