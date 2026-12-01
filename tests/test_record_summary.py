import copy
import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from robol2l_deploy.cap.record_summary import archived_references, configured_references, summarize_record


class RecordSummaryTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.folder = Path(self.tmp.name)
        (self.folder / 'model-requests').mkdir()

    def request(self, name, phase, attempts, reference=None):
        context = {'api': {}, 'experiment': {}}
        if reference is not None:
            context['skills'] = {'name': reference, 'files': [{'content':'not returned in summary'}]}
        value = {'phase':phase, 'attempts':attempts,
                 'messages':[{'role':'user','content':[{'type':'text','text':json.dumps(context)}]}]}
        (self.folder / 'model-requests' / (name+'.json')).write_text(json.dumps(value))

    def test_success_is_task_verdict_not_execution_ok(self):
        record = {'status':'completed','attempts':6,'versions':[
            {'version':'v00','feedback':{'ok':True}}, {'version':'v05','outcome':'task_complete'}]}
        before = copy.deepcopy(record)
        result = summarize_record(record, {'status':'absent'})
        self.assertEqual(result['success_versions'], ['v05'])
        self.assertEqual(record, before)

    def test_exhausted_reason_and_custom_budget_preserved(self):
        value = {'status':'exhausted','attempts':4,'maximum_attempts':4,'reason':'object not grasped'}
        result = summarize_record(value, {'status':'unknown'})
        self.assertEqual(result['reason_code'], 'budget_exhausted')
        self.assertEqual(result['attempts'], 4)
        self.assertEqual(result['reason'], 'object not grasped')
        self.assertEqual(result['maximum_attempts'], 4)

    def test_live_and_interrupted_are_not_budget_failures(self):
        for status in ['waiting_operator','waiting_reset','interrupted','paused','error','stopped']:
            self.assertNotEqual(summarize_record({'status':status}, {})['reason_code'], 'budget_exhausted')

    def test_missing_old_evidence_is_unknown_not_absent(self):
        value={'operator_summary':'不带meta成功','versions':[{'version':'v00'}]}
        self.assertEqual(archived_references(value,self.folder)['status'], 'unknown')

    def test_all_recorded_inputs_without_reference(self):
        value={'versions':[{'version':'v00','outcome':'task_complete'}]}
        self.request('g','generate',0)
        self.assertEqual(archived_references(value,self.folder)['status'], 'unknown')
        self.request('r','review',1)
        self.assertEqual(archived_references(value,self.folder)['status'], 'absent')

    def test_any_recorded_reference_is_present(self):
        self.request('g','generate',0,'折布参考')
        result=archived_references({'versions':[{'version':'v01'}]},self.folder)
        self.assertEqual(result['status'],'present')
        self.assertEqual(result['names'],['折布参考'])
        self.assertNotIn('files',result)

    def test_corrupt_input_does_not_become_no_reference(self):
        self.request('g','generate',0)
        (self.folder/'model-requests/broken.json').write_text('{')
        self.assertEqual(archived_references({'versions':[{'version':'v00'}]},self.folder)['status'],'unknown')

    def test_start_snapshot_is_independent_of_later_library(self):
        library=SimpleNamespace(describe=lambda:{'installed':True,'active':'first'})
        result=configured_references(library)
        library.describe=lambda:{'installed':False}
        self.assertEqual(result['names'],['first'])
        self.assertEqual(archived_references({'reference_material':result},self.folder),result)
        self.assertEqual(configured_references(None)['status'],'absent')
