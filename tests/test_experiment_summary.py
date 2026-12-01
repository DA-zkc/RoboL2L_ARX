"""Human archive notes and ending a blocked generation; mock hardware only."""
import copy
import io
import json
import tempfile
import threading
import unittest
import zipfile
from pathlib import Path
from unittest.mock import patch
from types import SimpleNamespace

from robol2l_deploy.adapters.mock import MockAdapter
from robol2l_deploy.runtime import StationRuntime
from robol2l_deploy.cap.experiment import ExperimentController


class ExperimentSummaryTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.runtime = StationRuntime(MockAdapter(), Path(self.tmp.name) / 'runtime')
        self.controller = ExperimentController(self.runtime, lambda: SimpleNamespace(label='mock'))
        self.release = threading.Event()

    def tearDown(self):
        self.release.set()
        self.controller.stop.set()
        if self.controller.thread: self.controller.thread.join(5)
        self.runtime.close()
        self.tmp.cleanup()

    def start(self):
        with patch.object(self.controller, '_cycle', side_effect=lambda: self.controller.save('waiting_reset')):
            self.controller.start('Mock task', 'Mock criterion', True)
            self.controller.thread.join(5)
        return self.controller.state['session_id']

    def test_summary_round_trip_does_not_change_evidence_or_order(self):
        sid = self.start()
        self.controller.end(sid)
        before = copy.deepcopy(self.controller.record(sid))
        path = self.controller.folder / 'experiment.json'
        stamp = path.stat().st_mtime_ns
        note = '  右爪抓杯沿，v01 成功；复现用慢速。<script>literal</script>  '
        result = self.controller.set_operator_summary(sid, note)
        self.assertEqual(result['operator_summary'], note.strip())
        self.assertEqual(path.stat().st_mtime_ns, stamp)
        after = self.controller.record(sid)
        self.assertEqual({k:v for k,v in after.items() if not k.startswith('operator_summary')}, before)
        self.assertEqual(self.controller.snapshot()['operator_summary'], note.strip())
        self.assertTrue(self.controller.snapshot()['operator_summary_supported'])
        self.assertEqual(self.controller.records()[0]['operator_summary'], note.strip())
        with zipfile.ZipFile(io.BytesIO(self.controller.archive(sid))) as archive:
            saved = json.loads(archive.read(sid + '/experiment.json'))
            self.assertEqual(saved['operator_summary'], note.strip())
        self.controller.save()
        self.assertEqual(self.controller.record(sid)['operator_summary'], note.strip())
        restored = ExperimentController(self.runtime, lambda: SimpleNamespace(label='mock'))
        self.assertEqual(restored.snapshot()['operator_summary'], note.strip())
        self.assertEqual(self.runtime.adapter.executions, 0)

    def test_old_run_edit_keeps_latest_selected_and_all_terminal_statuses_supported(self):
        first = self.start()
        self.controller.end(first)
        latest = self.start()
        self.controller.end(latest)
        current = copy.deepcopy(self.controller.state)
        self.controller.set_operator_summary(first, '旧实验补记')
        self.assertEqual(self.controller.state, current)
        self.assertEqual(self.controller.records()[0]['session_id'], latest)
        restored = ExperimentController(self.runtime, lambda: SimpleNamespace(label='mock'))
        self.assertEqual(restored.state['session_id'], latest)
        for status in ['completed', 'exhausted', 'stopped']:
            self.controller.save(status)
            self.controller.set_operator_summary(latest, status)
            self.assertEqual(self.controller.record(latest)['status'], status)
        self.controller.set_operator_summary(latest, '  ')
        self.assertEqual(self.controller.record(latest)['operator_summary'], '')

    def test_archive_details_are_derived_without_rewriting_records(self):
        sid = self.start()
        self.controller.state['versions'] = [dict(version='v05', outcome='task_complete')]
        self.controller.state['attempts'] = 6
        self.controller.save('completed', reason='cloth folded')
        path = self.controller.folder / 'experiment.json'
        original, stamp = path.read_bytes(), path.stat().st_mtime_ns
        for _ in range(2):
            row = self.controller.records()[0]
            self.assertEqual(row['record_summary']['success_versions'], ['v05'])
            self.assertEqual(row['record_summary']['references']['status'], 'absent')
            self.assertEqual(row['record_summary']['maximum_attempts'], 8)
        self.assertEqual(path.read_bytes(), original)
        self.assertEqual(path.stat().st_mtime_ns, stamp)
        self.assertNotIn('record_summary', self.controller.record(sid))

    def test_rejects_active_busy_replay_and_invalid_inputs(self):
        sid = self.start()
        for status in ['waiting_reset', 'generating', 'paused', 'interrupted', 'error']:
            self.controller.save(status)
            with self.assertRaisesRegex(ValueError, 'end_experiment_before_summary'):
                self.controller.set_operator_summary(sid, 'not ended')
        self.controller.end(sid)
        with patch.object(self.controller, 'busy', return_value=True):
            with self.assertRaisesRegex(ValueError, 'experiment_busy'):
                self.controller.set_operator_summary(sid, 'busy')
        self.controller.replay = {'session_id': sid}
        with self.assertRaisesRegex(ValueError, 'experiment_busy'):
            self.controller.set_operator_summary(sid, 'replay')
        self.controller.replay = None
        for bad in [None, {}, 3]:
            with self.assertRaises(ValueError): self.controller.set_operator_summary(sid, bad)
        for bad in ['../outside', 'missing', None]:
            with self.assertRaises(ValueError): self.controller.set_operator_summary(bad, 'note')

    def test_end_during_generation_discards_late_program(self):
        sid = self.start()
        entered, returned = threading.Event(), threading.Event()
        release = self.release
        class Model:
            label = 'mock'
            settings = {}
            def decide(self, messages):
                entered.set()
                release.wait(5)
                returned.set()
                return dict(kind='program', source='result = get_robot_state()', reason='late')
        self.runtime.adapter.supports_execution_abort = True
        self.controller.model_factory = Model
        self.controller.confirm_reset(sid, True, 'mock ready', 0)
        self.assertTrue(entered.wait(5))
        self.assertEqual(self.controller.snapshot()['status'], 'generating')
        self.controller.end(sid)
        self.assertTrue(self.controller.state['end_requested'])
        self.release.set()
        self.controller.thread.join(5)
        self.assertTrue(returned.wait(5))
        self.assertFalse(self.controller.busy())
        self.assertEqual(self.controller.state['status'], 'stopped')
        self.assertEqual(self.controller.state['attempts'], 0)
        self.assertEqual(self.runtime.adapter.executions, 0)


if __name__ == '__main__': unittest.main()
