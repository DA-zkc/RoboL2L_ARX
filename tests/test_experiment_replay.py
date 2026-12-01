"""No hardware: first-return ordering and independent archived replays."""
import copy
import json
import tempfile
import threading
import unittest
from pathlib import Path
from unittest.mock import patch

import numpy as np

from robol2l_deploy.adapters.mock import MockAdapter
from robol2l_deploy.cap.experiment import ExperimentController
from robol2l_deploy.cap.recording import AttemptRecording
from robol2l_deploy.runtime import StationRuntime


class ReplayTests(unittest.TestCase):
    label = 'replay_software_fixture'

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.runtime = StationRuntime(MockAdapter(), Path(self.tmp.name))
        self.controller = ExperimentController(self.runtime, lambda: self)
        self.calls = []
        self.source = 'result = get_robot_state()'
        self.runtime.adapter.q[:] = .12
        self.controller.fixed_initial_pose.capture()
        self.runtime.adapter.q[:] = .3

    def tearDown(self):
        self.controller.stop.set()
        if self.controller.thread: self.controller.thread.join(10)
        self.runtime.close()
        self.tmp.cleanup()

    def decide(self, messages):
        context = json.loads(messages[-1]['content'][0]['text'])['experiment']
        self.calls.append(context)
        self.assertFalse(self.runtime.allow_motion)
        if context['phase'] == 'review': return dict(kind='finish', reason='software fixture')
        return dict(kind='program', reason='software fixture', source=self.source)

    def wait(self):
        self.controller.thread.join(10)
        self.assertFalse(self.controller.busy())
        return self.controller.state

    def start(self):
        self.controller.start('Test task', 'Test criterion', True)
        return self.wait()

    def replay(self, **changes):
        state = self.controller.state
        args = dict(session_id=state['session_id'], version='v00', confirmed=True,
                    expected_attempt=state['attempts'], expected_replays=len(state.get('replays', [])),
                    record_global=False)
        args.update(changes)
        self.controller.replay_version(**args)
        return self.wait()['replays'][-1]

    def test_start_returns_before_any_initial_observation_and_model_call(self):
        readings = []
        observe = self.controller.observe
        def read(name):
            readings.append((name, self.runtime.adapter.q.copy(), self.runtime.adapter.executions))
            return observe(name)
        with patch.object(self.controller, 'observe', side_effect=read): state = self.start()
        self.assertEqual(readings[0][0], 'initial')
        np.testing.assert_allclose(readings[0][1], .12)
        self.assertEqual(readings[0][2], 1)
        self.assertTrue(self.calls[0]['reset_confirmed'])
        self.assertFalse(self.calls[0]['first_attempt_without_return'])
        self.assertEqual(state['start_policy'], 'return_then_capture')
        self.assertFalse(state.get('reset_policy', {}).get('automatic_small_motion'))
        nodes = [s['node'] for s in state['steps']]
        self.assertNotIn('CONFIRM', nodes[:nodes.index('SNAP')])
        self.assertLess(nodes.index('RETURN'), nodes.index('SNAP'))
        self.assertLess(nodes.index('SNAP'), nodes.index('PLAN'))

    def test_initial_return_failure_never_captures_or_calls_model(self):
        with patch.object(self.controller, '_return_arms', return_value=dict(command_completed=False)):
            state = self.start()
        self.assertNotIn('initial', state)
        self.assertFalse(self.calls)
        self.assertEqual(state['attempts'], 0)
        self.assertEqual(state['status'], 'waiting_operator')
        self.controller.pause(state['session_id'])
        self.controller.end(state['session_id'])
        self.assertEqual(state['status'], 'stopped')

    def test_capture_failure_after_return_never_calls_model(self):
        with patch.object(self.controller, 'observe', side_effect=RuntimeError('camera')):
            state = self.start()
        self.assertEqual(self.runtime.adapter.executions, 1)
        self.assertFalse(self.calls)
        self.assertNotIn('initial', state)
        self.assertFalse(self.runtime.allow_motion)

    def test_physical_start_without_fixed_target_is_rejected_before_model(self):
        self.controller.fixed_initial_pose.path.unlink()
        with patch.object(self.runtime.adapter, 'synthetic', False):
            with self.assertRaisesRegex(ValueError, 'fixed_initial_pose_required'):
                self.controller.start('task', 'criterion', True)
        self.assertIsNone(self.controller.state)
        self.assertEqual(self.runtime.adapter.executions, 0)

    def test_replay_preserves_original_and_budget_without_model_calls(self):
        state = self.start()
        original = copy.deepcopy(state)
        count = len(self.calls)
        self.runtime.adapter.q[:] = .4
        run = self.replay()
        self.assertEqual(run['status'], 'finished')
        self.assertEqual(len(self.calls), count)
        self.assertEqual(state['attempts'], 1)
        for key in ('versions', 'initial', 'history', 'status', 'steps', 'reset_target'):
            self.assertEqual(state[key], original[key], key)
        np.testing.assert_allclose(self.runtime.adapter.q, .12)
        self.assertTrue((self.controller.folder / run['result_file']).is_file())
        self.assertEqual(run['videos'], {})
        self.assertFalse(self.runtime.allow_motion)

    def test_replay_at_eight_attempts_is_independent(self):
        state = self.start()
        state.update(attempts=8, status='exhausted')
        run = self.replay()
        self.assertEqual(run['status'], 'finished')
        self.assertEqual(state['attempts'], 8)
        self.assertEqual(state['status'], 'exhausted')

    def test_global_video_only_is_written_and_exported(self):
        self.start()
        run = self.replay(record_global=True)
        self.assertEqual(set(run['videos']), {'global'})
        self.assertTrue(run['videos']['global']['written'], run)
        self.assertGreater(run['videos']['global']['frames'], 0)
        import io, zipfile
        with zipfile.ZipFile(io.BytesIO(self.controller.archive(self.controller.state['session_id']))) as archive:
            self.assertTrue(any(n.endswith(run['videos']['global']['file']) for n in archive.namelist()))

    def test_video_failure_is_separate_from_program_result(self):
        self.start()
        with patch.object(AttemptRecording, 'receipts', side_effect=OSError('encoding failed')):
            run = self.replay(record_global=True)
        self.assertEqual(run['status'], 'finished')
        self.assertTrue(run['feedback']['ok'])
        self.assertFalse(run['videos']['global']['written'])

    def test_replay_remains_active_until_receipts_are_saved(self):
        self.start()
        original = AttemptRecording.receipts
        def receipts(recording):
            self.assertTrue(self.controller.active())
            self.assertEqual(self.controller.snapshot()['active_replay']['status'], 'finalizing')
            return original(recording)
        with patch.object(AttemptRecording, 'receipts', receipts):
            run = self.replay(record_global=True)
        self.assertEqual(run['status'], 'finished')
        self.assertIsNone(self.controller.replay)

    def test_changed_source_and_stale_requests_never_move(self):
        state = self.start()
        moves = self.runtime.adapter.executions
        for changes in ({'expected_attempt': 0}, {'expected_replays': 1}, {'confirmed': False}, {'version': '../v00'}):
            with self.assertRaises(ValueError): self.replay(**changes)
        (self.controller.folder / 'v00/source.py').write_text('result = 123')
        with self.assertRaisesRegex(ValueError, 'source_missing_or_changed'): self.replay()
        self.assertEqual(self.runtime.adapter.executions, moves)
        self.assertFalse(state.get('replays'))

    def test_fault_and_pause_are_not_cleared_by_replay(self):
        self.start()
        for attr in ('faulted', 'paused'):
            setattr(self.runtime, attr, True)
            with self.assertRaisesRegex(ValueError, 'faulted_or_paused'): self.replay()
            self.assertTrue(getattr(self.runtime, attr))
            setattr(self.runtime, attr, False)

    def test_failed_replay_return_never_executes(self):
        self.start()
        with patch.object(self.controller, '_return_arms', return_value=dict(command_completed=False)):
            run = self.replay()
        self.assertEqual(run['status'], 'reset_failed')
        self.assertNotIn('feedback', run)

    def test_pause_and_duplicate_while_returning(self):
        state = self.start()
        started, release = threading.Event(), threading.Event()
        def return_arms():
            started.set()
            release.wait(5)
            return dict(command_completed=True)
        with patch.object(self.controller, '_return_arms', side_effect=return_arms):
            self.controller.replay_version(state['session_id'], 'v00', True, 1, 0)
            self.assertTrue(started.wait(5))
            try:
                self.assertTrue(self.controller.active())
                self.assertEqual(self.controller.snapshot()['active_replay']['version'], 'v00')
                with self.assertRaisesRegex(ValueError, 'busy'): self.replay()
                self.controller.pause(state['session_id'])
            finally: release.set()
            self.wait()
        self.assertEqual(state['replays'][-1]['status'], 'paused')
        self.assertNotIn('feedback', state['replays'][-1])
        self.assertEqual(state['status'], 'completed')

    def test_restart_marks_replay_interrupted_without_dispatch(self):
        state = self.start()
        state['replays'] = [dict(id='unfinished', status='executing')]
        self.controller.save()
        moves = self.runtime.adapter.executions
        restored = ExperimentController(self.runtime, lambda: self)
        self.assertEqual(restored.state['replays'][0]['status'], 'interrupted')
        self.assertIsNone(restored.thread)
        self.assertEqual(self.runtime.adapter.executions, moves)

    def test_an_older_archived_run_can_be_replayed_after_current_ends(self):
        old = copy.deepcopy(self.start())
        self.start()
        self.controller.replay_version(old['session_id'], 'v00', True, 1, 0)
        state = self.wait()
        self.assertEqual(state['session_id'], old['session_id'])
        self.assertEqual(state['replays'][-1]['status'], 'finished')
        self.assertEqual(state['versions'], old['versions'])


if __name__ == '__main__': unittest.main()
