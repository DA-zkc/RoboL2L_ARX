"""Real prompt generation and review with a software-only Runtime."""
import json
import tempfile
import unittest
from pathlib import Path
from robol2l_deploy.adapters.mock import MockAdapter
from robol2l_deploy.cap.skills import SkillLibrary
from robol2l_deploy.cap.experiment import ExperimentController
from robol2l_deploy.runtime import StationRuntime


class MetaRuns(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        root = Path(self.tmp.name)
        self.skills = SkillLibrary(root/'refs')
        self.a = self.skills.install_markdown([{'name':'a.md','content':'META-A-FROZEN'}])['active']
        self.b = self.skills.install_markdown([{'name':'b.md','content':'META-B-OTHER'}])['active']
        arm = MockAdapter(dof=6)
        arm.embodiment = 'arx_x5_2023'
        self.rt = StationRuntime(arm, root/'rt')
        self.ctrl = ExperimentController(self.rt, lambda: self, skills=self.skills)
        self.label = 'meta_software_fixture'
        self.seen = []

    def tearDown(self):
        self.ctrl.stop.set()
        if self.ctrl.thread:self.ctrl.thread.join(10)
        self.rt.close()
        self.tmp.cleanup()

    def decide(self, messages):
        ctx=json.loads(messages[1]['content'][0]['text'])
        self.seen.append((ctx['experiment']['phase'],ctx.get('skills')))
        if len(self.seen)==1:
            # A change outside the experiment must never change its future inputs.
            self.skills.select(self.b)
            return dict(kind='program',source='result = move_to_joints([0,0,0,0.03,0,0])',reason='software only')
        return dict(kind='finish',reason='fixture finished',post='review')

    def run_condition(self, mode):
        lib=self.a if mode=='with' else None
        preview=self.ctrl.preview(goal='fixture',criteria='fixture',meta_condition=mode,meta_library=lib)
        self.assertEqual('skills' in preview['context'], mode=='with')
        self.ctrl.start('fixture','fixture',True,speed_factor=.8,meta_condition=mode,meta_library=lib)
        self.ctrl.thread.join(15)
        record=self.ctrl.record(self.ctrl.state['session_id'])
        self.assertEqual(record['status'],'completed',record.get('reason'))
        self.assertEqual(record['reference_material']['condition'], mode)
        self.assertEqual([phase for phase,_ in self.seen],['generate','review'])
        self.assertEqual(record['speed_recommendation_factor'], .8*record['speed_default_factor'])
        self.assertEqual(record['reset_speed_multiplier'],.3)
        for _,block in self.seen:
            if mode=='with':self.assertEqual(block['files'][0]['content'],'META-A-FROZEN')
            else:self.assertIsNone(block)
        self.assertEqual((self.ctrl.folder/'meta-input.json').exists(),mode=='with')

    def test_with_meta_is_frozen(self):self.run_condition('with')
    def test_without_excludes_active_library(self):self.run_condition('without')
    def test_invalid_library_or_pose_rejects_before_dispatch(self):
        for kwargs in ({'meta_condition':'with','meta_library':'missing'},{'meta_condition':'without','meta_library':self.a},{'expected_start_pose':'replaced'}):
            with self.assertRaises(ValueError):self.ctrl.start('a','b',True,**kwargs)
            self.assertIsNone(self.ctrl.state)
