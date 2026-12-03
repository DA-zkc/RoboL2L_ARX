"""Player gates for the real experiment controller, over an offline agent transport."""
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from robol2l_deploy.cap import player_pre
from robol2l_deploy.cap.agent_tools import CodingWorkspace
from robol2l_deploy.cap.official_agent import OfficialCodingAgent
from test_official_coding_agent import config
import test_motion_attempts as motion

FIRST = dict(known='known from image', unknowns='grasp unknown', approach='inspect',
             change='initial plan', failure_mode='initial', relation='first')
RISKS = [dict(risk='insufficient evidence', prediction='state available', checkpoint='none',
              cost='free', fallback='none', if_confirmed='inspect returned state')]


def post_args(target):
    return dict(unexpected='none', root_cause='none', verdicts=[
        dict(risk_id='R1', verdict='inconclusive', finding='no grasp evidence', evidence=target['evidence'][0])])


class PlayerPreTests(unittest.TestCase):
    def test_changed_draft_invalidates_pre_b_and_rejects_wrong_checkpoint(self):
        with tempfile.TemporaryDirectory() as tmp, patch('robol2l_deploy.cap.official_agent.executable', return_value='/bin/true'):
            model = OfficialCodingAgent(config())
            model.player_context = dict(phase='generate', binding=dict(session_id='a', version='v00', program_id='c001'), post_target=None)
            model.player_archive = Path(tmp) / 'ledger.json'
            w = CodingWorkspace(model.prepare(Path(tmp), []))
            write = lambda content: w.call('write_file', dict(path='source.py', content=content))
            submit = lambda: w.call('submit_decision', dict(kind='program', reason='test'))
            self.assertTrue(write('result = 1')['isError'])
            self.assertNotIn('isError', w.call('submit_pre_a', FIRST))
            write('result = 1')
            self.assertTrue(w.call('submit_pre_a', FIRST)['isError'])
            w.call('validate_program', {})
            self.assertTrue(submit()['isError'])
            self.assertTrue(w.call('submit_pre_b', dict(risks=[dict(RISKS[0], checkpoint='missing')]))['isError'])
            w.call('submit_pre_b', dict(risks=RISKS))
            self.assertNotIn('isError', submit())
            old = dict(w.stage.data)
            write('result = 2')
            self.assertFalse((w.root / 'decision.json').exists())
            w.call('validate_program', {})
            self.assertTrue(submit()['isError'])
            with self.assertRaisesRegex(ValueError, 'hash_mismatch'):
                player_pre.check_pre(old, model.player_context['binding'], 'result = 2')
            with self.assertRaisesRegex(ValueError, 'binding_mismatch'):
                player_pre.check_pre(old, dict(model.player_context['binding'], program_id='c002'), 'result = 1')

    def test_same_scene_post_and_retry_use_exact_program(self):
        fixture = motion.MotionAttemptsTests()
        fixture.setUp()
        self.addCleanup(fixture.tearDown)
        controller = fixture.controller
        calls = []
        def run(agent, command, prompt, workspace, env, cancel):
            w = CodingWorkspace(workspace)
            contract = agent.player_context
            target = contract['post_target']
            calls.append(contract)
            def use(name, args):
                result = w.call(name, args)
                self.assertNotIn('isError', result, result)
            if target and not w.stage.data.get('post'):
                rows = post_args(target)
                bad = dict(rows, verdicts=[dict(rows['verdicts'][0], evidence='v99/c001/result.json')])
                self.assertTrue(w.call('submit_post', bad)['isError'])
                self.assertTrue(w.call('submit_decision', dict(kind='finish', reason='skip'))['isError'])
                use('submit_post', rows)
            if contract['phase'] == 'review':
                use('submit_decision', dict(kind='finish', reason='fixture done'))
            else:
                first = contract['binding']['program_id'] == 'c001'
                if not w.stage.data.get('pre_a'):
                    use('submit_pre_a', FIRST if first else dict(FIRST, failure_mode='program', relation='new-class'))
                    use('write_file', dict(path='source.py', content=(motion.NOOP if first else motion.MOVE)['source']))
                    if not first:
                        raise RuntimeError('agent_request_timeout')
                use('validate_program', {})
                use('submit_pre_b', dict(risks=RISKS))
                use('submit_decision', dict(kind='program', reason='fixture'))
            return '{"type":"turn.completed"}'
        with patch('robol2l_deploy.cap.official_agent.executable', return_value='/bin/true'), patch.object(OfficialCodingAgent,'run',run):
            controller.model_factory = lambda: OfficialCodingAgent(config())
            failed = fixture.start_model_failure([])
            self.assertEqual(failed['attempts'], 0)
            fixture.retry_model(failed)
            state = fixture.wait()
        self.assertEqual(state['status'], 'completed')
        self.assertEqual(state['attempts'], 1)
        self.assertEqual(calls[1], calls[2])
        programs = state['versions'][0]['programs']
        self.assertEqual(len(programs), 2)
        for p in programs:
            self.assertEqual(p['player_pre']['binding']['program_id'], p['program_id'])
            self.assertEqual(p['player_post']['target'], p['player_pre']['binding'])
            self.assertEqual(p['player_post']['source_sha256'], player_pre.sha(p['source']))
            self.assertEqual(p['player_post']['verdicts'][0]['evidence'], p['result_file'])
        self.assertEqual(programs[0]['before'], programs[1]['before'])
